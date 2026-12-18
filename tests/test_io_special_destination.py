"""`atomic_write_text` writes straight through a device, FIFO or open descriptor (#323).

Temp-file-plus-rename only makes sense for a regular file. Measured on `main`
8aba0ff (macOS, non-root, Python 3.12) with the committed examples:

- ``run ... --out /dev/null`` exited 2 with ``error: failed to write /dev/null:
  [Errno 1] Operation not permitted: '/dev/.null.<hex>.tmp'``; the run's own
  exit code on those examples is 1.
- ``run ... --out pipe`` (a FIFO with a reader) exited 1, left ``pipe`` a
  1235-byte regular file, and the reader received 0 bytes.
- ``run ... --out /dev/stdout`` exited 2 with ``No such file or directory:
  '/dev/fd/.1.<hex>.tmp'`` whether stdout was a file, an appended file or a
  pipe, and so did ``--out /dev/stderr`` and ``--out /dev/fd/3``.

`Path.write_text`, the call the helper replaced, writes all of these.

No test here can hang the suite. A FIFO's read end is opened non-blocking in
the test's own thread before anything writes, so the writer's open cannot wait
for a reader; the reader thread polls against a deadline and is joined with a
timeout; every subprocess has a timeout; and the one call whose regression
would be a blocking open runs in a thread with a join timeout.

The expected bytes of every CLI arm come from the same command writing a
regular file, not from a constant, and no arm is skipped on Linux.
"""

from __future__ import annotations

import errno
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from prompt_regression.io import _descriptor_alias, atomic_write_text

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX device and FIFO nodes")

needs_fifo = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="os.mkfifo is not available")
not_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root bypasses permission bits",
)

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "examples" / "snapshots"
CANDIDATES = ROOT / "examples" / "candidates.jsonl"
DEMO_PY = ROOT / "scripts" / "render_regression_demo.py"

DEADLINE_S = 10.0
SUBPROCESS_TIMEOUT_S = 60
TEXT = "héllo\nsecond line\n"
TEXT_BYTES = TEXT.encode("utf-8")

_CLI = [sys.executable, "-m", "prompt_regression.cli"]
#: Every command that writes through the helper, as (argv without the
#: destination, the flag that takes the destination).
COMMANDS: dict[str, tuple[list[str], str]] = {
    "run": (
        [*_CLI, "run", "--snapshots", str(SNAPSHOTS), "--candidates", str(CANDIDATES)]
        + ["--format", "json"],
        "--out",
    ),
    "diff": (
        [*_CLI, "diff", "--snapshot", str(SNAPSHOTS / "creative_kite_v1.yml")]
        + ["--candidate", "A kite drifts above an empty beach.", "--format", "json"],
        "--out",
    ),
    "validate": ([*_CLI, "validate", str(SNAPSHOTS), "--json"], "--out"),
    "demo-script": ([sys.executable, str(DEMO_PY), "--no-screenshot"], "--out-html"),
}


class FifoReader:
    """Drains a FIFO in a thread, with a deadline; never blocks the caller."""

    def __init__(self, path: Path) -> None:
        # Non-blocking, so this open returns at once and every later
        # open-for-write of the FIFO finds a reader and returns at once too.
        self._fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self._written = threading.Event()
        self._chunks: list[bytes] = []
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self) -> None:
        deadline = time.monotonic() + SUBPROCESS_TIMEOUT_S + DEADLINE_S
        while time.monotonic() < deadline:
            try:
                chunk = os.read(self._fd, 65536)
            except BlockingIOError:
                chunk = None  # a writer is connected and has sent nothing yet
            if chunk:
                self._chunks.append(chunk)
                continue
            # End of file only counts once the writer has returned: before any
            # writer connects, a non-blocking read reports end of file as well.
            if chunk == b"" and self._written.is_set():
                return
            time.sleep(0.005)

    def finish(self) -> bytes:
        """Call after the write returned; the bytes the reader received."""
        self._written.set()
        self._thread.join(DEADLINE_S)
        alive = self._thread.is_alive()
        os.close(self._fd)
        assert not alive, "the FIFO reader thread did not finish"
        return b"".join(self._chunks)


@pytest.fixture
def fifo(tmp_path: Path) -> Path:
    path = tmp_path / "pipe"
    os.mkfifo(path)
    return path


def _is_fifo(path: Path) -> bool:
    return stat.S_ISFIFO(os.lstat(path).st_mode)


def _is_chr(path: str) -> bool:
    return stat.S_ISCHR(os.stat(path).st_mode)


def _names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir())


def _call_with_timeout(fn: Callable[..., object], *args: object) -> BaseException | None:
    """Run ``fn(*args)`` in a thread; fail instead of hanging if it blocks."""
    raised: list[BaseException] = []

    def run() -> None:
        try:
            fn(*args)
        except BaseException as e:  # noqa: BLE001 - handed back to the test
            raised.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(DEADLINE_S)
    assert not thread.is_alive(), f"{getattr(fn, '__name__', fn)} blocked for {DEADLINE_S}s"
    return raised[0] if raised else None


def _run(command: str, destination: str, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
    argv, flag = COMMANDS[command]
    kwargs.setdefault("stderr", subprocess.PIPE)
    return subprocess.run(  # type: ignore[call-overload,no-any-return]
        [*argv, flag, destination],
        cwd=ROOT,
        timeout=SUBPROCESS_TIMEOUT_S,
        check=False,
        **kwargs,
    )


class Reference:
    """What one command does when its destination is an ordinary new file."""

    def __init__(self, command: str, directory: Path) -> None:
        out = directory / "reference.out"
        proc = _run(command, str(out), stdout=subprocess.PIPE)
        assert proc.returncode in (0, 1), proc.stderr.decode()
        self.returncode = proc.returncode
        self.artifact = out.read_bytes()
        #: What the command prints besides the artifact, with the
        #: destination's own name taken out so two runs can be compared.
        self.stdout = proc.stdout.replace(str(out).encode(), b"<out>")
        assert self.artifact, "the reference run wrote an empty artifact"

    def stdout_for(self, destination: str, proc_stdout: bytes) -> bytes:
        return proc_stdout.replace(destination.encode(), b"<out>")

    def assert_stdout_is_the_artifact_alone(
        self, destination: str, stream: bytes, stderr: bytes
    ) -> None:
        """*stream* is the artifact and nothing else; the prints are on *stderr* (#345).

        This used to allow the artifact "plus what the command prints anyway",
        which is how the demo script's `html wrote ...` line after `</html>`
        stayed green here. What a command prints besides its artifact moves
        to stderr when the artifact itself is on stdout.
        """
        assert stream == self.artifact
        for line in self.stdout.splitlines():
            assert line in self.stdout_for(destination, stderr)


@pytest.fixture(params=list(COMMANDS))
def command(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def reference(command: str, tmp_path: Path) -> Reference:
    directory = tmp_path / "reference"
    directory.mkdir()
    return Reference(command, directory)


# --- /dev/null ---------------------------------------------------------------


def test_dev_null_is_written_and_stays_a_device() -> None:
    assert _is_chr("/dev/null")
    atomic_write_text("/dev/null", TEXT)
    assert _is_chr("/dev/null")
    assert Path("/dev/null").read_bytes() == b""


def test_symlink_to_dev_null_is_written_and_stays_a_link(tmp_path: Path) -> None:
    link = tmp_path / "discard.md"
    link.symlink_to("/dev/null")
    atomic_write_text(link, TEXT)
    assert link.is_symlink()
    assert os.readlink(link) == "/dev/null"
    assert _names(tmp_path) == ["discard.md"]


def test_every_command_writes_dev_null_and_keeps_its_own_exit_code(
    command: str, reference: Reference
) -> None:
    proc = _run(command, "/dev/null", stdout=subprocess.PIPE)
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    assert b"failed to write" not in proc.stderr
    assert reference.stdout_for("/dev/null", proc.stdout) == reference.stdout
    assert _is_chr("/dev/null")


# --- FIFO --------------------------------------------------------------------


@needs_fifo
def test_fifo_reader_receives_the_text_and_the_path_stays_a_fifo(fifo: Path) -> None:
    reader = FifoReader(fifo)
    try:
        atomic_write_text(fifo, TEXT)
    finally:
        received = reader.finish()
    assert received == TEXT_BYTES
    assert _is_fifo(fifo)
    assert _names(fifo.parent) == ["pipe"]


@needs_fifo
def test_fifo_behind_a_symlink_is_written_through(fifo: Path) -> None:
    link = fifo.parent / "out.md"
    link.symlink_to(fifo)
    reader = FifoReader(fifo)
    try:
        atomic_write_text(link, TEXT)
    finally:
        received = reader.finish()
    assert received == TEXT_BYTES
    assert link.is_symlink()
    assert _is_fifo(fifo)
    assert _names(fifo.parent) == ["out.md", "pipe"]


@needs_fifo
@not_root
def test_fifo_in_a_read_only_directory_is_written(tmp_path: Path) -> None:
    # Nothing is created beside the node, so the directory's write bit is not
    # needed: the same reason `/dev/null` works for a non-root user.
    locked = tmp_path / "locked"
    locked.mkdir()
    pipe = locked / "pipe"
    os.mkfifo(pipe)
    locked.chmod(0o555)
    try:
        reader = FifoReader(pipe)
        try:
            atomic_write_text(pipe, TEXT)
        finally:
            received = reader.finish()
        assert received == TEXT_BYTES
        assert _is_fifo(pipe)
        assert _names(locked) == ["pipe"]
    finally:
        locked.chmod(0o755)


@needs_fifo
@not_root
def test_read_only_fifo_is_refused_without_being_opened(fifo: Path) -> None:
    # No reader is attached, so an open for writing would block: the refusal
    # has to come from the permission bits, before any open. Green against the
    # unfixed helper too (#316 already refused it); it pins that the new
    # write-through branch sits after that check.
    fifo.chmod(0o444)
    raised = _call_with_timeout(atomic_write_text, fifo, TEXT)
    assert isinstance(raised, PermissionError)
    assert raised.errno == errno.EACCES
    assert raised.filename == str(fifo)
    assert _is_fifo(fifo)
    assert _names(fifo.parent) == ["pipe"]


@needs_fifo
def test_every_command_delivers_its_artifact_to_a_fifo_reader(
    command: str, reference: Reference, fifo: Path
) -> None:
    # Also the check that no command reads its destination before writing it:
    # a read of the FIFO would block, and the subprocess timeout would fire.
    reader = FifoReader(fifo)
    try:
        proc = _run(command, str(fifo), stdout=subprocess.PIPE)
    finally:
        received = reader.finish()
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    assert received == reference.artifact
    assert reference.stdout_for(str(fifo), proc.stdout) == reference.stdout
    assert _is_fifo(fifo)
    assert _names(fifo.parent) == ["pipe", "reference"]


# --- socket ------------------------------------------------------------------


@pytest.fixture
def unix_socket() -> Iterator[Path]:
    # A short directory of its own: a socket path is limited to about 100
    # bytes, which pytest's tmp_path can exceed on macOS.
    with tempfile.TemporaryDirectory(prefix="aw323-", dir="/tmp") as d:
        path = Path(d) / "s"
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            server.bind(str(path))
            yield path
        finally:
            server.close()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no UNIX sockets")
def test_socket_open_error_propagates_and_the_socket_is_left_alone(unix_socket: Path) -> None:
    # A socket cannot be opened as a file. The kernel's own error reaches the
    # caller (the number differs by platform), and the node is not replaced by
    # a regular file, which is what the rename did.
    with pytest.raises(OSError) as plain:  # noqa: PT011 - the errno is compared below
        unix_socket.write_text(TEXT)
    with pytest.raises(OSError) as ours:  # noqa: PT011 - the errno is compared below
        atomic_write_text(unix_socket, TEXT)
    assert ours.value.errno == plain.value.errno
    assert stat.S_ISSOCK(os.lstat(unix_socket).st_mode)
    assert _names(unix_socket.parent) == ["s"]


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="no UNIX sockets")
def test_cli_out_socket_is_exit_2_and_the_socket_is_left_alone(unix_socket: Path) -> None:
    proc = _run("validate", str(unix_socket), stdout=subprocess.PIPE)
    assert proc.returncode == 2, proc.stderr.decode()
    assert f"error: failed to write {unix_socket}".encode() in proc.stderr
    assert b"Traceback" not in proc.stderr
    assert stat.S_ISSOCK(os.lstat(unix_socket).st_mode)
    assert _names(unix_socket.parent) == ["s"]


# --- a path that names an open descriptor: the predicate ---------------------


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/dev/stdin", 0),
        ("/dev/stdout", 1),
        ("/dev/stderr", 2),
        ("/dev/fd/7", 7),
        ("/proc/self/fd/4", 4),
        ("/dev/null", None),
        ("/dev/stdout.json", None),
        ("/dev/fd", None),
        ("/dev/fd/x", None),
        ("/proc/self/fd/4/x", None),
    ],
)
def test_descriptor_alias_by_name(path: str, expected: int | None) -> None:
    assert _descriptor_alias(Path(path)) == expected


def test_descriptor_alias_is_this_process_only() -> None:
    mine, other = os.getpid(), os.getpid() + 1
    assert _descriptor_alias(Path(f"/proc/{mine}/fd/5")) == 5
    assert _descriptor_alias(Path(f"/proc/{other}/fd/5")) is None


def test_descriptor_alias_follows_user_symlinks_one_hop_at_a_time(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.symlink_to("/dev/stdout")
    second = tmp_path / "second"
    second.symlink_to("first")  # relative, to a link, to the alias
    through_dir = tmp_path / "devdir"
    through_dir.symlink_to("/dev")
    assert _descriptor_alias(first) == 1
    assert _descriptor_alias(second) == 1
    assert _descriptor_alias(through_dir / "stderr") == 2
    assert _descriptor_alias(through_dir / "fd" / "9") == 9


def test_descriptor_alias_ignores_ordinary_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lookalike = tmp_path / "dev" / "fd"
    lookalike.mkdir(parents=True)
    (lookalike / "3").write_text("a file that only looks like one\n")
    regular = tmp_path / "report.json"
    regular.write_text("{}\n")
    link = tmp_path / "link.json"
    link.symlink_to(regular)
    loop = tmp_path / "loop"
    loop.symlink_to("loop")
    for path in (lookalike / "3", regular, link, tmp_path / "missing" / "new.json", loop):
        assert _descriptor_alias(path) is None, path
    monkeypatch.chdir(tmp_path)
    assert _descriptor_alias(Path("dev/fd/3")) is None


# --- a path that names an open descriptor: the write, in this process --------


def test_dev_fd_write_lands_at_the_descriptors_position(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT, 0o644)
    try:
        os.write(fd, b"printed first\n")
        inode = os.fstat(fd).st_ino
        atomic_write_text(f"/dev/fd/{fd}", TEXT)
        os.write(fd, b"printed after\n")  # the descriptor is still open and has moved on
    finally:
        os.close(fd)
    assert target.read_bytes() == b"printed first\n" + TEXT_BYTES + b"printed after\n"
    assert os.stat(target).st_ino == inode, "the file behind the descriptor was replaced"
    assert _names(tmp_path) == ["out.txt"]


def test_dev_fd_write_to_an_append_descriptor_keeps_earlier_lines(tmp_path: Path) -> None:
    target = tmp_path / "log.txt"
    target.write_text("earlier\n")
    fd = os.open(target, os.O_WRONLY | os.O_APPEND)
    try:
        atomic_write_text(f"/dev/fd/{fd}", TEXT)
    finally:
        os.close(fd)
    assert target.read_bytes() == b"earlier\n" + TEXT_BYTES


def test_dev_fd_write_to_a_pipe_reaches_its_reader() -> None:
    read_end, write_end = os.pipe()
    try:
        atomic_write_text(f"/dev/fd/{write_end}", TEXT)
        os.close(write_end)
        write_end = -1
        assert os.read(read_end, 65536) == TEXT_BYTES
        assert os.read(read_end, 65536) == b""
    finally:
        os.close(read_end)
        if write_end != -1:
            os.close(write_end)


def test_symlink_to_dev_fd_is_written_through_and_stays_a_link(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    link = tmp_path / "report.json"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT, 0o644)
    try:
        link.symlink_to(f"/dev/fd/{fd}")
        atomic_write_text(link, TEXT)
    finally:
        os.close(fd)
    assert target.read_bytes() == TEXT_BYTES
    assert link.is_symlink()
    assert _names(tmp_path) == ["out.txt", "report.json"]


def test_stdout_alias_writes_descriptor_1_after_what_was_printed(
    capfd: pytest.CaptureFixture[str],
) -> None:
    print("printed first")  # buffered in sys.stdout until the writer flushes it
    atomic_write_text("/dev/stdout", TEXT)
    print("printed after")
    assert capfd.readouterr().out == "printed first\n" + TEXT + "printed after\n"


def test_closed_descriptor_is_an_oserror_naming_the_path() -> None:
    read_end, write_end = os.pipe()
    os.close(read_end)
    os.close(write_end)
    # `write_end` was open a moment ago and nothing in this thread reopened it.
    # Green against the unfixed helper on macOS, where the `stat` of a closed
    # `/dev/fd/N` already raised this error; it pins that the new branch keeps it.
    path = f"/dev/fd/{write_end}"
    with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
        atomic_write_text(path, TEXT)
    assert raised.value.errno == errno.EBADF
    assert raised.value.filename == path


def test_read_only_descriptor_is_an_oserror_and_the_file_is_untouched(tmp_path: Path) -> None:
    target = tmp_path / "in.txt"
    target.write_text("old\n")
    fd = os.open(target, os.O_RDONLY)
    try:
        with pytest.raises(OSError) as raised:  # noqa: PT011 - the errno is compared below
            atomic_write_text(f"/dev/fd/{fd}", TEXT)
    finally:
        os.close(fd)
    assert raised.value.errno == errno.EBADF
    assert target.read_text() == "old\n"
    assert _names(tmp_path) == ["in.txt"]


# --- a path that names an open descriptor: the commands ----------------------


def test_every_command_out_dev_stdout_redirected_to_a_file(
    command: str, reference: Reference, tmp_path: Path
) -> None:
    captured = tmp_path / "captured.txt"
    with open(captured, "wb") as out:
        inode = os.fstat(out.fileno()).st_ino
        proc = _run(command, "/dev/stdout", stdout=out)
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    assert b"failed to write" not in proc.stderr
    reference.assert_stdout_is_the_artifact_alone("/dev/stdout", captured.read_bytes(), proc.stderr)
    assert os.stat(captured).st_ino == inode, "the redirect's file was replaced"
    assert _names(tmp_path) == ["captured.txt", "reference"]


def test_every_command_out_dev_stdout_appended_to_a_file_keeps_its_earlier_lines(
    command: str, reference: Reference, tmp_path: Path
) -> None:
    log = tmp_path / "log.txt"
    log.write_bytes(b"earlier line\n")
    with open(log, "ab") as out:
        proc = _run(command, "/dev/stdout", stdout=out)
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    got = log.read_bytes()
    assert got.startswith(b"earlier line\n")
    reference.assert_stdout_is_the_artifact_alone(
        "/dev/stdout", got[len(b"earlier line\n") :], proc.stderr
    )


def test_every_command_out_dev_stdout_piped(command: str, reference: Reference) -> None:
    proc = _run(command, "/dev/stdout", stdout=subprocess.PIPE)
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    reference.assert_stdout_is_the_artifact_alone("/dev/stdout", proc.stdout, proc.stderr)


def test_every_command_out_dev_stderr_redirected_to_a_file(
    command: str, reference: Reference, tmp_path: Path
) -> None:
    captured = tmp_path / "err.txt"
    with open(captured, "wb") as err:
        proc = _run(command, "/dev/stderr", stdout=subprocess.PIPE, stderr=err)
    assert proc.returncode == reference.returncode, captured.read_text()
    assert captured.read_bytes().count(reference.artifact) == 1
    assert reference.stdout_for("/dev/stderr", proc.stdout) == reference.stdout


def test_every_command_out_dev_fd_n_with_the_descriptor_a_file(
    command: str, reference: Reference, tmp_path: Path
) -> None:
    captured = tmp_path / "fd.txt"
    with open(captured, "wb") as extra:
        number = extra.fileno()
        destination = f"/dev/fd/{number}"
        proc = _run(command, destination, stdout=subprocess.PIPE, pass_fds=[number])
    assert proc.returncode == reference.returncode, proc.stderr.decode()
    assert captured.read_bytes() == reference.artifact
    assert reference.stdout_for(destination, proc.stdout) == reference.stdout
    assert _names(tmp_path) == ["fd.txt", "reference"]


# --- controls: green against the unfixed helper ------------------------------


def test_control_regular_file_is_replaced_by_rename(tmp_path: Path) -> None:
    target = tmp_path / "r.md"
    target.write_text("old\n")
    target.chmod(0o640)
    before = os.stat(target).st_ino
    # A hard link keeps the old inode alive so the new file cannot reuse its number.
    os.link(target, tmp_path / "keep")
    atomic_write_text(target, TEXT)
    after = os.stat(target)
    assert target.read_bytes() == TEXT_BYTES
    assert after.st_ino != before, "a regular file is still written by temp file and rename"
    assert stat.S_IMODE(after.st_mode) == 0o640
    assert (tmp_path / "keep").read_text() == "old\n"
    assert _names(tmp_path) == ["keep", "r.md"]


def test_control_missing_target_is_created_with_its_parents(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "new.md"
    atomic_write_text(target, TEXT)
    assert target.read_bytes() == TEXT_BYTES
    assert stat.S_ISREG(os.lstat(target).st_mode)
    assert _names(target.parent) == ["new.md"]


@not_root
def test_control_read_only_file_is_still_refused(tmp_path: Path) -> None:
    target = tmp_path / "frozen.md"
    target.write_text("old\n")
    target.chmod(0o444)
    try:
        with pytest.raises(PermissionError) as raised:
            atomic_write_text(target, TEXT)
        assert raised.value.errno == errno.EACCES
        assert target.read_text() == "old\n"
        assert _names(tmp_path) == ["frozen.md"]
    finally:
        target.chmod(0o644)


def test_control_directory_is_still_refused(tmp_path: Path) -> None:
    target = tmp_path / "adir"
    target.mkdir()
    with pytest.raises(IsADirectoryError):
        atomic_write_text(target, TEXT)
    assert target.is_dir()
    assert _names(tmp_path) == ["adir"]
    assert _names(target) == []


def test_control_every_command_writes_the_same_artifact_twice(
    command: str, reference: Reference, tmp_path: Path
) -> None:
    # The comparisons above rest on this: a second run to a regular file gives
    # the bytes and the exit code the reference run gave.
    again = tmp_path / "again.out"
    proc = _run(command, str(again), stdout=subprocess.PIPE)
    assert proc.returncode == reference.returncode
    assert again.read_bytes() == reference.artifact
    assert reference.stdout_for(str(again), proc.stdout) == reference.stdout
