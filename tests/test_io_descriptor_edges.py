"""Three edges of the open-descriptor write path that #327 added (#330).

Measured on `main` e158add (macOS, non-root, Python 3.12):

- A. ``prompt-snap update --snapshot /dev/fd/3 --canonical ... --force
  3<>k.yml`` printed ``updated /dev/fd/3`` and exited 0. The 2520-byte snapshot
  was 4459 bytes afterwards: the old document followed by the new one, two
  ``id:`` keys, and ``validate`` refused it with ``found duplicate key 'id'``.
- B. ``atomic_write_text('/dev/fd/99999999999999999999', 'x')`` raised
  ``OverflowError: Python int too large to convert to C int``; a 5000-digit
  number raised ``ValueError`` from ``int`` itself. Through ``--out`` either one
  is a traceback and exit 1.
- C. Five ``atomic_write_text('/dev/fd/N', 'x')`` calls with N an open
  directory each raised ``[Errno 21] Is a directory`` and left five more
  descriptors open.

The `update` arm holds on Linux as well as macOS. There ``/dev/fd`` is a link to
``/proc/self/fd`` and `update` resolves its path first, so the command may reach
the snapshot's real path and replace the file by rename, which is a correct
outcome too. The arm therefore asserts what must be true on both: the file is
never two documents, and the exit code says which of the two outcomes happened.
"""

from __future__ import annotations

import errno
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from prompt_regression.io import (
    _descriptor_alias,
    atomic_write_text,
    load_snapshot,
    save_snapshot,
)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX descriptor names")

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "examples" / "snapshots"
EXAMPLE = SNAPSHOTS / "creative_kite_v1.yml"
NEW_CANONICAL = "A new baseline sentence that was not in the file before."
SUBPROCESS_TIMEOUT_S = 60
_CLI = [sys.executable, "-m", "prompt_regression.cli"]

#: Numbers no descriptor can have. The first is the one in the issue; the last
#: is past what `int` will parse at all (4300 digits by default).
TOO_LARGE = {
    "2**31": str(2**31),
    "twenty-nines": "9" * 20,
    "2**64": str(2**64),
    "5000-digits": "9" * 5000,
    "5000-digits-zero-padded": "0" * 10 + "9" * 5000,
}


def _open_descriptors() -> int:
    """How many descriptors this process has open, counted the same way each time."""
    return len(os.listdir("/dev/fd"))


@pytest.fixture
def snapshot_file(tmp_path: Path) -> Path:
    target = tmp_path / "k.yml"
    target.write_bytes(EXAMPLE.read_bytes())
    return target


# --- A: a snapshot is not written to an open descriptor ----------------------


def test_save_snapshot_refuses_dev_fd_and_leaves_the_file_alone(snapshot_file: Path) -> None:
    before = snapshot_file.read_bytes()
    snap = load_snapshot(snapshot_file)
    fd = os.open(snapshot_file, os.O_RDWR)
    try:
        os.lseek(fd, 0, os.SEEK_END)  # where a load through the descriptor leaves it
        path = f"/dev/fd/{fd}"
        with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
            save_snapshot(snap, path)
    finally:
        os.close(fd)
    assert raised.value.errno == errno.EINVAL
    assert raised.value.filename == path
    assert "open descriptor" in str(raised.value)
    assert snapshot_file.read_bytes() == before


def test_save_snapshot_refuses_a_link_to_a_descriptor(snapshot_file: Path, tmp_path: Path) -> None:
    before = snapshot_file.read_bytes()
    snap = load_snapshot(snapshot_file)
    fd = os.open(snapshot_file, os.O_RDWR | os.O_APPEND)
    link = tmp_path / "link.yml"
    link.symlink_to(f"/dev/fd/{fd}")
    try:
        with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
            save_snapshot(snap, link)
    finally:
        os.close(fd)
    assert raised.value.errno == errno.EINVAL
    assert snapshot_file.read_bytes() == before
    assert link.is_symlink()


@pytest.mark.parametrize("name", ["/dev/stdout", "/dev/stderr"])
def test_save_snapshot_refuses_a_standard_stream_and_prints_nothing(
    name: str, snapshot_file: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    snap = load_snapshot(snapshot_file)
    with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
        save_snapshot(snap, name)
    assert raised.value.errno == errno.EINVAL
    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_update_through_a_read_write_descriptor_never_appends(snapshot_file: Path) -> None:
    before = snapshot_file.read_bytes()
    fd = os.open(snapshot_file, os.O_RDWR)
    try:
        proc = subprocess.run(
            [*_CLI, "update", "--snapshot", f"/dev/fd/{fd}"]
            + ["--canonical", NEW_CANONICAL, "--force"],
            cwd=ROOT,
            pass_fds=(fd,),
            capture_output=True,
            timeout=SUBPROCESS_TIMEOUT_S,
            check=False,
        )
    finally:
        os.close(fd)
    stderr = proc.stderr.decode()
    after = snapshot_file.read_bytes()
    assert "Traceback" not in stderr
    assert proc.returncode in (0, 2), stderr
    if proc.returncode == 2:
        # Refused: nothing was written, and the operator is told why.
        assert stderr.startswith("error: failed to write "), stderr
        assert "open descriptor" in stderr
        assert b"updated" not in proc.stdout
        assert after == before
    else:
        # Only where the resolved path is the snapshot's real path (Linux): the
        # file was replaced whole, and is one document holding the new text.
        assert sys.platform != "darwin", "macOS has no real path behind /dev/fd/N"
        assert load_snapshot(snapshot_file).canonical.text == NEW_CANONICAL
    assert len(list(yaml.safe_load_all(after))) == 1
    assert after.count(b"\nid:") + after.startswith(b"id:") == 1


def test_control_update_of_an_ordinary_path_still_rebaselines(snapshot_file: Path) -> None:
    proc = subprocess.run(
        [*_CLI, "update", "--snapshot", str(snapshot_file)]
        + ["--canonical", NEW_CANONICAL, "--force"],
        cwd=ROOT,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT_S,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    assert load_snapshot(snapshot_file).canonical.text == NEW_CANONICAL


def test_control_a_report_is_still_written_to_the_descriptor(tmp_path: Path) -> None:
    target = tmp_path / "report.txt"
    target.write_text("earlier\n")
    fd = os.open(target, os.O_RDWR)
    try:
        os.lseek(fd, 0, os.SEEK_END)
        atomic_write_text(f"/dev/fd/{fd}", "report\n")
        os.write(fd, b"after\n")  # the caller's descriptor is still open
    finally:
        os.close(fd)
    assert target.read_bytes() == b"earlier\nreport\nafter\n"


# --- B: a number too large to be a descriptor --------------------------------


@pytest.mark.parametrize("digits", list(TOO_LARGE.values()), ids=list(TOO_LARGE))
def test_oversized_descriptor_number_is_ebadf_naming_the_path(digits: str) -> None:
    path = f"/dev/fd/{digits}"
    with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
        atomic_write_text(path, "x")
    assert raised.value.errno == errno.EBADF
    assert raised.value.filename == path


@pytest.mark.parametrize("digits", list(TOO_LARGE.values()), ids=list(TOO_LARGE))
def test_descriptor_alias_reads_an_oversized_number_as_one_no_descriptor_has(digits: str) -> None:
    alias = _descriptor_alias(Path(f"/dev/fd/{digits}"))
    assert alias is not None
    assert alias >= 2**31


@pytest.mark.parametrize(
    ("name", "expected"),
    [("/dev/fd/7", 7), ("/dev/fd/007", 7), ("/dev/fd/0", 0), ("/dev/fd/000", 0)],
)
def test_control_descriptor_alias_reads_small_numbers_as_before(name: str, expected: int) -> None:
    assert _descriptor_alias(Path(name)) == expected


def test_control_largest_c_int_was_already_ebadf() -> None:
    path = f"/dev/fd/{2**31 - 1}"
    with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
        atomic_write_text(path, "x")
    assert raised.value.errno == errno.EBADF
    assert raised.value.filename == path


@pytest.mark.parametrize("key", ["twenty-nines", "5000-digits"])
def test_cli_out_oversized_descriptor_is_error_and_exit_2(key: str) -> None:
    path = f"/dev/fd/{TOO_LARGE[key]}"
    proc = subprocess.run(
        [*_CLI, "validate", str(SNAPSHOTS), "--json", "--out", path],
        cwd=ROOT,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT_S,
        check=False,
    )
    stderr = proc.stderr.decode()
    assert proc.returncode == 2, stderr[:400]
    assert stderr.startswith("error: failed to write /dev/fd/9"), stderr[:400]
    assert "Bad file descriptor" in stderr
    assert "Traceback" not in stderr
    assert proc.stdout == b""


# --- C: the duplicate is closed when the open over it fails ------------------


def test_directory_descriptor_does_not_leak_the_duplicate(tmp_path: Path) -> None:
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        before = _open_descriptors()
        for _ in range(5):
            with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
                atomic_write_text(f"/dev/fd/{fd}", "x")
            assert raised.value.errno in (errno.EISDIR, errno.EBADF)
        assert _open_descriptors() == before
        os.fstat(fd)  # the caller's own descriptor is still open
    finally:
        os.close(fd)


def test_control_read_only_descriptor_does_not_leak(tmp_path: Path) -> None:
    target = tmp_path / "in.txt"
    target.write_text("old\n")
    fd = os.open(target, os.O_RDONLY)
    try:
        before = _open_descriptors()
        for _ in range(5):
            with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
                atomic_write_text(f"/dev/fd/{fd}", "x")
            assert raised.value.errno == errno.EBADF
        assert _open_descriptors() == before
        os.fstat(fd)
    finally:
        os.close(fd)
    assert target.read_text() == "old\n"


def test_control_successful_write_does_not_leak_or_close_the_callers_descriptor(
    tmp_path: Path,
) -> None:
    target = tmp_path / "out.txt"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT, 0o644)
    try:
        before = _open_descriptors()
        for _ in range(5):
            atomic_write_text(f"/dev/fd/{fd}", "x")
        assert _open_descriptors() == before
        os.write(fd, b"!")
    finally:
        os.close(fd)
    assert target.read_bytes() == b"xxxxx!"
