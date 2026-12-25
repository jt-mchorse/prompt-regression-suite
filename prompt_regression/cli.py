"""``prompt-snap`` CLI: run / update / diff / stats / validate for prompt
regression snapshots.

Five subcommands:

- ``run`` walks a directory of ``*.snapshot.yaml`` files, loads candidate
  responses keyed by snapshot path from a JSONL, runs ``diff_response``
  against each, prints a per-snapshot status table, and exits non-zero
  on any ``fail`` verdict.
- ``update`` rewrites the canonical response (and its embedding) on a
  single snapshot. **Requires ``--force``** so a stray invocation can't
  silently re-baseline a snapshot that was failing.
- ``diff`` performs an ad-hoc single-snapshot diff against a candidate
  supplied via ``--candidate`` or stdin. Useful for "is this output
  drifting?" probes outside a CI run.
- ``stats`` (#47) walks a snapshots directory and emits a population-level
  summary (model/embedding/schema-version/structured-slot histograms plus
  the tolerance distribution).
- ``validate`` (#49) lints a snapshots directory in collecting mode,
  reporting every malformed snapshot in one pass.

The default embedder is the dep-free ``HashEmbedder``. The
``--embedder`` flag accepts ``hash`` today; ``voyage`` / ``openai`` /
``cohere`` are reserved names that raise a clear "not yet wired" error
so the surface is stable while operator integrations land in follow-up
issues.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .diff import (
    DEFAULT_THRESHOLD,
    DEFAULT_WARN_BAND,
    DiffResult,
    Embedder,
    EmbedderModelMismatchError,
    EmbeddingDimensionMismatchError,
    HashEmbedder,
    NonFiniteEmbeddingError,
    WarnBandThresholdError,
    canonical_slot_failures,
    describe_slot_failures,
    diff_response,
    render_classified,
    render_comparison,
    resolve_effective_threshold,
    warn_floor,
)
from .html_report import Entry, ErrorEntry, ReportEntry, render_report
from .io import (
    SNAPSHOT_GLOBS,
    _eprint,
    _print,
    atomic_write_text,
    iter_snapshot_paths,
    load_snapshot,
    save_snapshot,
    standing_in_for_a_missing_stderr,
)
from .schema import CanonicalResponse, Snapshot, SnapshotValidationError, where_unencodable
from .stats import StatsError, collect_stats, render_summary
from .validate import FINDING_CODES, FirstSeenIds, validate_snapshots

# `run` walks any of these globs under the snapshots dir, deduped + sorted.
# Re-exported under the historical private name so existing callers and
# tests keep working; `io.SNAPSHOT_GLOBS` is the single definition (#135).
_SNAPSHOT_GLOBS = SNAPSHOT_GLOBS

# Derived from the globs rather than restated, for the same reason the tuple
# itself is (#135). The three subcommands' `--help` had drifted three
# different ways: `run` named only `*.snapshot.yaml`, `stats` named only
# `*.yml` / `*.yaml`, and `validate` named none of them — while all three
# walked the identical set.
_SNAPSHOT_DIR_HELP = f"Directory of snapshot files ({' / '.join(SNAPSHOT_GLOBS)}), recursive."
_RESERVED_EMBEDDERS = frozenset({"voyage", "openai", "cohere"})


def _write_output(path: str, rendered: str) -> int | None:
    """Write ``rendered`` to ``path`` atomically, translating an ``OSError``
    to the CLI's ``error:`` + exit-2 contract. Returns ``2`` on failure and
    ``None`` on success so callers can ``if (rc := _write_output(...)) is not
    None: return rc``.

    Write-seam sibling of the read-seam guards (#99/#111): every ``--out`` site
    (``run`` / ``diff`` / ``validate``) called ``atomic_write_text`` bare, so an
    unwritable ``--out`` (a directory, read-only path, unwritable parent)
    escaped as a raw ``OSError`` traceback at exit 1 — breaking the documented
    ``0 / 1 / 2`` exit contract that every read seam already honors.
    """
    # The file sibling of `io._print` (#163, #245): a snapshot id, text or path
    # can hold a lone surrogate -- a YAML `"\\udcff"` escape, or a non-UTF-8
    # filename read under `surrogateescape` -- and the report interpolates it.
    # The stdout path escapes it; the `--out` path wrote strict UTF-8 and died
    # in the write as a `UnicodeEncodeError` traceback at exit 1. Escape the
    # same way, so the two agree, and only when the text cannot be encoded, so
    # every other artifact is byte-identical.
    if where_unencodable(rendered) is not None:
        rendered = rendered.encode("utf-8", "backslashreplace").decode("utf-8")
    try:
        atomic_write_text(path, rendered)
    except OSError as e:
        _eprint(f"error: failed to write {path}: {e}")
        return 2
    return None


def make_embedder(name: str) -> Embedder:
    """Resolve an ``--embedder`` argument to an Embedder instance.

    Reserved-but-not-yet-wired names raise loudly so a misconfigured
    invocation fails at startup, not silently against a stale stub.
    """
    if name == "hash":
        return HashEmbedder()
    if name in _RESERVED_EMBEDDERS:
        raise NotImplementedError(
            f"--embedder {name!r} is reserved but not yet wired in this release. "
            "Implement the Embedder protocol locally and import via the library API."
        )
    raise ValueError(
        f"unknown --embedder value {name!r}; known: hash"
        + (", reserved: " + ", ".join(sorted(_RESERVED_EMBEDDERS)) if _RESERVED_EMBEDDERS else "")
    )


def _resolve_embedder(name: str) -> Embedder | None:
    """Resolve ``--embedder`` under the CLI's ``error:`` + exit-2 contract.

    ``make_embedder`` raises loudly — ``NotImplementedError`` for a
    reserved-but-unwired name, ``ValueError`` for an unknown one — which is the
    intended *library-level* fail-loud contract. But a bad ``--embedder`` on the
    command line is an operator input error, the sibling of a missing snapshot
    dir / malformed ``--candidates`` (both already land as ``error:`` + exit 2),
    so the CLI translates it here rather than let it escape ``main`` as a raw
    traceback at exit 1 (the "regressions found" code — a typo would otherwise
    read as a failing regression in CI). Returns ``None`` on failure; the caller
    returns 2.
    """
    try:
        return make_embedder(name)
    except (NotImplementedError, ValueError) as e:
        _eprint(f"error: {e}")
        return None


def _validate_thresholds(threshold: float, warn_band: float) -> bool:
    """Validate ``--threshold`` / ``--warn-band`` under the ``error:`` + exit-2 contract.

    ``diff_response`` fail-loud range guards raise a *bare* ``ValueError`` for a
    ``--threshold`` outside ``(0, 1]`` or a non-finite / negative ``--warn-band``.
    The per-snapshot ``except`` tuples in ``_run_command`` / ``_diff_command``
    catch only the typed ``diff`` errors (``EmbedderModelMismatchError`` …
    ``WarnBandThresholdError``), so those bare ``ValueError``s escaped ``main`` as
    a raw traceback at exit 1 — the "regressions found" code — instead of the
    ``error:`` + exit 2 operator-input contract every other CLI input honors
    (#119, sibling of the ``--embedder`` translation in #117). A ``--threshold 5``
    typo in CI otherwise reads as a failing regression, not a config error.

    Validating the two CLI args here fully covers the reachable cases: a
    per-snapshot ``tolerance`` is already validated to ``(0, 1]`` at load
    (``schema.py``, raising the caught ``SnapshotValidationError``), so
    ``args.threshold`` is the only ingress that can push ``effective_threshold``
    out of range. ``diff_response``'s library-level raises stay loud (unchanged).
    Returns ``False`` on a bad value; the caller returns 2.
    """
    if not 0.0 < threshold <= 1.0:
        _eprint(f"error: threshold must be in (0, 1]; got {threshold}")
        return False
    if not math.isfinite(warn_band):
        _eprint(f"error: warn_band must be finite; got {warn_band}")
        return False
    if warn_band < 0:
        _eprint(f"error: warn_band must be non-negative; got {warn_band}")
        return False
    # Every effective threshold is at most 1, so a warn band at or above 1
    # fails EVERY snapshot with `WarnBandThresholdError` -- in `run` that was one
    # error row per snapshot and exit 1, read in CI as "regressions found" (#187).
    # #85 kept the per-row error for a low per-snapshot `tolerance` the operator
    # did not set, and calls an explicitly too-wide band "a genuine operator
    # misconfig". Below 1 a snapshot with a higher `tolerance` can still pass, so
    # that range keeps the per-row handling.
    if warn_band >= 1.0:
        _eprint(
            f"error: warn_band must be < 1.0 (every effective threshold is at most 1); "
            f"got {warn_band}"
        )
        return False
    return True


# ----------------------------------------------------------------------
# `run` — directory + candidates JSONL
# ----------------------------------------------------------------------


# Historical private alias; the implementation lives in `io` (#135).
_iter_snapshot_paths = iter_snapshot_paths


def _unencodable(text: str) -> str | None:
    """Where `text` has no UTF-8 encoding, as a phrase, or None (#227).

    A lone surrogate arrives from a JSONL `\\ud800` escape (legal JSON) or a
    non-UTF-8 argv/stdin byte (`surrogateescape`), and the embedder's
    `encode("utf-8")` refused it as a traceback at exit 1 -- the code `run`
    and `diff` reserve for a regression. The definition lives in `schema`
    since #245, which applies it to `semantic_categories` labels too.
    """
    return where_unencodable(text)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object's dict, refusing a repeated key (#243).

    `json.loads` keeps the last of two `"candidate"` keys without a word, so
    which text was diffed depended on the order inside the row. Raised as a
    `ValueError`, which `_load_candidates` already reports as invalid JSON.
    """
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r} in one object")
        out[key] = value
    return out


def _load_candidates(path: Path) -> dict[str, str]:
    """Read a JSONL of ``{"snapshot": "<path-or-id>", "candidate": "<text>"}`` rows.

    The key is the snapshot's file path *relative to the snapshots
    directory* OR its ``snapshot.id`` — the lookup tries the relative
    path first, falls back to id. This means an operator can keep
    candidates keyed either way without re-writing the JSONL.
    """
    out: dict[str, str] = {}
    raw = path.read_text(encoding="utf-8")
    # `\n` only, not `splitlines()` (#241). That also breaks on U+0085, U+2028
    # and U+2029, which JSON allows raw inside a string and
    # `json.dumps(ensure_ascii=False)` writes raw, so a valid row was cut
    # mid-string and refused as invalid JSON. A CRLF's `\r` goes with `strip()`.
    for lineno, line in enumerate(raw.split("\n"), start=1):
        line = line.strip()
        if not line:
            continue
        # `ValueError` covers `JSONDecodeError` and the int-limit error, and
        # `RecursionError` deep nesting on 3.11/3.12 (#232). Only the first
        # was caught, so the others escaped as a traceback at exit 1.
        try:
            row = json.loads(line, object_pairs_hook=_unique_keys)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {e}") from e
        except (ValueError, RecursionError) as e:
            reason = "nested too deeply to parse" if isinstance(e, RecursionError) else str(e)
            raise ValueError(f"{path}:{lineno}: invalid JSON: {reason}") from e
        # The type, not `{row!r}`: a deeply nested list that 3.14 decodes
        # overflowed the stack while being echoed into this message (#232).
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{lineno}: row is not an object (got {type(row).__name__})")
        # Explicit membership, not `row.get("snapshot") or row.get("id")`. That is
        # the shape the snapshot->candidate lookup below argues against in its own
        # comment: an `or` chain cannot tell "absent" from "present and falsy", so
        # a row that deliberately carries `"snapshot": ""` was silently re-keyed by
        # `id` instead of being rejected as malformed (#150).
        key = row["snapshot"] if "snapshot" in row else row.get("id")
        candidate = row.get("candidate")
        if not isinstance(key, str) or not isinstance(candidate, str):
            raise ValueError(
                f"{path}:{lineno}: row must have string `snapshot` (or `id`) and `candidate`"
            )
        # An empty key can never match a snapshot's relative path or id, so it is
        # an orphan by construction. Caught here rather than at the unmatched-key
        # check so the diagnostic points at the line that is wrong.
        if not key:
            raise ValueError(
                f"{path}:{lineno}: `snapshot` (or `id`) must be a non-empty string; "
                "an empty key cannot match any snapshot"
            )
        for field, value in (("snapshot", key), ("candidate", candidate)):
            where = _unencodable(value)
            if where is not None:
                raise ValueError(f"{path}:{lineno}: `{field}` contains {where}")
        if key in out:
            raise ValueError(f"{path}:{lineno}: duplicate candidate key {key!r}")
        out[key] = candidate
    if not out:
        raise ValueError(f"{path}: no candidate rows loaded")
    return out


def _row_warn_floor(snap: Snapshot, args: argparse.Namespace) -> float | None:
    """A row's warn floor when no `DiffResult` was produced (error rows), so every
    row carries the same keys (#203)."""
    if args.warn_band <= 0:
        return None
    effective = resolve_effective_threshold(snap, args.threshold)
    # `diff_response` refuses a band at or above the effective threshold (#35),
    # and that refusal is what this row reports when it is an `error`. Without
    # this check, `warn_floor`'s clamp published `0.0` beside it: the collapsed
    # band the refusal exists to reject, and no verdict was decided at it (#247).
    if args.warn_band >= effective:
        return None
    return warn_floor(effective, args.warn_band)


def _row_for(path: Path, snap: Snapshot, result: DiffResult) -> dict:
    return {
        "snapshot_path": str(path),
        "snapshot_id": snap.id,
        "verdict": result.verdict,
        # The exact score, not `round(..., 4)` (#179). The verdict beside it is
        # decided on `result.cosine_score` at full precision against this same
        # `threshold`, which is published unrounded — so rounding one side made
        # the machine-readable row **contradict its own verdict field**.
        # Measured at the shipped `DEFAULT_THRESHOLD = 0.85`:
        #
        #   true 0.84999 -> {"cosine": 0.85, "threshold": 0.85, "verdict": "fail"}
        #
        # A consumer re-deriving `cosine >= threshold` from that row gets
        # `pass`. #175's "mixed precision is worse than matched" argument,
        # reaching the one surface where a *machine* compares the two numbers.
        #
        # The round dates from the original CLI commit (#5/#9) with no stated
        # reason; `git log -S` finds no argument for it. Nothing needs a
        # four-place JSON cosine — the text table formats its own width and the
        # HTML report routes through `render_comparison`.
        "cosine": result.cosine_score,
        "threshold": result.threshold,
        # The bottom of the warn band this verdict was decided against (#203);
        # null when the run has no warn band.
        "warn_floor": result.warn_floor,
        "embedder": result.embedder_model,
        "snapshot_embedder": result.snapshot_embedding_model,
        "slot_failures": [d.name for d in result.slot_deltas if d.is_failure],
        "notes": list(result.notes),
    }


def _resolved(path: str) -> Path:
    """`Path(path).resolve()`, or the absolute path unresolved when it is a symlink loop (#340).

    Before Python 3.13 a non-strict `Path.resolve()` raises `RuntimeError` on
    a symlink loop; 3.13 and later return the path and leave the loop to
    whatever reads it. The callers guard this call with `except OSError`, so
    on 3.11 and 3.12 `run --snapshots <loop>`, `update --snapshot <loop>` and
    `diff --snapshot <loop>` ended in a traceback at exit 1, the "regressions
    found" code. Falling back to the unresolved absolute path gives every
    interpreter the newer behaviour: the `is_dir()` check or the read that
    follows reports the path, at exit 2.

    Only the `RuntimeError` from `resolve()` itself is caught here. An
    `OSError` (the working directory was removed, #334) still propagates to
    the caller's guard, from `resolve()` or from `abspath`.
    """
    try:
        return Path(path).resolve()
    except RuntimeError:
        return Path(os.path.abspath(path))


def _run_command(args: argparse.Namespace) -> int:
    # `resolve()` reads the working directory for a relative path and raises
    # `FileNotFoundError` when that directory has been removed (#334): an
    # operator input error like the missing directory below, not a traceback.
    try:
        snapshots_dir = _resolved(args.snapshots)
    except OSError as e:
        _eprint(f"error: snapshots dir not found: {args.snapshots}: {e}")
        return 2
    if not snapshots_dir.is_dir():
        _eprint(f"error: snapshots dir not found: {snapshots_dir}")
        return 2
    try:
        snapshot_paths = _iter_snapshot_paths(snapshots_dir)
    except OSError as e:
        # A directory under the snapshots dir that cannot be listed (#353). The
        # walk used to leave it out, and the summary's `total=` counts only what
        # was walked, so a run over part of the tree looked like a run over all
        # of it. Refused at exit 2, like a snapshot that cannot be loaded.
        _eprint(
            f"error: could not list a directory under {snapshots_dir}: {e}\n"
            "its snapshot files would be left out of the run.\n"
            f"hint: run 'prompt-snap validate {snapshots_dir}' to list every "
            "unreadable directory and malformed snapshot in one pass."
        )
        return 2
    if not snapshot_paths:
        patterns = ", ".join(_SNAPSHOT_GLOBS)
        _eprint(f"error: no snapshot files under {snapshots_dir} (patterns considered: {patterns})")
        return 2

    # The operator-supplied candidates file is a usage/I-O input, exactly like
    # the snapshots dir handled above: a missing file (OSError via read_text) or
    # a malformed/duplicate/empty JSONL (ValueError, already carrying path:lineno)
    # must land as a clean `error:` + exit 2, not escape `main` as a raw traceback
    # at exit 1 — the "regressions found" code. Mirrors cli.py:157-167; continues
    # the CLI exit-code contract (#85 run warn-band, #89 diff).
    try:
        candidates = _load_candidates(Path(args.candidates))
    except (OSError, ValueError) as e:
        _eprint(f"error: {e}")
        return 2
    embedder = _resolve_embedder(args.embedder)
    if embedder is None:
        return 2
    if not _validate_thresholds(args.threshold, args.warn_band):
        return 2

    # `--format html` writes a non-trivial multi-KB payload; refuse to
    # dump it into a terminal. Mirrors the loud-failure stance the
    # `update --force` flag takes elsewhere in this CLI.
    if args.format == "html" and not args.out:
        _eprint("error: --format html requires --out: HTML writes to a file, not stdout.")
        return 2

    rows: list[dict] = []
    entries: list[Entry] = []  # collected for --format html (ReportEntry | ErrorEntry)
    failed = 0
    skipped = 0
    # Which candidate keys actually matched a snapshot. A key that matches none is
    # an orphan: the operator's most likely mistakes are keying by absolute path,
    # by a since-renamed `snapshot.id`, or with a typo, and every one of them used
    # to produce a clean-looking report and exit 0 (#150, D-010).
    consumed: set[str] = set()
    # The directory-level uniqueness rule, from `validate`'s definition (#167).
    # `validate` has flagged `duplicate_id` since #49 and this path had no
    # equivalent, while being the path CI executes. Driven per file, in the same
    # sorted order `validate_snapshots` walks, so the two agree on *which* file
    # is the shadow rather than by two mirrored edits.
    #
    # Seeded with every relative path (#171). The lookup below reads TWO
    # namespaces -- `rel` then `snap.id` -- so the property this needs is that no
    # candidate key is claimed by two different snapshots. #167 made the id
    # namespace collision-free; an id spelled like another file's path still
    # handed one candidate to both, at `pass` / cosine 1.0 / exit 0.
    ids = FirstSeenIds(p.relative_to(snapshots_dir).as_posix() for p in snapshot_paths)
    for path in snapshot_paths:
        rel = path.relative_to(snapshots_dir).as_posix()
        # A malformed snapshot under the run dir is an operator input error, not
        # a regression: it must land as a clean `error:` + exit 2, not escape as
        # a raw traceback at exit 1 (the "regressions found" code). `run` aborts
        # on the first bad file by design (that's what the collecting-mode
        # `validate` command is for), but the abort should be legible. Mirrors
        # the `--candidates` handling above (cli.py) and the exit-code contract
        # from #93/#95, #94/#96, #89/#90. `SnapshotValidationError` subclasses
        # `ValueError`; `yaml.YAMLError` (a raw YAML syntax error from
        # `load_snapshot`) does not — so both are named explicitly (#99).
        try:
            snap = load_snapshot(path)
        except (OSError, UnicodeDecodeError, SnapshotValidationError, yaml.YAMLError) as e:
            _eprint(f"error: could not load snapshot {rel}: {e}")
            _eprint(
                f"hint: run 'prompt-snap validate {snapshots_dir}' to list every "
                "malformed snapshot in one pass."
            )
            return 2
        # A file whose id is already claimed is not a testable row (#167).
        # Left unchecked, the `snap.id in candidates` lookup below hands it the
        # *first* file's candidate: measured, that turns an honest `skipped`
        # into `verdict=pass, cosine=1.0, exit 0` for a snapshot that received
        # no candidate of its own. An `ErrorEntry` is what this package already
        # uses for "errored before a DiffResult could be produced ... rather
        # than a synthetic DiffResult that would fabricate numbers", it is
        # counted in `failed` so the run exits non-zero, and it carries into the
        # HTML artifact so the report cannot read "all pass" (#71). No new
        # verdict value and no README table change: the shape was already here.
        shadow = ids.shadow_reason_for(snap.id, rel)
        if shadow is not None:
            failed += 1
            rows.append(
                {
                    "snapshot_path": str(path),
                    "snapshot_id": snap.id,
                    "verdict": "error",
                    "cosine": None,
                    "threshold": resolve_effective_threshold(snap, args.threshold),
                    "warn_floor": _row_warn_floor(snap, args),
                    "embedder": embedder.model_name,
                    "snapshot_embedder": snap.canonical.embedding_model,
                    "slot_failures": [],
                    "notes": [shadow],
                }
            )
            entries.append(ErrorEntry(snapshot_id=snap.id, message=shadow))
            # A candidate keyed by this file's own path is not an orphan (#271):
            # it named a snapshot that exists, and the error row above already
            # reports why that snapshot was not compared. Unmarked, the orphan
            # rule fired first -- exit 2 with "matched no snapshot" and the
            # duplicate id never printed -- and under
            # --allow-unmatched-candidates one table listed this key as both
            # `error` and `unmatched`. Only `rel`: `snap.id` belongs to the
            # first-seen file, and the paths seeding `ids` (#171) mean no other
            # file can claim this one's path.
            consumed.add(rel)
            continue

        # Two rows naming this one snapshot, by path and by id (#237): the
        # cross-spelling form of the duplicate-key rule `_load_candidates`
        # enforces. Only the path row was used and marked consumed, so the id
        # row was reported "matched no snapshot" -- false -- and under
        # --allow-unmatched-candidates its candidate was never compared, at
        # exit 0. Refused whatever that flag says: it is not an orphan.
        if rel != snap.id and rel in candidates and snap.id in candidates:
            _eprint(
                f"error: snapshot {rel} is keyed twice in {args.candidates}: by its path "
                f"{rel!r} and by its id {snap.id!r}; keep one row"
            )
            return 2
        # `rel` takes precedence over `snap.id`, but check key membership
        # explicitly: an `or` chain treats a present empty-string candidate
        # (the model returned nothing — itself a regression) as missing and
        # silently skips it, letting the worst regression pass CI green.
        if rel in candidates:
            candidate = candidates[rel]
            consumed.add(rel)
        elif snap.id in candidates:
            candidate = candidates[snap.id]
            consumed.add(snap.id)
        else:
            candidate = None
        if candidate is None:
            skipped += 1
            rows.append(
                {
                    "snapshot_path": str(path),
                    "snapshot_id": snap.id,
                    "verdict": "skipped",
                    "cosine": None,
                    "threshold": resolve_effective_threshold(snap, args.threshold),
                    "warn_floor": _row_warn_floor(snap, args),
                    "embedder": embedder.model_name,
                    "snapshot_embedder": snap.canonical.embedding_model,
                    "slot_failures": [],
                    "notes": ["no candidate supplied"],
                }
            )
            continue
        try:
            result = diff_response(
                snap,
                candidate,
                embedder=embedder,
                threshold=args.threshold,
                warn_band=args.warn_band,
                force=args.force_embedder,
            )
        except (
            EmbedderModelMismatchError,
            EmbeddingDimensionMismatchError,
            NonFiniteEmbeddingError,
            WarnBandThresholdError,
        ) as e:
            # A dimension mismatch (dimension-blind D-006 guard passes, stored
            # vector length differs) must land as a per-row error like the
            # model-name mismatch, not crash the whole batch.
            #
            # WarnBandThresholdError joins them (#85): a low per-snapshot
            # `tolerance` lowers the effective threshold below the *default*
            # warn_band, so the #35 guard fires even though the operator never
            # set --warn-band. As a typed guard it lands as a per-row `error`
            # instead of escaping the loop and aborting every remaining snapshot.
            failed += 1
            rows.append(
                {
                    "snapshot_path": str(path),
                    "snapshot_id": snap.id,
                    "verdict": "error",
                    "cosine": None,
                    "threshold": resolve_effective_threshold(snap, args.threshold),
                    "warn_floor": _row_warn_floor(snap, args),
                    "embedder": embedder.model_name,
                    "snapshot_embedder": snap.canonical.embedding_model,
                    "slot_failures": [],
                    "notes": [str(e)],
                }
            )
            # Surface the error in the HTML artifact too — it's counted in
            # `failed` and exits non-zero, so the report must not silently omit
            # it and read as "all pass" (#71). Error rows have no DiffResult, so
            # they carry through as ErrorEntry rather than a fabricated one.
            entries.append(ErrorEntry(snapshot_id=snap.id, message=str(e)))
            continue
        rows.append(_row_for(path, snap, result))
        entries.append(
            ReportEntry(
                snapshot_id=snap.id,
                diff=result,
                candidate_text=candidate,
                baseline_text=snap.canonical.text,
            )
        )
        if result.verdict == "fail":
            failed += 1

    # Every candidate key that matched no snapshot (#150, D-010).
    #
    # `_load_candidates` already refuses a candidates file with ZERO rows -- "a run
    # with nothing to check is meaningless", exit 2. A file with N rows of which
    # none matched reaches the identical state by a quieter road, and used to exit
    # 0. Measured on the shipped examples, changing only the two keys:
    #
    #   correct (control)               total=2 failed=1 skipped=0   exit 1
    #   zero rows                       error: no candidate rows      exit 2
    #   2 rows, neither key matches     total=2 failed=0 skipped=2   exit 0  <--
    #   2 rows, one key matches         total=2 failed=0 skipped=1   exit 0  <--
    #
    # And the orphan rows were mentioned nowhere: not in the table, not in the
    # JSON, not on stderr. The lookup's own comment forty lines up names this
    # harm -- "silently skips it, letting the worst regression pass CI green" --
    # for the case where the candidate VALUE is empty; this is the same harm
    # reached through the KEY.
    #
    # This used to say there was "deliberately NO separate `skipped == total`
    # rule", because "the only other way to reach `skipped == total` is an
    # all-orphan file, which this catches". Every clause of that was true except
    # the last one, and only because of the flag consulted on the very next line
    # (#153).
    #
    # `--allow-unmatched-candidates` exists precisely so this rule does NOT fire.
    # So "which this catches" is false exactly when the flag is present -- which
    # is the one case where the second rule is not redundant but is the *only*
    # rule. Measured on the shipped examples, changing only the keys and the flag:
    #
    #   ALL keys orphaned, no flag                        exit 2
    #   ALL keys orphaned, --allow-unmatched-candidates   exit 0, skipped=2 of 2
    #   PARTIAL (1 of 2 snapshots), no flag               exit 0, skipped=1 of 2
    #
    # The middle row compared nothing at all and exited green. `skipped == total`
    # is the same "a run with nothing to check is meaningless" state
    # `_load_candidates` refuses for a zero-row file, reached by a third road.
    #
    # Rejecting a redundant rule was the right instinct; the redundancy just has
    # to be re-checked against every branch the same change introduced. "A second
    # rule could only fire where this one already does" is a coverage claim, and
    # an escape hatch is exactly what invalidates a coverage claim. The rule now
    # lives below the orphan block.
    unmatched = sorted(set(candidates) - consumed)
    if unmatched and not args.allow_unmatched_candidates:
        listed = ", ".join(repr(k) for k in unmatched[:10])
        more = f" (and {len(unmatched) - 10} more)" if len(unmatched) > 10 else ""
        _eprint(
            f"error: {len(unmatched)} candidate row(s) matched no snapshot under "
            f"{snapshots_dir}: {listed}{more}"
        )
        _eprint(
            "hint: keys are the snapshot path RELATIVE to --snapshots, or the "
            "snapshot's `id`. Pass --allow-unmatched-candidates to report them "
            "without failing (e.g. one shared candidates file across several "
            "snapshot dirs)."
        )
        return 2

    # Nothing was compared (#153). Independent of `--allow-unmatched-candidates`
    # on purpose: that flag turns off the *orphan* rule, and this is the rule the
    # flag must not be able to turn off, because a run that checked zero
    # snapshots is meaningless whatever the reason.
    #
    # Cannot false-positive on the workflow the flag exists for. A partial
    # candidates file has `skipped < total` by definition, and the shared-file
    # case the flag's help describes ("a single candidates file shared across
    # several snapshot directories") matches *some* rows in each directory it is
    # pointed at -- if none match, the file and the directory are mispaired,
    # which is the same operator error the orphan rule catches without the flag.
    #
    # `total == 0` never reaches here: an empty snapshots directory already
    # returns 2 ("no snapshot files under ..."), so this is never the vacuous
    # `0 == 0`.
    total = len(snapshot_paths)
    if skipped == total:
        _eprint(
            f"error: no snapshot was compared against a candidate "
            f"(total={total} skipped={total}); the run checked nothing"
        )
        _eprint(
            "hint: every snapshot was skipped for want of a candidate row. Check "
            "that --candidates keys match the snapshot paths relative to "
            "--snapshots (or their `id`), and that --snapshots points at the "
            "directory this candidates file was written for."
        )
        return 2

    rendered: str
    if args.format == "json":
        rendered = (
            json.dumps(
                {
                    "rows": rows,
                    "failed": failed,
                    "skipped": skipped,
                    # The keys, not just a count: this is a machine artifact, and
                    # "3 rows matched nothing" is not actionable without them.
                    "unmatched_candidates": unmatched,
                },
                indent=2,
            )
            + "\n"
        )
    elif args.format == "html":
        # Skipped snapshots and unmatched keys have no entry to render, and the
        # HTML used to drop them: under `--allow-unmatched-candidates` the CI
        # artifact read as a complete, clean run that text and JSON report as
        # partial (#249). D-010's flag turns off the failure, not the report.
        rendered = render_report(
            entries,
            skipped=[r["snapshot_id"] for r in rows if r["verdict"] == "skipped"],
            unmatched=unmatched,
        )
    else:
        rendered = _format_text_table(
            rows,
            failed=failed,
            skipped=skipped,
            total=len(snapshot_paths),
            unmatched=unmatched,
        )

    if args.out:
        if (rc := _write_output(args.out, rendered)) is not None:
            return rc
    else:
        # text/json keep their trailing newline, so `end=""`; `print()`'s
        # default would add a second one. Through the funnel, not
        # `sys.stdout.write`, because `rendered` carries snapshot ids read off
        # the filesystem and stdout is a strict stream (#163).
        _print(rendered, end="")
    return 1 if failed > 0 else 0


def _format_text_table(
    rows: Sequence[dict],
    *,
    failed: int,
    skipped: int,
    total: int,
    unmatched: Sequence[str] = (),
) -> str:
    # `render_classified`, not a bare `.3f` (#179). The `verdict` column sits
    # directly beside this one and the table carries **no threshold at all**, so
    # D-012's and D-013's rule -- which is about a value and the threshold in the
    # same string -- provably cannot reach here. Measured at the shipped
    # `DEFAULT_THRESHOLD = 0.85`, three rows of one table read `0.850` with
    # `fail`, `pass`, `pass`; and since the gate is `>=`, `0.850` beside `fail`
    # claims both "at or above the threshold" and "did not reach it".
    #
    # Per row against that row's own `threshold`, because per-snapshot
    # tolerances make two rows legitimately showing one cosine with different
    # verdicts *correct* -- a run-level number would be the wrong unit.
    cells = [
        None
        if row["cosine"] is None
        else render_classified(
            row["cosine"],
            row["threshold"],
            places=_TABLE_COSINE_PLACES,
            # Under a warn band the verdict is also decided at the floor (#203).
            others=() if row.get("warn_floor") is None else (row["warn_floor"],),
        )
        for row in rows
    ]
    # The column width is derived from the widest cell rather than hardcoded, so
    # a row that had to widen does not break the alignment of every other row.
    # `_TABLE_COSINE_WIDTH` is the floor, which is what keeps an ordinary table
    # byte-identical to the four README blocks that pin it.
    width = max([_TABLE_COSINE_WIDTH, *(len(c) for c in cells if c is not None)])
    lines: list[str] = [
        f"# prompt-snap run  total={total} failed={failed} skipped={skipped} "
        f"unmatched={len(unmatched)}",
        f"{'verdict':8} {'cosine':>{width + 1}}  snapshot",
        f"{'-' * 8} {'-' * (width + 1)}  {'-' * 24}",
    ]
    for row, cell in zip(rows, cells, strict=True):
        cosine = f"{'-.--':>{width}} " if cell is None else f"{cell:>{width}} "
        lines.append(f"{row['verdict']:8} {cosine}  {row['snapshot_path']}")
        for note in row["notes"]:
            lines.append(f"    - {note}")
    # Only reachable under --allow-unmatched-candidates; without the flag the
    # command has already returned 2. Listed rather than counted, for the same
    # reason the JSON carries the keys.
    for key in unmatched:
        lines.append(f"unmatched   -.--   (candidate key {key!r} matched no snapshot)")
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------
# `update` — re-baseline one snapshot
# ----------------------------------------------------------------------


def _update_command(args: argparse.Namespace) -> int:
    if not args.force:
        _eprint(
            "error: refusing to update without --force "
            "(prevents accidental re-baselining of a failing snapshot)"
        )
        return 2

    # A malformed/missing snapshot is an operator input error: land it as a clean
    # `error:` + exit 2, not a raw traceback at exit 1. `run` got this guard in
    # #99; `update` reads through the same `load_snapshot` seam and needs it too.
    # The `resolve()` is inside the guard as it is in `diff`: for a relative
    # path it raises `FileNotFoundError` when the working directory has been
    # removed (#334).
    try:
        snapshot_path = _resolved(args.snapshot)
        snap = load_snapshot(snapshot_path)
    except (OSError, UnicodeDecodeError, SnapshotValidationError, yaml.YAMLError) as e:
        _eprint(f"error: could not load snapshot {args.snapshot}: {e}")
        return 2
    embedder = _resolve_embedder(args.embedder)
    if embedder is None:
        return 2

    try:
        new_text = _read_text_arg(
            args.canonical, args.canonical_stdin, flag="--canonical", noun="canonical"
        )
    except _UsageError as e:
        _eprint(str(e))
        return 2
    # The new baseline must pass this snapshot's own structural contract (#207).
    # It was saved unchecked, so a canonical missing its declared slots became
    # a baseline that fails a diff against ITSELF (cosine 1.0, every slot
    # missing) -- and every later run of that text went red. The check is shared
    # with `validate` and `save_snapshot`, the writers this one left open (#276).
    failing = canonical_slot_failures(snap.response_shape.structured_slots, new_text)
    if failing:
        listed = describe_slot_failures(failing)
        _eprint(
            f"error: refusing to re-baseline {args.snapshot}: the new canonical fails "
            f"this snapshot's own structured_slots ({listed}), so it would fail a diff "
            "against itself. Fix the text, or edit response_shape.structured_slots "
            "first. Nothing was written."
        )
        return 2
    new_embedding = embedder.embed(new_text)
    new_canonical = CanonicalResponse(
        text=new_text,
        embedding=new_embedding,
        embedding_model=embedder.model_name,
    )
    updated = Snapshot(
        id=snap.id,
        prompt=snap.prompt,
        response_shape=snap.response_shape,
        canonical=new_canonical,
        schema_version=snap.schema_version,
        created_at=snap.created_at,
        notes=snap.notes,
        # Preserve the author's per-snapshot tolerance (issue #10) across a
        # re-baseline — same "don't trample author intent" rule as notes
        # below. Omitting it silently reverted a tuned threshold to the
        # per-run default and quietly changed the diff verdict (#61).
        tolerance=snap.tolerance,
    )
    # Stamp the canonical re-baseline timestamp into notes if no notes field
    # already exists; otherwise leave the user-supplied notes alone so we
    # don't trample author intent.
    if not updated.notes:
        updated.notes = f"re-baselined {datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}"
    # `save_snapshot` writes through `atomic_write_text`; an unwritable snapshot
    # path (read-only file/dir, unwritable parent) otherwise escaped as a raw
    # OSError traceback at exit 1. Translate to the error: + exit-2 contract,
    # the write-seam sibling of the read-seam guards (#99/#111).
    try:
        save_snapshot(updated, snapshot_path)
    except OSError as e:
        _eprint(f"error: failed to write {snapshot_path}: {e}")
        return 2
    _print(f"updated {snapshot_path}: embedder={embedder.model_name} text_len={len(new_text)}")
    return 0


class _UsageError(Exception):
    """A CLI usage error that callers translate to a clean stderr line + exit 2.

    `_read_text_arg` previously signaled with `raise SystemExit(str)`, which
    prints the string but exits with code **1** — the "regressions found" code —
    for what is a usage error. Raising a typed error instead lets `_diff_command`
    / `_update_command` (both already return `int`) honor the `0/1/2` contract
    (#94).
    """


def _read_text_arg(literal: str | None, from_stdin: bool, *, flag: str, noun: str) -> str:
    """Read one text argument from `--<flag>` or `--<flag>-stdin`.

    Shared by `update` (`--canonical`) and `diff` (`--candidate`), which is
    why the flag and the noun are parameters (#183). Both messages used to be
    hard-coded -- one to `update`'s flags, the other to `diff`'s noun -- so
    `diff --candidate x --candidate-stdin` was told to "pass --canonical OR
    --canonical-stdin", flags `diff` does not have.
    """
    if literal is not None and from_stdin:
        raise _UsageError(f"error: pass {flag} OR {flag}-stdin, not both")
    # Neither flag is a missing argument, not blank text (#257): `literal or ""`
    # used to fold it into the "was empty" message below, so `update --force
    # --snapshot x` blamed text the operator never passed.
    if literal is None and not from_stdin:
        raise _UsageError(f"error: pass {flag} or {flag}-stdin")
    if from_stdin:
        # argv decodes under `surrogateescape`, so a non-UTF-8 byte there reaches
        # #227's `_unencodable` check below as a lone surrogate. `sys.stdin` is
        # strict, so the same byte raised UnicodeDecodeError here instead -- a
        # traceback at exit 1, the regression code (#269).
        try:
            text = sys.stdin.read()
        except UnicodeDecodeError as e:
            raise _UsageError(
                f"error: {flag}-stdin input is not valid {e.encoding}: byte "
                f"{e.object[e.start : e.start + 1]!r} at offset {e.start} ({e.reason})"
            ) from e
    else:
        text = literal or ""
    text = text.strip()
    if not text:
        raise _UsageError(f"error: {noun} text was empty after stripping whitespace")
    where = _unencodable(text)
    if where is not None:
        raise _UsageError(f"error: {noun} text contains {where}")
    return text


# ----------------------------------------------------------------------
# `diff` — ad-hoc single snapshot
# ----------------------------------------------------------------------


def _diff_command(args: argparse.Namespace) -> int:
    # `--format html` writes a non-trivial multi-KB payload; refuse to
    # dump it into a terminal. Mirrors the loud-failure stance `run`
    # takes on the same arg (post-#29) and `update --force` elsewhere.
    if args.format == "html" and not args.out:
        _eprint("error: --format html requires --out: HTML writes to a file, not stdout.")
        return 2

    # A malformed/missing snapshot is an operator input error: land it as a clean
    # `error:` + exit 2, not a raw traceback at exit 1 (the "regressions found"
    # code). `run` got this guard in #99; `diff` reads through the same
    # `load_snapshot` seam and already honors exit 2 for its other inputs below.
    try:
        snap = load_snapshot(_resolved(args.snapshot))
    except (OSError, UnicodeDecodeError, SnapshotValidationError, yaml.YAMLError) as e:
        _eprint(f"error: could not load snapshot {args.snapshot}: {e}")
        return 2
    embedder = _resolve_embedder(args.embedder)
    if embedder is None:
        return 2
    if not _validate_thresholds(args.threshold, args.warn_band):
        return 2
    try:
        candidate = _read_text_arg(
            args.candidate, args.candidate_stdin, flag="--candidate", noun="candidate"
        )
    except _UsageError as e:
        _eprint(str(e))
        return 2
    try:
        result = diff_response(
            snap,
            candidate,
            embedder=embedder,
            threshold=args.threshold,
            warn_band=args.warn_band,
            force=args.force_embedder,
        )
    except (
        EmbedderModelMismatchError,
        EmbeddingDimensionMismatchError,
        NonFiniteEmbeddingError,
        # The sibling `run` command catches this too (#85): a per-snapshot
        # `tolerance` below the default warn band lowers the effective threshold
        # under warn_band and fires the #35 guard even though no --warn-band was
        # set. As a typed error it must land as a clean `error:` + exit 2 here,
        # not escape as a raw traceback (exit 1) — the diff-side completion of #85.
        WarnBandThresholdError,
    ) as e:
        _eprint(f"error: {e}")
        return 2

    rendered: str
    if args.format == "json":
        rendered = json.dumps(_serialize_diff(result), indent=2) + "\n"
    elif args.format == "html":
        rendered = render_report(
            [
                ReportEntry(
                    snapshot_id=snap.id,
                    diff=result,
                    candidate_text=candidate,
                    baseline_text=snap.canonical.text,
                )
            ]
        )
    else:
        rendered = _format_diff_text(result)

    if args.out:
        if (rc := _write_output(args.out, rendered)) is not None:
            return rc
    else:
        # text/json keep their trailing newline, so `end=""` avoids the
        # doubled newline `print()`'s default would add. Through the funnel
        # (#163): `rendered` interpolates the operator's `--snapshot` path.
        _print(rendered, end="")
    return 0 if result.verdict != "fail" else 1


#: Decimal places the CLI's `cosine:` line has always published, and the width
#: `tests/test_readme_cli_tour_examples.py` pins byte-for-byte. Deliberately not
#: `diff.COMPARISON_PLACES` — this surface and the notes disagree about width,
#: and #177 is what happens when one of them silently adopts the other's.
_CLI_COSINE_PLACES = 4

#: The `run` text table's cosine column: three places, and a six-character floor
#: on the column width. Both are what the four README blocks pinning this table
#: already publish, so an ordinary run stays byte-identical; a near-threshold row
#: widens past the floor and the header and rule widen with it (#179).
_TABLE_COSINE_PLACES = 3
_TABLE_COSINE_WIDTH = 6


def _decimal_places(rendered: str) -> int:
    """Digits after the point in a fixed-point rendering, 0 when there is none."""
    _, _, frac = rendered.partition(".")
    return len(frac)


def _format_diff_text(result: DiffResult) -> str:
    """Render the human-readable text shape of a single `diff_response` result.

    Pre-#31 this was inlined as a sequence of `print()` calls in
    `_diff_command`. Extracted into a string-returning helper so the
    sink decision (`--out` vs. stdout) lives in one place and the text
    shape is exercisable from tests without `capsys`.
    """
    # `render_comparison`, not a bare `.4f` against an unformatted threshold
    # (#177). #175 excluded this line on two claims and both were false. The
    # first — different precisions plus trailing zeros mean the two can never
    # render alike — holds only while the threshold's `repr` has fewer than
    # four decimals; `--threshold 0.8501` renders `0.8501` on both sides. The
    # second — "the sentence asserts no ordering" — is true of the sentence and
    # false of the output, because `verdict:` is the line directly above, and
    # the gate is `>=`, so a cosine equal to the threshold *passes*.
    # Four places, the width this line has always published and the one the
    # README CLI tour pins. Passed explicitly rather than defaulted — see
    # `render_comparison`'s docstring on why that parameter is required.
    # `exact_other`: `result.threshold` is `--threshold` as the operator typed
    # it (#181). At four places a run gated at 0.85004 printed `threshold 0.8500`
    # here, and this line is the one a reader copies back into the flag.
    score_str, thr_str = render_comparison(
        result.cosine_score, result.threshold, places=_CLI_COSINE_PLACES, exact_other=True
    )
    floor_part = ""
    if result.warn_floor is not None:
        # Under a warn band the verdict is also decided at the floor (#231).
        # Widened against the threshold alone, a `warn` and a `fail` result
        # either side of the floor both printed `cosine: 0.6593`. This is the
        # rule #203 gave `run`'s table, the HTML report and the JSON, which
        # missed this line: widen against both boundaries and state the floor.
        # Score and threshold stay at one precision on this line (#177/#181):
        # widen whichever is narrower until both agree.
        places = _CLI_COSINE_PLACES
        while True:
            score_str = render_classified(
                result.cosine_score,
                result.threshold,
                places=places,
                others=(result.warn_floor,),
            )
            _, thr_str = render_comparison(
                result.cosine_score,
                result.threshold,
                places=_decimal_places(score_str),
                exact_other=True,
            )
            if _decimal_places(thr_str) <= _decimal_places(score_str):
                break
            places = _decimal_places(thr_str)
        _, floor_str = render_comparison(
            result.cosine_score, result.warn_floor, places=places, exact_other=True
        )
        floor_part = f" · warn floor {floor_str}"
    lines: list[str] = [
        f"verdict: {result.verdict}",
        f"cosine:  {score_str} (threshold {thr_str}){floor_part}",
        f"embedder: {result.embedder_model}  (snapshot: {result.snapshot_embedding_model})",
    ]
    if result.slot_deltas:
        lines.append("slots:")
        for d in result.slot_deltas:
            marker = "FAIL" if d.is_failure else "ok"
            lines.append(f"  [{marker}] {d.name}: {d.status}")
    if result.notes:
        lines.append("notes:")
        for note in result.notes:
            lines.append(f"  - {note}")
    return "\n".join(lines) + "\n"


def _serialize_diff(result: DiffResult) -> dict:
    # Field-by-field contract now lives on DiffResult.to_dict (#51) so
    # downstream consumers of `prompt-snap diff --json` bind to the
    # dataclass's explicit shape, not whatever asdict happens to emit.
    return result.to_dict()


# ----------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------


def _stats_command(args: argparse.Namespace) -> int:
    """Aggregate stats over a snapshots directory.

    Exit codes mirror the ``run`` subcommand convention:
    - ``0`` on a populated directory.
    - ``2`` on a missing directory, one with no matching files, or one
      containing a malformed snapshot. ``collect_stats`` translates a
      bad snapshot (invalid YAML / schema-invalid / unreadable) into a
      ``StatsError`` naming the file + a ``validate`` hint, so it lands
      as a clean ``error:`` + exit 2 rather than a raw traceback — the
      same contract ``run`` honors since #99 (#115).
    """
    try:
        report = collect_stats(args.snapshots)
    except StatsError as e:
        _eprint(f"error: {e}")
        return 2
    if args.as_json:
        _print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    else:
        _print(render_summary(report))
    return 0


def _validate_command(args: argparse.Namespace) -> int:
    """Lint a snapshots directory; exit 0 clean / 1 findings / 2 missing-dir.

    Mirrors ``eval-harness validate`` exit-code shape so CI consumers
    can chain validators uniformly. Findings print one per stderr line
    (with the file's path relative to the validated directory and the
    code); a one-line totals row goes to stdout. ``--json`` emits the
    full ``ValidationReport`` dict instead of the human-readable
    summary.
    """
    try:
        report = validate_snapshots(args.snapshots)
    except FileNotFoundError as e:
        _eprint(f"error: snapshots directory not found: {e}")
        return 2
    except OSError as e:
        # Directory-level only. A *per-file* read failure used to land here too
        # and take the whole report down at exit 2 — nothing reported about any
        # other file in the pass, under a message blaming a walk that had in fact
        # succeeded. Those are `unreadable` findings now (#133), so anything
        # still reaching this arm really is a failure to enumerate the directory.
        _eprint(f"error: failed to walk snapshots directory: {e}")
        return 2

    if args.as_json:
        rendered = json.dumps(report.to_dict(), indent=2, sort_keys=True) + "\n"
    else:
        # Findings go to stderr regardless of --out so the operator's diagnostic
        # channel is preserved even when stdout is captured to a file. Parity
        # with llm-eval-harness validate (#66) and chunking_lab.validate (#45).
        for finding in report.findings:
            _eprint(f"{finding.path} [{finding.code}]: {finding.reason}")
        status = "ok" if report.ok else "fail"
        rendered = (
            f"{status}: {args.snapshots} files={report.n_files} valid={report.n_valid} "
            f"findings={len(report.findings)}\n"
        )
    if args.out:
        if (rc := _write_output(args.out, rendered)) is not None:
            return rc
    else:
        _print(rendered, end="")
    return 0 if report.ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt-snap",
        description="CLI for prompt-regression-suite: run / update / diff snapshots.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser(
        "run",
        help="Walk a snapshots dir, diff each against candidates, exit non-zero on failure.",
        description="Diff a directory of snapshots against a JSONL of candidate responses.",
    )
    run_p.add_argument("--snapshots", required=True, help=_SNAPSHOT_DIR_HELP)
    run_p.add_argument(
        "--candidates",
        required=True,
        help='JSONL of {"snapshot": "<path-or-id>", "candidate": "<text>"} rows.',
    )
    run_p.add_argument(
        "--allow-unmatched-candidates",
        action="store_true",
        help=(
            "Report candidate rows that matched no snapshot instead of failing "
            "with exit 2. For the one legitimate case: a single candidates file "
            "shared across several snapshot directories."
        ),
    )
    run_p.add_argument("--embedder", default="hash", help="Embedder name (default: hash).")
    run_p.add_argument(
        "--threshold", type=float, default=DEFAULT_THRESHOLD, help="Cosine pass threshold."
    )
    run_p.add_argument(
        "--warn-band",
        type=float,
        default=DEFAULT_WARN_BAND,
        help="Width of the warn band immediately below the threshold.",
    )
    run_p.add_argument(
        "--format",
        choices=("text", "json", "html"),
        default="text",
        help="Output format (default: text). `html` renders the same report as render_report() and requires --out.",
    )
    run_p.add_argument(
        "--out",
        default=None,
        help="Write the rendered output to this path (parent dirs created). Required for --format html.",
    )
    run_p.add_argument(
        "--force-embedder",
        action="store_true",
        help="Skip the embedder-model-vs-snapshot-model mismatch guard (D-006).",
    )

    update_p = sub.add_parser(
        "update",
        help="Re-baseline a single snapshot's canonical response. REQUIRES --force.",
    )
    update_p.add_argument("--snapshot", required=True, help="Path to a *.snapshot.yaml file.")
    update_p.add_argument(
        "--canonical",
        default=None,
        help="New canonical response text (pass --canonical-stdin to read from stdin instead).",
    )
    update_p.add_argument(
        "--canonical-stdin", action="store_true", help="Read the new canonical text from stdin."
    )
    update_p.add_argument("--embedder", default="hash", help="Embedder name (default: hash).")
    update_p.add_argument(
        "--force",
        action="store_true",
        help="Required. Without this flag, `update` refuses to write to prevent silent re-baselining.",
    )

    diff_p = sub.add_parser(
        "diff",
        help="Ad-hoc diff: compare one candidate response against one snapshot.",
    )
    diff_p.add_argument("--snapshot", required=True, help="Path to a *.snapshot.yaml file.")
    diff_p.add_argument(
        "--candidate",
        default=None,
        help="Candidate response text (or pass --candidate-stdin to read from stdin).",
    )
    diff_p.add_argument(
        "--candidate-stdin", action="store_true", help="Read the candidate text from stdin."
    )
    diff_p.add_argument("--embedder", default="hash", help="Embedder name (default: hash).")
    diff_p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    diff_p.add_argument("--warn-band", type=float, default=DEFAULT_WARN_BAND)
    diff_p.add_argument(
        "--format",
        choices=("text", "json", "html"),
        default="text",
        help=(
            "Output format (default: text). `html` renders a one-entry "
            "report via render_report() and requires --out."
        ),
    )
    diff_p.add_argument(
        "--out",
        default=None,
        help=(
            "Write the rendered output to this path (parent dirs created). "
            "Required for --format html. Parity with `run --out`."
        ),
    )
    diff_p.add_argument(
        "--force-embedder",
        action="store_true",
        help="Skip the embedder-model-vs-snapshot-model mismatch guard (D-006).",
    )

    stats_p = sub.add_parser(
        "stats",
        help="Aggregate population stats over a snapshots directory.",
        description=(
            "Walk a snapshots directory and emit per-model, per-embedder, per-tolerance, "
            "and per-slot-count summaries. Useful before a big model upgrade."
        ),
    )
    stats_p.add_argument("snapshots", help=_SNAPSHOT_DIR_HELP)
    stats_p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit the report as JSON instead of the human-readable summary.",
    )

    validate_p = sub.add_parser(
        "validate",
        help="Lint a snapshots dir in collecting mode; report every malformed file in one pass.",
        # The code list is built from FINDING_CODES, not hand-written: #133 added
        # `unreadable` and locked the docstring and README copies of the list, and
        # this one kept the pre-#133 five (#253).
        description=(
            "Walk a snapshots directory and surface every malformed file in a "
            f"single pass (finding codes: {' / '.join(FINDING_CODES)}). Pre-flight "
            "before `run`. Exit codes: 0 clean / 1 findings / 2 missing directory."
        ),
    )
    validate_p.add_argument("snapshots", help=_SNAPSHOT_DIR_HELP)
    validate_p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit the report as JSON instead of the human-readable summary.",
    )
    validate_p.add_argument(
        "--out",
        default=None,
        help=(
            "Write the rendered output to this path instead of stdout. Parent dirs "
            "are auto-created via prompt_regression/io.atomic_write_text. Parity with "
            "`run --out`, llm-eval-harness `validate --out` (#66), chunking-strategies-lab "
            "`validate --out` (#45). Findings still print to stderr in human-readable mode "
            "even when --out is set, so the operator's diagnostic channel is preserved."
        ),
    )

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    # The whole command, argument parsing included, runs with a stderr that
    # exists: started with `2>&-` there is none, and both this package's
    # diagnostics and argparse's usage text were written to stdout (#351).
    with standing_in_for_a_missing_stderr():
        return _main(argv)


def _main(argv: Iterable[str] | None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "run":
        return _run_command(args)
    if args.command == "update":
        return _update_command(args)
    if args.command == "diff":
        return _diff_command(args)
    if args.command == "stats":
        return _stats_command(args)
    if args.command == "validate":
        return _validate_command(args)
    parser.error(f"unknown command {args.command!r}")
    return 2  # unreachable


if __name__ == "__main__":
    raise SystemExit(main())
