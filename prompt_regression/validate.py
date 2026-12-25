"""Collecting-mode lint for a snapshots directory (#49).

``prompt-snap run`` aborts on the first malformed snapshot under the
chosen directory because it calls ``load_snapshot(path)`` per file and
``load_snapshot`` raises ``SnapshotValidationError`` / ``YAMLError``
on the first issue. A directory of 30 snapshots with two bad ones
forces the operator into fix-and-retry cycles.

This module mirrors the eval-harness ``validate_dataset`` pattern: walk
the snapshot files in one pass, collect every problem as a
:class:`ValidationFinding`, return a :class:`ValidationReport` the CLI
can render or emit as JSON. The lone supplemental check (over what
``load_snapshot`` does file-by-file) is ``duplicate_id`` — the run path
silently key-collides on identical ``Snapshot.id`` across files, so
surfacing those at validate time saves a separate audit. Since #171 it
covers the whole key space `run` reads: an id that shadows another
file's relative path collides just as an id that repeats one does.

Finding codes (stable, JSON-routable):

- ``parse``          — YAML decode failure or top-level non-mapping.
- ``schema_version`` — schema_version mismatch (its own code so
                       migration tooling can route on it without
                       parsing the schema-error prose).
- ``schema``         — any other ``SnapshotValidationError`` raised by
                       ``Snapshot.from_dict`` (missing required field,
                       wrong type, malformed embedding vector, ...).
- ``duplicate_id``   — two snapshot files in the dir resolve to the
                       same *candidate key*: either the same
                       ``Snapshot.id``, or an id spelled exactly like
                       another file's relative path (#171). `run` looks
                       candidates up by path **then** id, so both claim
                       one key for two files, and both are fixed the
                       same way — rename a ``Snapshot.id``. One code
                       rather than two because the operator's action is
                       identical; the reason string says which.
- ``canonical_slots`` — the snapshot loads, but its own ``canonical.text``
                       fails its own ``structured_slots`` (each failing
                       slot is named), so it would fail a diff against
                       itself (#276). ``update`` has refused to write
                       that state since #207; a hand-edited YAML reached
                       it anyway. Its own code, not ``schema``: the file
                       is schema-valid, and ``update`` -- the remedy --
                       must still be able to load it.
- ``unreadable``     — the file matched a snapshot glob but could not
                       be *read* (permission denied, a directory whose
                       name ends in ``.yaml``, a broken symlink, a file
                       deleted mid-walk). Its own code, not ``parse``:
                       nothing was parsed, and an operator routing on
                       the code needs to fix a filesystem problem, not
                       a snapshot's contents. Also a *directory* under
                       the snapshots directory that could not be listed
                       (#353): the finding names the directory, because
                       the files under it were never seen.
- ``empty``          — directory matched zero snapshot files.

The code list above is not prose — it is derived-locked against
:data:`FINDING_CODES` and the README by ``tests/test_validate.py`` (#133).

Exit-code shape (mapped by the CLI): 0 clean / 1 findings / 2 missing
dir or *directory-level* I/O error. A **per-file** I/O error is a
finding, not an abort — collecting mode is the whole point of this
module, and before #133 a single ``chmod 000`` snapshot took the entire
report down with it, reporting nothing about any other file in the
directory. Same convention as ``eval-harness validate`` and
``scripts/audit_phase_a.py`` in portfolio-ops.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .diff import canonical_slot_failures, describe_slot_failures
from .io import (
    SNAPSHOT_GLOBS,
    iter_snapshot_paths,
    load_snapshot,
    safe_load_yaml,
    walk_snapshot_paths,
)
from .schema import SnapshotValidationError

# Historical private alias; `io.SNAPSHOT_GLOBS` is the single definition
# (#135). `io` is importable from here without the cycle that `cli` would
# have introduced.
_SNAPSHOT_GLOBS = SNAPSHOT_GLOBS

#: Every ``ValidationFinding.code`` this module can emit, in the order the
#: module docstring documents them. The one source of truth: the docstring
#: list above and the README's `validate` bullet are both checked against
#: this tuple by ``tests/test_validate.py``, so a new code cannot be added
#: to the emit sites and documented in only one of the two places (#133).
FINDING_CODES: tuple[str, ...] = (
    "parse",
    "schema_version",
    "schema",
    "duplicate_id",
    "canonical_slots",
    "unreadable",
    "empty",
)


@dataclass(frozen=True)
class ValidationFinding:
    """One per-file issue surfaced by :func:`validate_snapshots`.

    ``path`` is the file's path relative to the validated directory
    (POSIX-style so JSON consumers parse it identically across
    platforms). ``code`` is one of the stable finding-code strings
    documented at module level. ``reason`` is the human-readable
    message — for ``SnapshotValidationError`` it's the message the
    loader produced, unmodified.
    """

    path: str
    reason: str
    code: str

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "reason": self.reason, "code": self.code}


@dataclass(frozen=True)
class ValidationReport:
    """Result of walking a snapshots directory in collecting mode.

    ``ok`` is true iff zero findings AND the directory contained at
    least one valid snapshot. An empty directory is a finding shape
    (``empty``), not a healthy state — same convention as
    ``eval-harness validate``'s empty-file finding.
    """

    directory: str
    n_files: int
    n_valid: int
    findings: tuple[ValidationFinding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings and self.n_valid > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "directory": self.directory,
            "ok": self.ok,
            "n_files": self.n_files,
            "n_valid": self.n_valid,
            "findings": [f.to_dict() for f in self.findings],
        }


# Historical private alias; the implementation lives in `io` (#135). Three
# copies of this function each carried a docstring explaining why it had to be
# duplicated — "importing from cli would pull in argparse machinery just to
# share four lines". True of `cli`, and irrelevant to `io`, which every one of
# these modules already imports.
_iter_snapshot_paths = iter_snapshot_paths


#: How a *read* of a snapshot file can fail, and which finding code it becomes.
#:
#: One definition because `validate_snapshots` reads each file twice -- inline
#: with `yaml.safe_load`, then again through `load_snapshot`, which re-opens it.
#: Both are read seams over the same bytes, so they must answer identically for
#: identical inputs. They did not (#157): the first handled all three modes and
#: the second handled `OSError` alone, so a file that became un-parseable or
#: un-decodable between the two opens escaped as a raw traceback from the one
#: command whose contract is to *collect* rather than abort.
#:
#: The guard that was there stated the reason correctly -- "`load_snapshot`
#: re-opens the file, so this is a second read seam, not a redundant guard: the
#: file can become unreadable between the two opens (deleted mid-walk,
#: permissions changed by a concurrent sync)" -- and that reason covers every
#: way a read can fail, not just the one it was written next to. A true reason
#: for an under-broad guard is hard to spot, because re-reading confirms it.
#:
#: Copying the first seam's tuple into the second would have fixed today's gap
#: and left the shape that produced it: two hand-written lists over one
#: question. A fourth failure mode added here reaches both seams.
#:
#: `UnicodeDecodeError` is a `ValueError`, not an `OSError`, so the two entries
#: are disjoint and iteration order is not load-bearing -- but the mapping makes
#: the classification explicit rather than implicit in `except`-clause order.
#:
#: `SnapshotValidationError` is deliberately absent: it is not a read failure,
#: it only arises at the second seam, and it carries its own finding code on the
#: exception (#155) rather than being classified by type here.
READ_FAILURE_CODES: tuple[tuple[type[BaseException], str, str], ...] = (
    (OSError, "unreadable", "unreadable: {error}"),
    (UnicodeDecodeError, "parse", "invalid YAML: {error}"),
    (yaml.YAMLError, "parse", "invalid YAML: {error}"),
)

#: The exception classes above, as a tuple `except` accepts.
READ_FAILURES: tuple[type[BaseException], ...] = tuple(e for e, _, _ in READ_FAILURE_CODES)


def _read_failure_finding(rel: str, error: BaseException) -> ValidationFinding:
    """Classify a read failure into the finding both seams agree on.

    `UnicodeDecodeError` before `OSError` would matter if the two ever
    overlapped; they do not today, and the loop reflects the declared order so
    that adding an overlapping class is a visible decision rather than a silent
    reordering.
    """
    for exc_type, code, template in READ_FAILURE_CODES:
        if isinstance(error, exc_type):
            return ValidationFinding(path=rel, reason=template.format(error=error), code=code)
    # Unreachable while callers only pass `READ_FAILURES`; raising rather than
    # inventing a code keeps a future mismatch loud.
    raise AssertionError(f"unclassified read failure: {type(error).__name__}: {error}")


class FirstSeenIds:
    """The directory-level uniqueness rule for ``Snapshot.id``, drivable one
    file at a time (#167).

    ``Snapshot.__post_init__`` cannot enforce this: uniqueness is a property of
    the *directory*, not of a snapshot, so there is nowhere in the dataclass to
    put it. It lived here, in ``validate_snapshots``, and ``run`` -- the path
    CI executes -- had no equivalent. This module's own docstring already said
    what that cost: "the run path silently key-collides on identical
    ``Snapshot.id`` across files".

    Measured end to end through the CLI, two files and one candidate keyed by
    the shared id::

        distinct ids   b.yml -> verdict=skipped  cosine=None   exit 0   honest
        same id        b.yml -> verdict=fail     cosine=0.0    exit 1
        same id, copy  b.yml -> verdict=pass     cosine=1.0    exit 0

    The control is the crux. With distinct ids the second file is correctly
    ``skipped`` with "no candidate supplied"; a duplicate id makes it
    *evaluated*, so the collision converts an honest "you did not test this"
    into a verdict computed from another snapshot's candidate. The third row is
    the one worth the change -- a ``pass`` at cosine 1.0, exit 0, for a snapshot
    that received no candidate of its own. That is the silently-clean report
    #150/D-010 established ``run`` must not produce, and the collision defeats
    D-010's own mechanism, because ``consumed.add(snap.id)`` marks the key used.

    An accumulator rather than a function over the whole list, for the reason
    ``run`` needs: both callers walk the directory in sorted order and act on
    each file as they reach it, so the *first-seen* file has to be whichever one
    came first in that walk. Collecting up front would let the two sides
    disagree about which file is the shadow.
    """

    def __init__(self, snapshot_paths: Iterable[str] = ()) -> None:
        self._first_seen: dict[str, str] = {}
        # Every snapshot file's path relative to the directory, POSIX-style --
        # the same spelling `run` uses as a candidate key (#171). Known up front
        # by both callers, which walk the directory before the loop.
        self._paths: frozenset[str] = frozenset(snapshot_paths)

    def shadow_reason_for(self, snapshot_id: str, where: str) -> str | None:
        """Reason string when *snapshot_id* collides, else ``None``.

        Two ways to collide, because `run` looks a candidate up in **two
        namespaces** -- the file's relative path first, then its ``Snapshot.id``
        -- and the property it actually depends on is that no candidate key is
        claimed by two different snapshots (#171):

        1. the id was already claimed by an earlier file (#167); or
        2. the id is spelled exactly like *another* file's relative path, so a
           candidate keyed that way is consumed by both of them.

        (2) is not reachable through (1), because the two files' **ids** are
        distinct -- which is why the #167 rule could not see it. Measured end to
        end, `a.yml` with id `refund-v1` and `b.yml` with id `"a.yml"`, one
        candidate keyed `"a.yml"`::

            control  distinct ids  b.yml -> verdict=skipped  cosine=None  exit 0
            collide  b differs     b.yml -> verdict=fail     cosine=0.0   exit 1
            collide  b is a copy   b.yml -> verdict=pass     cosine=1.0   exit 0

        The third row is the silently-clean report #150/D-010 established `run`
        must not produce. Both directions occur and they are symmetric: an id
        equal to a *later* file's path double-consumes just as one equal to an
        *earlier* file's path does.

        **A file claiming a key twice is not a collision.** A snapshot whose own
        id equals its own relative path claims one key, and `run`'s lookup takes
        the path branch and consumes it once. Hence ``snapshot_id != where``.

        **Which file is the shadow, for (2), does not depend on walk order.** A
        relative path is a file's identity -- unique by construction and not
        changeable without moving the file -- while an id is operator-chosen
        metadata. So the file carrying the *id* is always the offender, whether
        it sorts before or after the file whose path it shadows. (1) keeps its
        first-seen rule, where both claims are ids and order is the only thing
        that can break the tie.

        Records *where* as the first-seen location when the id is new, so the
        next collision can name it. The wording is the single source for both
        callers; ``tests/test_validate.py`` and ``tests/test_run_duplicate_id.py``
        assert the two sides produce the identical sentence.
        """
        if snapshot_id in self._paths and snapshot_id != where:
            return (
                f"snapshot id {snapshot_id!r} is also the relative path of another "
                f"snapshot file in this directory; a candidate keyed {snapshot_id!r} "
                "would be consumed by both, so an id must not shadow a snapshot path"
            )
        first = self._first_seen.get(snapshot_id)
        if first is not None:
            return (
                f"duplicate snapshot id {snapshot_id!r}; "
                f"first seen at {first}; "
                "ids must be unique across the directory"
            )
        self._first_seen[snapshot_id] = where
        return None


def validate_snapshots(directory: str | Path) -> ValidationReport:
    """Walk ``directory`` for snapshot files and lint each in collecting mode.

    Returns one :class:`ValidationFinding` per malformed file (and one
    extra per ``duplicate_id`` collision). Raises ``FileNotFoundError``
    if the directory doesn't exist — the CLI maps that to exit 2 so
    the operator can distinguish "directory missing" from "directory
    is fine but every file is malformed."
    """
    snapshots_dir = Path(directory)
    if not snapshots_dir.exists() or not snapshots_dir.is_dir():
        raise FileNotFoundError(snapshots_dir)

    # The collecting form of the walk (#353): a directory that cannot be listed
    # comes back beside the paths instead of being dropped, and is reported
    # below so the files under it are not silently missing from the totals.
    paths, unlistable = walk_snapshot_paths(snapshots_dir)
    findings: list[ValidationFinding] = []
    # Seeded with every file's relative path, because `run` accepts those as
    # candidate keys too and an id that shadows one is the same collision (#171).
    ids = FirstSeenIds(p.relative_to(snapshots_dir).as_posix() for p in paths)
    n_valid = 0

    for path in paths:
        rel = path.relative_to(snapshots_dir).as_posix()
        try:
            with path.open("r", encoding="utf-8") as f:
                data: Any = safe_load_yaml(f)
        except READ_FAILURES as e:
            # Three ways this read fails, all routed by `READ_FAILURE_CODES`.
            #
            # `OSError` -> `unreadable`: a single unreadable file — `chmod 000`, a
            # directory whose name ends in `.yaml` (the globs match it), a broken
            # symlink — used to escape, hit the CLI's directory-level
            # `except OSError` arm, and take the whole report down at exit 2:
            # zero findings for every other file in the pass, mis-labelled
            # "failed to walk snapshots directory" when the walk had succeeded
            # (#133). Nothing was parsed, so it is not a `parse` finding.
            #
            # `UnicodeDecodeError` (a `ValueError` subclass, not a `YAMLError`)
            # and `yaml.YAMLError` -> `parse`: a decode failure is a parse
            # failure, and both would otherwise escape as a raw traceback. A
            # constructor `ValueError` (an impossible date, a 4300+ digit int)
            # arrives here as a `YAMLError` via `safe_load_yaml` (#223).
            findings.append(_read_failure_finding(rel, e))
            continue
        if not isinstance(data, dict):
            findings.append(
                ValidationFinding(
                    path=rel,
                    reason="snapshot YAML must be a mapping at the top level",
                    code="parse",
                )
            )
            continue
        try:
            snap = load_snapshot(path)
        except READ_FAILURES as e:
            # `load_snapshot` re-opens the file, so this is a second read seam,
            # not a redundant guard: the file can become unreadable between the
            # two opens (deleted mid-walk, permissions changed by a concurrent
            # sync). Same collecting-mode routing as the first seam (#133).
            #
            # That reason was already here and is correct — and it covers every
            # way a read can fail, while the guard under it caught `OSError`
            # alone (#157). The same concurrent writer that can make a file
            # unreadable can make it un-parseable (a partial `rsync`/`git
            # checkout`) or un-decodable (an editor rewriting the encoding), and
            # both escaped `validate_snapshots` as a raw traceback — from the one
            # command whose contract is to collect rather than abort, and which
            # `stats` points operators at by name. Both seams now classify
            # through `READ_FAILURE_CODES`, so they cannot answer differently
            # about the same file again.
            findings.append(_read_failure_finding(rel, e))
            continue
        except SnapshotValidationError as e:
            # Distinguish schema_version mismatch from other schema errors so
            # migration tooling can route on the code without parsing the prose.
            #
            # Read off the exception, which is where the raise site put it. This
            # used to be `"schema_version" if "schema_version" in str(e) else
            # "schema"` — prose-parsing, in the line whose comment promises
            # consumers will not have to. Because the message embeds identifiers
            # from the snapshot, the file picked its own code: an unknown field
            # named `schema_version_note` raised the same `TypeError` as any
            # other unknown field and was routed as a version mismatch (#155).
            code = e.code
            # The SnapshotValidationError reason includes the full path
            # prefix from load_snapshot; keep the original message so
            # operators get the same string the loader would have raised
            # — just routed via the report instead of an abort.
            findings.append(ValidationFinding(path=rel, reason=str(e), code=code))
            continue

        shadow = ids.shadow_reason_for(snap.id, rel)
        if shadow is not None:
            findings.append(ValidationFinding(path=rel, reason=shadow, code="duplicate_id"))
        # A snapshot that fails a diff against its own canonical (#276). #207 made
        # `update` refuse to write one and left the other ways in open: editing
        # `structured_slots` by hand -- which `update`'s own refusal tells the
        # operator to do -- and the library writer. Checked after the id, not
        # instead of it, so a file that is both a shadow and self-failing gets
        # both findings and its id is still recorded for the files after it.
        failing = canonical_slot_failures(snap.response_shape.structured_slots, snap.canonical.text)
        if failing:
            findings.append(
                ValidationFinding(
                    path=rel,
                    reason=(
                        "canonical.text fails this snapshot's own structured_slots "
                        f"({describe_slot_failures(failing)}), so it would fail a diff "
                        "against itself; re-baseline with `prompt-snap update` or edit "
                        "response_shape.structured_slots"
                    ),
                    code="canonical_slots",
                )
            )
        if shadow is not None or failing:
            # Don't count either as valid: a shadow file silently overwrites the
            # prior candidate lookup on the run path, and a self-failing one
            # fails every run of its own canonical.
            continue
        n_valid += 1

    for unlisted, error in unlistable:
        # A per-directory I/O error is a finding, not an abort, for the same
        # reason a per-file one is (#133): every other file in the pass is
        # still reported. `n_files` stays a count of snapshot files walked; this
        # finding is what says the count is incomplete (#353).
        findings.append(
            ValidationFinding(
                path=unlisted.relative_to(snapshots_dir).as_posix(),
                reason=(
                    f"unreadable: directory could not be listed ({error}); any "
                    "snapshot files under it were not validated"
                ),
                code="unreadable",
            )
        )

    if not paths:
        findings.append(
            ValidationFinding(
                path=str(snapshots_dir),
                reason=(
                    f"no snapshot files under {snapshots_dir} (patterns considered: "
                    f"{', '.join(_SNAPSHOT_GLOBS)})"
                ),
                code="empty",
            )
        )

    return ValidationReport(
        directory=str(snapshots_dir),
        n_files=len(paths),
        n_valid=n_valid,
        findings=tuple(findings),
    )
