"""YAML load/save for Snapshot objects.

Round-trip identity is the contract: ``load_snapshot(save_snapshot(s)) == s``
for any snapshot whose fields validate. Reader is strict about schema
version mismatches — that's the diff-layer's escape hatch when an old
snapshot would otherwise be silently misinterpreted.

Writes route through ``atomic_write_text`` (#39) so an interrupted
``save_snapshot`` cannot leave a snapshot YAML zero-length or partial.
"""

from __future__ import annotations

import contextlib
import errno
import fnmatch
import io
import math
import os
import re
import secrets
import stat
import sys
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime
from os import PathLike
from pathlib import Path
from typing import Any, TextIO

import yaml

from .diff import canonical_slot_failures, describe_slot_failures
from .schema import SCHEMA_VERSION, Snapshot, SnapshotValidationError

PathArg = str | PathLike[str]

#: The one definition of what counts as a snapshot file on disk (#135).
#:
#: The opinionated ``*.snapshot.yaml`` convention is preferred for fresh
#: projects (it clearly distinguishes snapshot files from other YAML in the
#: repo), but the plain ``.yml`` / ``.yaml`` extensions are also accepted so
#: the committed ``examples/snapshots/*.yml`` files — and whatever convention
#: an operator already uses — work without renames.
#:
#: This lived in three modules (``cli``, ``validate``, ``stats``) behind
#: comments asking the next author to keep them in sync. They had already
#: drifted: ``stats`` carried only the last two patterns, so it reported a
#: narrower "patterns considered" list than its siblings. The set of files
#: walked happened to stay identical, because the two patterns it kept are
#: supersets of the two it dropped — an accident, not a design.
#:
#: ``io`` is the home because it imports only ``schema``, and ``cli``,
#: ``validate``, and ``stats`` all already import it. That sidesteps the
#: circular import (``cli`` pulls in ``validate``) which is why these were
#: separate in the first place.
SNAPSHOT_GLOBS: tuple[str, ...] = (
    "*.snapshot.yaml",
    "*.snapshot.yml",
    "*.yml",
    "*.yaml",
)


def iter_snapshot_paths(snapshots_dir: PathArg) -> list[Path]:
    """Every snapshot file under ``snapshots_dir``, recursively, deduped.

    Patterns overlap (``*.yml`` also matches ``*.snapshot.yml``), so a file
    matching more than one is yielded once. The result is sorted, so callers
    get a stable order regardless of filesystem enumeration order.

    Extension matching is **case-insensitive** (#144). It used to be
    ``root.rglob(pattern)``, and ``pathlib``'s glob is case-sensitive on every
    platform, so a snapshot whose extension was not lowercase was invisible to
    the whole suite. Measured on seven well-formed files in one directory::

        one.snapshot.yaml     WALKED
        two.snapshot.yaml     WALKED
        three.snapshot.YAML   SILENTLY SKIPPED
        four.SNAPSHOT.yaml    WALKED
        five.Yml              SILENTLY SKIPPED
        six.yaml              WALKED
        seven.YML             SILENTLY SKIPPED

        found: 4 of 7   ->   validate_snapshots reported CLEAN

    All three consumers share this walker -- ``validate``, ``stats``, and
    ``cli._run_command``, the regression check itself -- so those three files
    were not merely unvalidated, they were never *run*. The `run` summary then
    reports ``total=len(snapshot_paths)``, which counts only what was walked, so
    there is nothing for an operator to notice the gap against. The
    "no snapshot files" error only fires on *zero* matches, which is the one
    case a real repository never hits.

    Note ``four.SNAPSHOT.yaml`` was walked while ``three.snapshot.YAML`` was
    not: only the final extension's case mattered, so the old behaviour was not
    even consistent across mixed-case names. And on a case-insensitive
    filesystem (APFS, NTFS) those two spellings denote the *same file*, yet the
    match was case-sensitive regardless -- so whether a snapshot ran depended on
    how it happened to be typed, not on anything the filesystem treats as
    meaningful.

    This restores what ``SNAPSHOT_GLOBS`` above already says it is for:
    "whatever convention an operator already uses -- work without renames".

    ``SNAPSHOT_GLOBS`` stays the single definition. #135 consolidated it here
    after three modules had drifted, so the matching is done *against* it rather
    than by re-listing the extensions with case variants.

    A directory under ``snapshots_dir`` that cannot be listed raises the
    ``OSError`` from listing it, naming that directory (#353). See
    :func:`walk_snapshot_paths`, which is the walk itself and returns such
    directories instead of raising, for a caller that collects.
    """
    paths, unlistable = walk_snapshot_paths(snapshots_dir)
    if unlistable:
        raise unlistable[0][1]
    return paths


def walk_snapshot_paths(snapshots_dir: PathArg) -> tuple[list[Path], list[tuple[Path, OSError]]]:
    """The walk behind :func:`iter_snapshot_paths`, in collecting mode (#353).

    Returns ``(paths, unlistable)``. ``paths`` is what ``iter_snapshot_paths``
    documents. ``unlistable`` is every directory the walk reached and could not
    list, each with the ``OSError`` from listing it, sorted by path.

    The walk used to be ``root.rglob("*")``, and ``pathlib``'s recursive glob
    drops a ``PermissionError`` from scanning a directory. A subdirectory at
    mode 000 was left out with no diagnostic, so ``validate``, ``stats`` and
    ``run`` each reported the smaller set as the whole one and exited 0.
    Measured on two valid files, ``a.yml`` and ``team_b/b.yml``, after
    ``chmod 000 team_b``, on Python 3.11, 3.12 and 3.14::

        validate   ok: snaps files=1 valid=1 findings=0   exit 0
        stats      snapshots: 1 under snaps               exit 0

    That is the summary "that counted only the files it had walked" described
    under #144 above, reached through a directory instead of an extension.

    The listing is done here with ``os.scandir`` so that the error is seen.
    For a tree in which every directory can be listed the result is the same
    list ``rglob("*")`` gave: every entry of every directory is a candidate,
    a real directory is descended into, and a symbolic link to a directory is
    a candidate but is not descended into (the standard library's policy,
    which #312 discusses and this change leaves as it is).
    ``tests/test_walk_unlistable_directory.py`` compares the two over a varied
    tree.

    A directory that is gone by the time it is listed (removed, or replaced by
    a file, while the walk runs) is not reported: it has no snapshots to leave
    out.
    """
    root = Path(snapshots_dir)
    seen: set[Path] = set()
    out: list[Path] = []
    unlistable: list[tuple[Path, OSError]] = []
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as it:
                entries = list(it)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            unlistable.append((directory, e))
            continue
        for entry in entries:
            p = directory / entry.name
            try:
                descend = entry.is_dir(follow_symlinks=False)
            except OSError:
                descend = False
            if descend:
                pending.append(p)
            # One walk, matching each name case-insensitively against the
            # patterns -- rather than one glob per pattern -- because the glob
            # is where the case-sensitivity lives (#144). The patterns are
            # already lowercase, so lowering the candidate name is all that is
            # needed.
            #
            # Deliberately NOT filtered to `is_file()`. A *directory* whose name
            # matches a snapshot glob is yielded, exactly as the old per-pattern
            # `rglob` yielded it, so `validate` still reports it as an
            # `unreadable` finding rather than aborting the walk (#133).
            # Filtering it here would make it vanish silently -- the same class
            # of defect #144 exists to fix, reintroduced one line away.
            name = entry.name.lower()
            if (
                any(fnmatch.fnmatchcase(name, pattern) for pattern in SNAPSHOT_GLOBS)
                and p not in seen
            ):
                seen.add(p)
                out.append(p)
    out.sort()
    unlistable.sort(key=lambda pair: pair[0])
    return out, unlistable


# Cap the target basename's contribution to the temp filename. The temp name is
# `.<base>.<random>.tmp`; the affixes add ~13-20 bytes, so prepending a full
# basename that is itself near NAME_MAX (255 on ext4/APFS) overflows the limit
# and the write fails with `OSError: [Errno 63] File name too long` — even though
# a plain `Path.write_text` of that same target succeeds (sibling of
# rag-production-kit#128 and mcp-server-cookbook#96). The base in the temp name
# is cosmetic (`ls`-ability); uniqueness comes from the random component
# `_open_temp` appends (and its `O_EXCL` retry), so truncating it is safe. Budget is in BYTES (NAME_MAX is a byte
# limit) and we trim on a char boundary so multibyte names are never split
# mid-codepoint.
_MAX_TEMP_BASE_BYTES = 200


def _name_bytes(base: str) -> int:
    """Length of *base* in the bytes the filesystem actually sees.

    ``os.fsencode``, not ``base.encode("utf-8")`` (#159). Both halves of the
    comment above are true and the old implementation still counted the wrong
    bytes: NAME_MAX limits the bytes handed to the kernel, which is
    ``os.fsencode`` — ``sys.getfilesystemencoding()`` together with
    ``sys.getfilesystemencodeerrors()``, i.e. ``surrogateescape`` on POSIX.

    That handler is why the distinction bites rather than being pedantry. A
    path byte that is not valid UTF-8 arrives in Python as a lone surrogate in
    ``U+DC80..U+DCFF``, and strict ``str.encode("utf-8")`` refuses to encode
    it — so ``_cap_base_for_temp`` used to raise ``UnicodeEncodeError`` on a
    destination the OS can name, *before* reaching the length question.
    ``sys.argv`` decodes with the same handler, so a shell
    ``--out $'report\\xff'`` is enough.

    ``UnicodeEncodeError`` is a ``ValueError``, so none of the three write-seam
    guards catches it: ``cli._write_output`` (the shared ``run`` / ``diff`` /
    ``validate`` ``--out`` seam), ``cli``'s ``update`` snapshot save, and
    ``scripts/render_regression_demo.py`` all catch ``OSError`` alone. The
    interpreter's uncaught-exception path then exits 1 — and 1 is not a generic
    error in this CLI. The read-seam guards name it every time they are
    explained: a bad input "must land as a clean ``error:`` + exit 2, not
    escape ``main`` as a raw traceback at exit 1 — the *regressions found*
    code". On a clean snapshots directory that hands a gating CI job the answer
    "regressions were found" over a byte in the filename.

    ``os.fsencode`` never raises: ``surrogateescape`` on POSIX,
    ``surrogatepass`` on Windows, so every ``str`` a ``Path`` can hold
    round-trips. For a name that is valid UTF-8 it returns exactly the old
    number, so the budget is unchanged for every name that worked before.
    """
    return len(os.fsencode(base))


def _cap_base_for_temp(base: str) -> str:
    if _name_bytes(base) <= _MAX_TEMP_BASE_BYTES:
        return base
    out = base
    while out and _name_bytes(out) > _MAX_TEMP_BASE_BYTES:
        out = out[:-1]
    return out


# How many random names `_open_temp` tries before giving up. Mirrors
# `tempfile.TMP_MAX`; a collision on 32 random bits is already vanishingly rare.
_TEMP_ATTEMPTS = 10000


def _open_temp(target: Path) -> tuple[TextIO, Path]:
    """Create ``.<base>.<random>.tmp`` beside *target*; return ``(file, path)``.

    The file is created with mode ``0o666`` so the KERNEL applies the process
    umask, exactly as ``Path.write_text`` / ``open(..., "w")`` do (#189). This
    replaced ``tempfile.NamedTemporaryFile``, which always creates 0600
    whatever the umask is, so every snapshot and ``--out`` artifact came out
    owner-only. The umask is deliberately never read through
    ``os.umask(0); os.umask(old)``: that sets a process-wide umask of 0 for
    every other thread until it is restored.

    The temp file stays in the target's directory so ``os.replace`` is a
    same-filesystem rename. The descriptor goes through ``open(..., opener=)``
    so the file object owns it from birth; if ``open`` fails after the file was
    created, this function unlinks it, so no ``.tmp`` is left behind.
    """
    prefix = f".{_cap_base_for_temp(target.name)}."
    for _ in range(_TEMP_ATTEMPTS):
        candidate = target.parent / f"{prefix}{secrets.token_hex(4)}.tmp"
        created = False

        def _create_0o666(name: str, flags: int) -> int:
            nonlocal created
            fd = os.open(name, flags | os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
            created = True
            return fd

        try:
            # The caller owns the handle (it writes, fsyncs and closes it).
            fh = open(candidate, "x", encoding="utf-8", opener=_create_0o666)  # noqa: SIM115
        except FileExistsError:
            if created:
                raise
            continue
        except BaseException:
            if created:
                with contextlib.suppress(FileNotFoundError):
                    candidate.unlink()
            raise
        return fh, candidate
    raise FileExistsError(errno.EEXIST, "no usable temporary file name found", str(target.parent))


def _preserve_target_mode(tmp_path: Path, target: Path) -> None:
    """Give *tmp_path* the permission bits *target* has now, if it exists.

    ``os.replace`` carries the TEMP file's mode onto the target, so without
    this an overwrite silently re-moded the destination: under the old
    ``NamedTemporaryFile`` temp, a committed 0644 snapshot came back 0600 after
    ``prompt-snap update`` (#189). ``Path.write_text`` truncates in place and
    keeps the inode's mode; this is the rename-based equivalent. A missing
    target is not an error: a new file keeps the umask-derived mode
    ``_open_temp`` gave it.
    """
    try:
        mode = stat.S_IMODE(os.stat(target).st_mode)
    except FileNotFoundError:
        return
    os.chmod(tmp_path, mode)


def _resolve_symlinked_target(target: Path) -> Path:
    """The file a write to *target* lands in: through a symlink (#219).

    ``os.replace`` renames onto the LINK, not the file it points at, so a
    symlinked destination used to become a regular file while the linked file
    kept its old contents -- where ``Path.write_text``, the call this helper
    replaced, writes through the link. For a snapshot directory whose YAML is
    a link into a shared location, ``prompt-snap update`` silently forked the
    snapshot. ``_preserve_target_mode`` already followed the link
    (``os.stat``), so the helper copied the linked file's mode onto a file
    that then replaced the link instead. Sibling of
    python-async-llm-pipelines#157.

    Resolving here, before ``_open_temp``, puts the temp file beside the
    RESOLVED file, so the rename stays on one filesystem when the link points
    to another one, and the NAME_MAX cap above is applied to the name actually
    being replaced. A dangling link resolves to the path it names, which the
    write then creates, as ``Path.write_text`` would. A link loop is left as
    is by ``realpath`` and raises ``OSError`` (ELOOP) from
    ``_preserve_target_mode``, again as ``Path.write_text`` does -- so the
    CLI's ``except OSError`` write seams still turn it into ``error:`` + exit
    2. A plain path is returned unchanged, so no existing caller sees a
    different path.
    """
    if not target.is_symlink():
        return target
    return Path(os.path.realpath(target))


def _refuse_unwritable_target(target: Path) -> None:
    """Raise ``PermissionError`` if *target* exists and cannot be written (#316).

    ``os.replace`` swaps the directory ENTRY, so only the directory's write
    bit is checked and the target's own is never consulted: a ``chmod 444``
    snapshot was silently rewritten by ``prompt-snap update --force``, and a
    read-only ``--out`` file by ``run`` / ``diff`` / ``validate``.
    ``Path.write_text``, the call this helper replaced, opens the file for
    writing and fails with ``EACCES``. Raising the same error here, before the
    temp file exists, keeps that contract and leaves nothing behind; the
    CLI's ``except OSError`` write seams turn it into ``error:`` + exit 2, as
    their comments already said they did for a "read-only file".

    ``os.access`` asks the kernel the same question the open would, so root
    (which ``Path.write_text`` lets through) still writes. The ``os.stat``
    first keeps a missing target -- the create case -- out of the check, and
    lets a link loop raise its own ``ELOOP`` rather than a misleading
    ``EACCES``. Like ``Path.write_text``, this is a check at open time, not a
    lock: a ``chmod`` racing the write is not covered.
    """
    try:
        os.stat(target)
    except FileNotFoundError:
        return
    if not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(target))


def _is_passthrough_target(target: Path) -> bool:
    """Whether *target* exists and is neither a regular file nor a directory (#323).

    Temp-file-plus-rename only means something for a regular file. For a
    character device it cannot work: the temp file has to be created in the
    device's directory, so ``--out /dev/null`` ended in ``error: failed to
    write /dev/null: [Errno 1] Operation not permitted:
    '/dev/.null.<random>.tmp'`` and exit 2, where ``Path.write_text`` just
    writes. For a FIFO it works and does the wrong thing: the rename replaced
    the pipe with a regular file, so the process reading the pipe received
    nothing and the name no longer led to it. The symlink fix (#219) and the
    read-only fix (#316) each restored ``Path.write_text``'s behaviour for one
    kind of existing target; this is the kind neither covered. Atomicity has
    no meaning for a device or a pipe, so nothing is lost by writing through.
    Sibling of python-async-llm-pipelines#251 and chunking-strategies-lab#332.

    Called after ``_resolve_symlinked_target``, so a link to ``/dev/null`` is
    seen as the device, and after ``_refuse_unwritable_target``, whose
    ``os.stat`` has already let every error but a missing target propagate and
    which has already refused a node without the write bit -- so a ``chmod
    444`` FIFO is refused without being opened. A missing target is the create
    case and a directory keeps its refusal: both answer ``False``.
    """
    try:
        mode = os.stat(target).st_mode
    except FileNotFoundError:
        return False
    return not stat.S_ISREG(mode) and not stat.S_ISDIR(mode)


def _write_through(target: Path, text: str) -> None:
    """Open *target* for writing and write *text*: no temp file, rename, chmod or fsync.

    The same text layer as the temp file ``_open_temp`` creates (UTF-8, default
    newline handling), so a FIFO's reader receives the bytes a regular file
    would hold. Nothing is created beside the node, so the directory around it
    does not have to be writable, and no parent ``mkdir`` runs: the node exists.

    Two kinds behave as they do for ``Path.write_text``, because the open is
    the same one. A FIFO nobody is reading blocks in the open until a reader
    arrives. A unix socket cannot be opened as a file, so the open's own
    ``OSError`` reaches the caller (the CLI write seams turn it into ``error:``
    + exit 2) and the socket node is left as it was, where the rename used to
    replace it with a regular file.
    """
    with open(target, "w", encoding="utf-8") as out:
        out.write(text)


#: The device names for the three standard descriptors.
_STANDARD_STREAM_ALIASES = {"/dev/stdin": 0, "/dev/stdout": 1, "/dev/stderr": 2}
#: ``/dev/fd/N`` (macOS, the BSDs) and ``/proc/<who>/fd/N`` (Linux, where
#: ``/dev/fd`` is a link to ``/proc/self/fd``).
_FD_ENTRY = re.compile(r"/(?:dev|proc/(?P<owner>self|[0-9]+))/fd/(?P<fd>[0-9]+)")
# A symlink chain longer than this is a loop as far as the kernel is concerned
# (Linux allows 40 hops, macOS 32), so the walk below stops there too and the
# ordinary path reports the ELOOP.
_MAX_LINK_HOPS = 40
# More significant digits than a descriptor number can have: 10**19 is already
# past a 64-bit integer. See `_descriptor_alias`.
_MAX_FD_DIGITS = 20


def _descriptor_alias(path: Path) -> int | None:
    """The open descriptor of this process that *path* names, or ``None`` (#323).

    ``--out /dev/stdout`` means "the stream this process was started with". The
    file kind of the path cannot say so, because the kernel answers a ``stat``
    of ``/dev/stdout`` with whatever descriptor 1 is. With stdout redirected to
    a regular file the target therefore looked like a regular file and took the
    temp-file-plus-rename path. Measured on macOS, where ``/dev/stdout`` is a
    link to ``fd/1``: the temp file was attempted inside ``/dev/fd`` and every
    form failed, a pipe included, with ``error: failed to write /dev/stdout:
    [Errno 2] No such file or directory: '/dev/fd/.1.<random>.tmp'`` and exit
    2. On Linux ``/dev/stdout`` is a symlink chain that ends at the redirect's
    own file, which ``_resolve_symlinked_target`` follows; that was not run on
    a Linux host before this change, and the tests cover both systems.

    So the question is asked of the NAME, one symlink hop at a time, before
    ``realpath`` can swap the alias for the file behind it. At each hop the
    directory part is resolved (so ``/dev/fd/1`` is recognised on Linux, where
    it is ``/proc/<pid>/fd/1``, and through a user's link to ``/dev``) and the
    result is compared with ``/dev/stdin|stdout|stderr``, ``/dev/fd/N``,
    ``/proc/self/fd/N`` and ``/proc/<this pid>/fd/N``. A user symlink to any of
    them is followed to it. Another process's ``/proc/<pid>/fd/N`` is not this
    process's descriptor and is left to the ordinary path.

    Only the name is examined here. Whether descriptor N is open and writable
    is ``_write_descriptor``'s question, and so is a number no descriptor can
    have (#330). The digits are cut to ``_MAX_FD_DIGITS`` significant ones
    before ``int`` sees them, because ``int`` refuses a string of more than
    4300 digits with a ``ValueError``; a number cut that way is still too large
    to be a descriptor, so ``_write_descriptor`` refuses it like any other.

    The working directory is read only to anchor a RELATIVE name (#334).
    ``os.getcwd()`` raises ``FileNotFoundError`` in a process whose working
    directory has been removed, on Linux and macOS alike, and it used to be
    called for every path: ``--out /abs/out.txt`` and ``update --snapshot
    /abs/s.yml`` failed with ``[Errno 2] No such file or directory`` and exit
    2 from such a process, although an absolute target does not depend on the
    working directory and ``Path.write_text`` writes it. When the directory
    cannot be read for a relative name, the name is not recognised as an alias
    and the ordinary write reports what is wrong with it.
    """
    current = os.fspath(path)
    if not os.path.isabs(current):
        try:
            current = os.path.join(os.getcwd(), current)
        except OSError:
            return None
    for _ in range(_MAX_LINK_HOPS):
        head, name = os.path.split(current)
        located = os.path.join(os.path.realpath(head), name)
        if located in _STANDARD_STREAM_ALIASES:
            return _STANDARD_STREAM_ALIASES[located]
        entry = _FD_ENTRY.fullmatch(located)
        if entry is not None and entry["owner"] in (None, "self", str(os.getpid())):
            return int(entry["fd"].lstrip("0")[:_MAX_FD_DIGITS] or "0")
        try:
            link = os.readlink(located)
        except OSError:
            # Not a symlink (or missing, or not readable): the chain ends here.
            return None
        current = os.path.join(os.path.dirname(located), link)
    return None


def names_stdout(path: PathArg) -> bool:
    """Whether *path* names this process's standard output (#345).

    A script that writes its artifact to ``--out PATH`` and then prints a
    status line on stdout puts both on one stream when PATH is
    ``/dev/stdout``: the line lands after the artifact, in the file or pipe
    the operator asked for the artifact alone. A caller asks this before
    printing and sends the line to stderr when it is true.

    True for every name ``_descriptor_alias`` reads as descriptor 1
    (``/dev/stdout``, ``/dev/fd/1``, ``/proc/self/fd/1``, a symlink to one of
    them). The answer comes from the name, not from what the descriptor is
    open on: in a terminal descriptors 1 and 2 are the same device, so
    comparing open files would call ``/dev/stderr`` stdout and move the status
    line onto the stream the artifact was just written to. For the same
    reason ``/dev/fd/3`` is not stdout here even under ``3>&1``.
    """
    return _descriptor_alias(Path(path)) == 1


def _write_descriptor(fd: int, path: Path, text: str) -> None:
    """Write *text* to this process's open descriptor *fd*, which *path* names.

    The write goes to a duplicate of the descriptor, not to a fresh open of the
    path, so it lands where the descriptor already is: after anything this
    process has printed, and at the end of the file for a ``>> log`` redirect,
    whose earlier lines are kept. That is what ``Path.write_text`` to
    ``/dev/stdout`` does on macOS, where opening ``/dev/fd/N`` duplicates the
    descriptor. On Linux the same open is a second, independent open of the
    file with its own offset, so duplicating is the one way to get the same
    result on both. Nothing is truncated, renamed, chmod-ed or fsync-ed, and a
    pipe or a terminal is written the same way as a file.

    ``sys.stdout`` and ``sys.stderr`` are flushed first so text already printed
    through them stays ahead of this write. A descriptor that is not open, or
    not open for writing, fails with the kernel's own ``OSError``, which the
    CLI write seams turn into ``error:`` + exit 2.

    A number too large to be a descriptor is the same error (#330). ``os.dup``
    raises ``OverflowError`` for anything past a C ``int``, which no write seam
    catches: ``--out /dev/fd/99999999999999999999`` was a traceback and exit 1.
    It is reported as ``EBADF`` naming the path, as a closed descriptor is.

    The duplicate is closed here, whatever happens (#330). ``open`` does not
    close a descriptor it was handed when the open itself fails, which it does
    for a descriptor that is a directory (``EISDIR``): the duplicate stayed
    open, one more per call for a library caller. So ``open`` is told not to
    own it (``closefd=False``) and the ``finally`` is its one owner.
    """
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            stream.flush()
    try:
        duplicate = os.dup(fd)
    except OverflowError:
        raise OSError(errno.EBADF, os.strerror(errno.EBADF), str(path)) from None
    except OSError as e:
        raise OSError(e.errno, e.strerror, str(path)) from None
    try:
        with open(duplicate, "w", encoding="utf-8", closefd=False) as out:
            out.write(text)
    finally:
        os.close(duplicate)


def atomic_write_text(path: PathArg, text: str) -> None:
    # `Path.write_text` is not atomic: SIGINT/SIGTERM/disk-full/OOM
    # between the implicit `open(..., "w")` truncate and `close()`
    # flush leaves the destination zero-length or partial. For this
    # repo the load-bearing case is `save_snapshot` — corrupting a
    # snapshot YAML breaks the round-trip-identity contract that the
    # diff layer relies on. The same harm class applies to CLI
    # `--out` artifacts and the HTML demo report.
    #
    # Pattern mirrors `llm-eval-harness/eval_harness/cli.py::_atomic_write_text`
    # (#48 there) and `llm-cost-optimizer/scripts/_io.py::atomic_write_text`
    # (#42 there) so the portfolio-wide shape is uniform.
    #
    # File mode matches `Path.write_text` (#189): a new file gets
    # `0o666 & ~umask` and an overwrite keeps the existing file's mode. See
    # `_open_temp` and `_preserve_target_mode`.
    #
    # A symlinked destination is written THROUGH, as `Path.write_text` does:
    # the link stays a link and the file it names gets the new contents (#219).
    # See `_resolve_symlinked_target`.
    #
    # A read-only existing target is refused, as `Path.write_text` refuses it,
    # instead of being renamed over (#316). See `_refuse_unwritable_target`.
    #
    # All of that is for a regular file, existing or not yet created. An
    # existing target that is a character device, a FIFO or a socket
    # (`--out /dev/null`, a named pipe) is written straight through, with no
    # temp file and no rename (#323). See `_is_passthrough_target`. A path that
    # names one of this process's open descriptors (`/dev/stdout`, `/dev/fd/3`)
    # is written to that descriptor. See `_descriptor_alias`.
    requested = Path(path)
    fd = _descriptor_alias(requested)
    if fd is not None:
        _write_descriptor(fd, requested, text)
        return
    target = _resolve_symlinked_target(requested)
    _refuse_unwritable_target(target)
    if _is_passthrough_target(target):
        _write_through(target, text)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        tmp, tmp_path = _open_temp(target)
        with tmp:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        _preserve_target_mode(tmp_path, target)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            with contextlib.suppress(FileNotFoundError):
                tmp_path.unlink()


def save_snapshot(snapshot: Snapshot, path: PathArg) -> Path:
    """Write a snapshot to ``path`` as YAML. Returns the resolved path.

    The output is deterministic (sorted keys turned off so author order
    survives, default_flow_style=False so blocks are readable in PR diffs).
    Atomic via ``atomic_write_text``.

    A path that names one of this process's open descriptors (``/dev/fd/3``,
    ``/dev/stdout``, a link to either) is refused with an ``OSError`` before
    any bytes are written (#330). A snapshot is a file that is replaced whole.
    ``atomic_write_text`` writes such a path at the descriptor's current
    offset without truncating, which is right for a report (``--out
    /dev/stdout``) and wrong here: ``prompt-snap update --snapshot /dev/fd/3
    ... 3<>k.yml`` read the file to its end, appended the new document after
    the old one, printed ``updated`` and exited 0, and ``validate`` then
    refused the file for its duplicate ``id`` key.
    """
    p = Path(path)
    # The rule `load_snapshot` states, applied here too (#165). Before any bytes
    # are written, so a refusal cannot truncate or half-overwrite a snapshot
    # that was already on disk -- and through the same helper, because the
    # comparison's `str()` leniency is the half a second copy would omit.
    _require_supported_schema_version(snapshot.schema_version, str(p))
    # The invariant `update` has refused to break since #207, held by the library
    # writer too (#276): a canonical that fails its own `structured_slots` is a
    # baseline that fails a diff against itself (cosine 1.0, verdict fail), and
    # `validate` now reports one on disk as `canonical_slots`. Refused before any
    # bytes are written, for the same reason as the version check above. Not in
    # `Snapshot.__post_init__` / `load_snapshot`: a reader that refused it would
    # leave `update` -- the remedy -- unable to open the file it has to repair.
    failing = canonical_slot_failures(
        snapshot.response_shape.structured_slots, snapshot.canonical.text
    )
    if failing:
        raise SnapshotValidationError(
            f"{p}: refusing to write a snapshot whose canonical.text fails its own "
            f"structured_slots ({describe_slot_failures(failing)}), so it would fail a "
            "diff against itself"
        )
    payload = snapshot.to_dict()
    # The write half of #278's cap, also before any bytes are written. Without
    # it a deep `prompt.extra` built in code either overflowed the stack below
    # or, under the cap's lower limit, was written as a file `load_snapshot`
    # now refuses.
    depth = _nesting_depth(payload, _value_children)
    if depth > _MAX_NESTING_DEPTH:
        raise SnapshotValidationError(f"{p}: snapshot {_nesting_problem(depth)}")
    rendered = yaml.safe_dump(
        payload,
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
    )
    # The reader must invert the writer (#199). PyYAML writes U+0085 (NEL) raw
    # inside a quoted scalar and folds it to a space on load, so a canonical text
    # containing one came back different from the text its embedding was
    # computed from. When the readable unicode rendering does not load back to
    # what the escaped rendering does, write the escaped one -- so every other
    # snapshot stays byte-identical.
    escaped = yaml.safe_dump(
        payload, sort_keys=False, default_flow_style=False, allow_unicode=False
    )
    #
    # Compared with `_same_loaded_yaml`, not `!=` (#286). `!=` walks the fully
    # expanded structure, and `safe_dump` writes a shared node once with an
    # anchor: ten levels of ten aliases each in `prompt.extra`, a 3 KB file that
    # loads, validates and diffs in 0.1 s, made this one line take minutes.
    if not _same_loaded_yaml(yaml.safe_load(rendered), yaml.safe_load(escaped)):
        rendered = escaped
    # Read back exactly as `load_snapshot` will, before any bytes are written
    # (#310). Every schema rule lives in the constructors, and the dataclasses
    # are mutable -- `update` itself sets `notes` after construction -- so a
    # field changed after `load_snapshot` to `tolerance=1.5`, a duplicate
    # category or a NaN embedding was written as a file this package then
    # refused to load, `update` included. #165, #276 and #278 each closed one
    # such field here; this closes the class.
    try:
        _snapshot_from_yaml_data(safe_load_yaml(io.StringIO(rendered)), p)
    except SnapshotValidationError as e:
        raise SnapshotValidationError(
            f"{p}: refusing to write a snapshot load_snapshot would refuse: {e}"
        ) from None
    # Last, so every refusal above keeps its own message; still before any
    # bytes are written. See the docstring.
    if _descriptor_alias(p) is not None:
        raise OSError(
            errno.EINVAL,
            "a snapshot is replaced whole and cannot be written to an open descriptor",
            str(p),
        )
    atomic_write_text(p, rendered)
    return p


def _same_loaded_yaml(a: Any, b: Any, _seen: set[tuple[int, int]] | None = None) -> bool:
    """``a == b`` for two ``yaml.safe_load`` results, comparing a shared node once (#286).

    ``==`` on a container compares every path to a shared member again, so an
    alias graph costs its *expanded* size: exponential in its depth. Remembering
    each ``(id(a), id(b))`` pair already under comparison makes it linear in the
    loaded objects. A pair is recorded before its members are compared, which is
    safe because any mismatch below returns ``False`` all the way up. Leaves keep
    ``==``'s own rule, identity first, so the answer matches ``a == b`` and every
    snapshot without aliases picks the same rendering it did before. Recursive:
    both inputs are renderings of a payload ``save_snapshot`` has already held
    to ``_MAX_NESTING_DEPTH``.
    """
    if a is b:
        return True
    if type(a) is not type(b) or type(a) not in (dict, list, tuple):
        return bool(a == b)
    seen = set() if _seen is None else _seen
    pair = (id(a), id(b))
    if pair in seen:
        return True
    if len(a) != len(b):
        return False
    seen.add(pair)
    if type(a) is dict:
        return all(k in b and _same_loaded_yaml(v, b[k], seen) for k, v in a.items())
    return all(_same_loaded_yaml(x, y, seen) for x, y in zip(a, b, strict=True))


def _require_supported_schema_version(version: Any, where: str) -> None:
    """Raise unless *version* is the schema version this package reads (#165).

    One definition, called by ``load_snapshot`` on the way in and by
    ``save_snapshot`` on the way out. Before this, only the reader had the rule:
    ``Snapshot.__post_init__`` runs ``_require_str(self.schema_version)`` and
    stops, so the field was checked for being *a string* and never for being
    *the supported version*. The canonical writer therefore emitted files its
    own loader refuses. Measured::

        schema_version='1'   (control)   round-trips identically
        schema_version='2'               written, then refused on read
        schema_version='1.5'             written, then refused on read
        schema_version='01'              written, then refused on read
        schema_version=''                already refused at construction

    ``'01'`` is the row worth naming. The comparison is on ``str(version)`` --
    deliberately, because YAML parses an unquoted ``schema_version: 1`` as the
    int ``1`` while ``save_snapshot`` writes the quoted ``'1'``, and rejecting a
    hand-authored snapshot (the D-003 workflow) with "is 1 ... supports '1'"
    reads as nonsense. ``'01'`` is a string that survives that leniency and
    still fails, and nothing on the write side ever looked at it.

    The leniency is part of the shared rule rather than a caller's business,
    because a second copy of *it* is what would drift: the comparison is the
    obvious half and the ``str()`` is the half someone re-deriving would omit.

    ``code="schema_version"`` is preserved on both paths -- ``CODES`` exists so
    "migration tooling can route on the code without parsing the prose" (#155),
    and a write-side refusal is the same classification as a read-side one.
    """
    if str(version) != SCHEMA_VERSION:
        raise SnapshotValidationError(
            f"{where}: snapshot schema_version is {version!r}, "
            f"this reader only supports {SCHEMA_VERSION!r}",
            code="schema_version",
        )


class YAMLValueError(yaml.YAMLError):
    """A YAML scalar that matched a typed pattern but could not be built (#223)."""


_MERGE_TAG = "tag:yaml.org,2002:merge"


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """``SafeLoader`` that refuses a key repeated in one mapping (#243).

    PyYAML resolves a repeated key last-wins without a word, so a snapshot
    with a second ``tolerance:`` line passed ``validate`` clean and ``run``
    diffed against whichever came last. YAML requires unique keys. A ``<<``
    merge key is skipped: overriding a merged value is legal and is not a
    repeat of an explicit key.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        if isinstance(node, yaml.MappingNode):
            seen: set = set()
            for key_node, _ in node.value:
                if key_node.tag == _MERGE_TAG:
                    continue
                key = self.construct_object(key_node, deep=True)
                try:
                    repeated = key in seen
                except TypeError:
                    continue  # unhashable: the base class reports it
                if repeated:
                    raise yaml.constructor.ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        f"found duplicate key {key!r}",
                        key_node.start_mark,
                    )
                seen.add(key)
        return super().construct_mapping(node, deep=deep)

    # The read half of #278's nesting cap. Counted while composing, so a file
    # nested far past the cap is refused at the cap rather than at whatever
    # depth the stack happens to give out (the RecursionError #232 converts).
    # Only a collection is a level: a scalar leaf is not one to
    # `_nesting_depth`, and counting it here refused a file the writer had
    # just written at exactly the cap.
    _depth = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        if not self.check_event(yaml.SequenceStartEvent, yaml.MappingStartEvent):
            return super().compose_node(parent, index)
        self._depth += 1
        try:
            if self._depth > _MAX_NESTING_DEPTH:
                raise yaml.composer.ComposerError(
                    None,
                    None,
                    f"nested deeper than {_MAX_NESTING_DEPTH} levels, "
                    "the deepest a snapshot can be written back (#278)",
                    self.peek_event().start_mark,
                )
            return super().compose_node(parent, index)
        finally:
            self._depth -= 1

    def get_single_node(self) -> Any:
        # The composed count cannot see an alias: `*a` re-uses a node already
        # built elsewhere, so an alias chain nests past the cap in a file whose
        # every literal level is under it, and `&a [*a]` is a list that contains
        # itself. The writer walks the expanded structure, so the cap is checked
        # on it too (#278).
        node = super().get_single_node()
        if node is not None:
            depth = _nesting_depth(node, _node_children)
            if depth > _MAX_NESTING_DEPTH:
                raise yaml.composer.ComposerError(
                    None, None, _nesting_problem(depth), node.start_mark
                )
        return node


#: The deepest container nesting a snapshot may have, on read and on write
#: (#278). The top-level mapping is level 1, so ``prompt.extra``'s own mapping
#: is level 3.
#:
#: Derived from the writer, which is the side that runs out first. PyYAML's
#: representer recurses ``represent_data`` -> ``represent_list`` /
#: ``represent_dict`` -> ``represent_sequence`` / ``represent_mapping`` -- three
#: frames per level -- while the composer the reader runs costs two. Measured on
#: 3.11, 3.12 and 3.14 at the default recursion limit of 1000, the writer gives
#: out at ~329 levels and the reader at ~491, and with no explicit cap the
#: reader's limit was the stack's: a snapshot 340-480 deep loaded, validated and
#: diffed, and ``update --force`` died in ``save_snapshot`` with a traceback.
#: At 100 levels the writer needs 300 frames, under a third of the default
#: limit, which leaves the rest for whatever stack the caller is already on.
#: ``tests/test_nesting_depth_parity.py`` re-measures the per-level cost and
#: pins that budget.
_MAX_NESTING_DEPTH = 100


def _node_children(node: Any) -> list[Any] | None:
    if isinstance(node, yaml.MappingNode):
        return [part for pair in node.value for part in pair]
    if isinstance(node, yaml.SequenceNode):
        return list(node.value)
    return None


def _value_children(value: Any) -> list[Any] | None:
    if isinstance(value, Mapping):
        return [*value.keys(), *value.values()]
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    return None


def _nesting_depth(root: Any, children: Callable[[Any], list[Any] | None]) -> float:
    """How many containers deep *root* nests; ``inf`` if it contains itself (#278).

    *children* returns a container's members, or ``None`` for a leaf (depth 0).
    One walker for both halves of the cap -- PyYAML nodes on read, the
    ``to_dict`` payload on write -- so the two cannot count differently.
    Iterative, because a recursive walk would fail on exactly the input it
    exists to refuse, and memoized, so an alias graph is walked once per node.
    """
    root_kids = children(root)
    if root_kids is None:
        return 0
    memo: dict[int, float] = {}
    on_path = {id(root)}
    # Each frame: the container, an iterator over its members, its deepest child.
    stack: list[tuple[Any, Iterator[Any], list[float]]] = [(root, iter(root_kids), [0])]
    while stack:
        obj, members, deepest = stack[-1]
        child = next(members, _NO_MORE)
        if child is _NO_MORE:
            stack.pop()
            on_path.discard(id(obj))
            memo[id(obj)] = deepest[0] + 1
            if stack:
                stack[-1][2][0] = max(stack[-1][2][0], deepest[0] + 1)
            continue
        if id(child) in on_path:
            return math.inf
        if id(child) in memo:
            deepest[0] = max(deepest[0], memo[id(child)])
            continue
        kids = children(child)
        if kids is not None:
            on_path.add(id(child))
            stack.append((child, iter(kids), [0]))
    return memo[id(root)]


_NO_MORE = object()


def _nesting_problem(depth: float) -> str:
    if depth == math.inf:
        return (
            "contains itself (a recursive alias), which a snapshot cannot be written back as (#278)"
        )
    return (
        f"nested {int(depth)} levels deep; the limit is {_MAX_NESTING_DEPTH}, "
        "the deepest a snapshot can be written back (#278)"
    )


def safe_load_yaml(stream: TextIO) -> Any:
    """``yaml.safe_load`` under the read seams' one parse-failure contract.

    PyYAML's constructors raise a plain ``ValueError`` -- not a ``YAMLError``
    -- for a scalar that matches a typed pattern but cannot be built: an
    impossible date in an unquoted timestamp (``created_at:
    2026-02-30T10:00:00Z``, the hand-authoring path #209 opened) or an integer
    past CPython's 4300-digit conversion limit. Every snapshot read seam
    catches ``yaml.YAMLError``, so that ``ValueError`` escaped all of them as a
    raw traceback at exit 1, and took ``validate``'s whole report down with it
    (#223). Re-raised here as a ``YAMLError`` so the existing ``parse`` routes
    handle it. ``UnicodeDecodeError`` is also a ``ValueError`` but already has
    its own route (#125), so it passes through untouched.

    ``RecursionError`` is not a ``ValueError`` either (#232). PyYAML's composer
    recurses once per nesting level, so a 2 KB file of a thousand ``[`` escaped
    the same way and took ``validate``'s report with it. It is converted too.

    A key repeated in one mapping is a ``ConstructorError`` (#243), not
    last-wins; see ``_UniqueKeySafeLoader``.
    """
    try:
        return yaml.load(stream, Loader=_UniqueKeySafeLoader)
    except UnicodeDecodeError:
        raise
    except ValueError as e:
        raise YAMLValueError(str(e)) from e
    except RecursionError as e:
        raise YAMLValueError("nested too deeply to parse") from e


def load_snapshot(path: PathArg) -> Snapshot:
    """Read a snapshot YAML file from ``path``.

    Validates schema_version against the package's current SCHEMA_VERSION;
    raises ``SnapshotValidationError`` on mismatch so callers can decide
    whether to migrate or skip.
    """
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        data: Any = safe_load_yaml(f)
    return _snapshot_from_yaml_data(data, p)


def _snapshot_from_yaml_data(data: Any, p: Path) -> Snapshot:
    """Everything `load_snapshot` does after parsing the file (#310).

    One definition: `save_snapshot` puts its rendered YAML through it before
    writing, so the writer cannot emit a file this reader refuses.
    """
    if not isinstance(data, dict):
        raise SnapshotValidationError(f"{p}: snapshot YAML must be a mapping at the top level")
    version = data.get("schema_version", SCHEMA_VERSION)
    # YAML parses an unquoted `schema_version: 1` as the int 1, not the string
    # "1". `save_snapshot` writes the quoted '1', but a hand-authored /
    # PR-reviewed snapshot (the D-003 use case) naturally omits the quotes —
    # and an int-vs-str rejection here reads as a baffling "is 1 … supports
    # '1'". Compare on the string form so `1` and `'1'` are the same version,
    # while a genuinely-different version ("2", 2, "1.5") still rejects.
    # The single source of the `schema_version` finding code (#155) and, since
    # #165, of the rule itself -- `save_snapshot` calls the same helper, so the
    # writer cannot emit a version this reader refuses.
    _require_supported_schema_version(version, str(p))
    # Normalize to the canonical string before `from_dict`, whose strict
    # `_require_str(schema_version)` would otherwise re-reject the int form.
    normalized = {**data, "schema_version": SCHEMA_VERSION}
    # The same hand-authoring gap one field over (#209): YAML reads an unquoted
    # `created_at: 2026-05-18T16:10:00Z` as a `datetime`, and `from_dict`'s
    # `_require_str` then refused the whole snapshot ("Snapshot.created_at must
    # be a string, got datetime") from `validate`, `diff` and `run` alike.
    if "created_at" in data:
        normalized["created_at"] = _created_at_text(data["created_at"])
    return Snapshot.from_dict(normalized)


def _created_at_text(value: Any) -> Any:
    """The ISO-8601 UTC string a YAML timestamp was written as (#209).

    A tz-aware datetime is converted to UTC; a naive one is UTC already (YAML
    1.1 reads a timestamp without a zone as UTC). Both render in the shape
    `save_snapshot` writes, `%Y-%m-%dT%H:%M:%SZ`, with microseconds only when
    present. A bare date stays a date (`2026-05-18`). Anything else is passed
    through for `from_dict` to judge, so a non-string still fails loudly there.

    A tz-aware value at either end of the year range has no UTC form (#291):
    `9999-12-31T23:00:00-05:00` is in year 10000 once converted, and
    `0001-01-01T00:30:00+01:00` in year 0. `astimezone` raises `OverflowError`
    for both, which no read seam catches, so `validate`, `stats`, `diff` and
    `run` all died with a traceback at exit 1. It is refused as the
    `SnapshotValidationError` the field's other refusals raise, which every read
    seam already routes to a per-file finding / exit 2.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            utc = value.replace(tzinfo=UTC)
        else:
            try:
                utc = value.astimezone(UTC)
            except (OverflowError, ValueError) as e:
                raise SnapshotValidationError(
                    f"Snapshot.created_at {value.isoformat()} has no UTC form "
                    f"in the representable year range (#291): {e}"
                ) from e
        # `isoformat`, not `strftime`: glibc's `%Y` does not zero-pad a year
        # below 1000, so Linux wrote `1-01-01T01:30:00Z` where macOS wrote
        # `0001-...` (#291's CI). `isoformat` always gives four digits.
        timespec = "microseconds" if utc.microsecond else "seconds"
        return utc.replace(tzinfo=None).isoformat(timespec=timespec) + "Z"
    if isinstance(value, date):
        return value.isoformat()
    return value


class _DiscardingStream(io.TextIOBase):
    """A text stream that accepts every write and keeps none of it."""

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        return len(s)


_STDERR_FD = 2


@contextlib.contextmanager
def standing_in_for_a_missing_stderr() -> Iterator[None]:
    """Give a command a stderr to write to when the process has none (#351).

    Python sets `sys.stderr` to `None` when descriptor 2 is closed at startup
    (`2>&-`, as some cron wrappers and daemons do), and `print(..., file=None)`
    writes to stdout. Every line meant for stderr was written to stdout
    instead: `render_regression_demo.py --out-html /dev/stdout 2>&- > r.html`
    left the status line after `</html>`, `validate` put its per-file findings
    ahead of the totals row, and an `error:` line at exit 2 landed where
    `--format json` output was expected.

    Every entry point (`cli.main` and each `main` under `scripts/`) runs its
    whole body inside this, argument parsing included. Making `_eprint`
    tolerate `None` would not have been enough: `argparse` writes its usage
    text itself, and with no `sys.stderr` it chooses stdout too (measured:
    `prompt-snap bogus 2>&-` put 61 bytes of usage on stdout).

    Two things are put in place for as long as the command runs, and both are
    undone when it returns, so a program that calls `main([...])` in process
    finds `sys.stderr` and descriptor 2 as it left them:

    - `sys.stderr`, when it is `None`, is a stream that discards what it is
      given. With no stderr there is nowhere to deliver a diagnostic, and the
      exit code still says what happened.
    - Descriptor 2, when it is closed, is opened on the null device. The
      operating system hands out the lowest free number, so the next file the
      command opened was given descriptor 2: measured for the temp file
      behind `validate --out` and `run --format html --out`. Anything that
      writes to descriptor 2 by number (C code, a child process that inherits
      it) would then have written into that report. If the null device cannot
      be opened the command runs as before.

    A consequence of the second: `--out /dev/stderr` under `2>&-` used to fail
    with `EBADF` at exit 2, and now writes to the null device and exits as
    the same command does under `2>/dev/null`.

    A stderr that exists is left alone, whatever it is. So is a descriptor 2
    that is open, even when `sys.stderr` is `None`. A second use inside the
    first (`capture_demo` calls the render script's `main`) finds both in
    place and changes nothing.
    """
    occupied = _occupy_closed_descriptor_2()
    replaced = sys.stderr is None
    if replaced:
        sys.stderr = _DiscardingStream()
    try:
        yield
    finally:
        if replaced:
            sys.stderr = None
        if occupied is not None:
            _release_descriptor_2(occupied)


def _occupy_closed_descriptor_2() -> tuple[int, int] | None:
    """Open the null device on descriptor 2 if it is closed.

    Returns the ``(st_dev, st_ino)`` of what was opened, or ``None`` if
    descriptor 2 was already open or the null device could not be put there.
    """
    try:
        os.fstat(_STDERR_FD)
    except OSError as e:
        if e.errno != errno.EBADF:
            return None
    else:
        return None
    try:
        fd = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return None
    try:
        if fd != _STDERR_FD:
            # Descriptor 0 or 1 was closed as well and `os.open` returned that
            # one. `dup2` clears close-on-exec on the copy by default.
            try:
                os.dup2(fd, _STDERR_FD)
            finally:
                os.close(fd)
        else:
            # `os.open` sets close-on-exec; a standard descriptor is inherited.
            os.set_inheritable(_STDERR_FD, True)
        st = os.fstat(_STDERR_FD)
    except OSError:
        return None
    return (st.st_dev, st.st_ino)


def _release_descriptor_2(occupied: tuple[int, int]) -> None:
    """Close descriptor 2 again if it is still what `_occupy_closed_descriptor_2` opened.

    The command may have pointed descriptor 2 somewhere else in the meantime;
    that descriptor is not this function's to close.
    """
    try:
        st = os.fstat(_STDERR_FD)
    except OSError:
        return
    if (st.st_dev, st.st_ino) == occupied:
        with contextlib.suppress(OSError):
            os.close(_STDERR_FD)


def _eprint(message: str) -> None:
    r"""Write *message* to `sys.stderr`, and never raise doing it (#160).

    Every diagnostic in this CLI interpolates operator input -- a `--out`
    destination, a snapshots directory, a snapshot path. `sys.argv` decodes
    with `surrogateescape`, so any of those can hold a lone surrogate in
    `U+DC80..U+DCFF`, which has no UTF-8 encoding. Writing the message is then
    a candidate for the very `UnicodeEncodeError` the message is reporting, and
    the guard dies inside its own `print` instead of returning 2.

    It does not fire on a real process: CPython gives `sys.stderr`
    `errors="backslashreplace"`, so the message renders as `report\udcff.json`
    and the exit code is 2 as documented. It fires the moment `sys.stderr` is a
    stream with a strict handler -- which `pytest`'s `capsys` is, and which is
    how this was found while writing the tests for #159.

    **The helper, rather than `ascii()` at each interpolation site.** #160 was
    filed against "all three write-seam guards"; re-measuring found five sites
    across four subcommands, and the two the count missed were *read* seams
    (`validate <bad dir>`, `diff --snapshot <bad>`). Hand-listing the sites is
    what produced that miscount, and a sixth message added later would rejoin
    the gap silently. Every write to `sys.stderr` is a population a lock can
    check mechanically; "every message that happens to interpolate a path" is
    not. `tests/test_stderr_totality.py` holds both halves.

    The retry escapes through stderr's *own* encoding rather than through
    `ascii()`, so an ordinary non-ASCII diagnostic -- a snapshot id with an
    accent, a CJK path -- is still printed as itself, and only the run that
    genuinely cannot be encoded degrades. `ascii()` on every message would make
    the error path total and every non-ASCII message unreadable, which is the
    plausible over-broad fix rather than this one.

    **Not claimed:** that the CLI is total. `argparse` interpolates the same
    operator path into its own `error: unrecognized arguments: ...` and writes
    it to `sys.stderr` before any code here runs. That is stdlib and out of
    reach of a message-level fix; the scope here is every message this package
    writes.
    """
    _write(message, sys.stderr)


def _print(message: str, *, end: str = "\n") -> None:
    r"""Write *message* to `sys.stdout`, and never raise doing it (#163).

    The stdout half of :func:`_eprint`, and the half that matters more on a
    real process. #160 built the stderr funnel and stated the reason the bug
    was hard to see: CPython gives `sys.stderr` ``errors="backslashreplace"``,
    so it only fires under a strict-handler stream like `pytest`'s `capsys`.
    That is true, and it is exactly the property `sys.stdout` does **not**
    have -- stdout is ``strict`` in an ordinary environment:

        stdout=strict  stderr=backslashreplace

    So the fix hardened the stream the interpreter had already made lenient
    and left the strict one bare. Two lines apart in ``cli.update``, the
    failure path went through ``_eprint`` and the success path through a bare
    ``print`` of the same ``snapshot_path`` -- meaning a successful update on
    an unencodable path wrote the file and *then* died announcing success.

    ``end`` passes through because two callers are relays
    (``capture_demo`` echoing a child's stdout, ``cli`` writing a
    pre-terminated rendered report) and a relay must not gain a newline.

    **Not claimed:** that the escape is invisible to a machine consumer.
    ``--format json`` emits a `str` this package built with `json.dumps`, so a
    snapshot id that cannot be encoded is written escaped -- valid JSON, and
    not byte-identical to the id on disk. `test_json_format_escape_is_stated`
    pins that rather than leaving it inferable; refusing such an id at load
    would be a snapshot-format policy, not a write-seam fix.
    """
    _write(message, sys.stdout, end=end)


def _write(message: str, stream: TextIO, *, end: str = "\n") -> None:
    """The retry both funnels share, so they cannot answer differently.

    Escaping through the stream's *own* encoding rather than `ascii()`: routing
    every message through `ascii()` makes the write total and every non-ASCII
    diagnostic unreadable, which is the plausible over-broad fix #160 measured
    and rejected. A `café` message with CJK in it is the row that separates the
    two, and it is asserted against both funnels.
    """
    try:
        print(message, file=stream, end=end)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "utf-8"
        print(
            message.encode(encoding, "backslashreplace").decode(encoding, "replace"),
            file=stream,
            end=end,
        )
