"""`render_regression_demo.py --out-html /dev/stdout` puts only the HTML on stdout (#345).

The script writes its HTML through `atomic_write_text`, which supports
`/dev/stdout`, and then printed its status line to the same stdout. Measured
on 24a1a8f: redirected to a file, the output was 5870 bytes against 5816 for
`--out-html file.html`, the difference being `html wrote /dev/stdout
(verdict: fail, cosine: 0.218)` after `</html>`, at exit 0. `prompt-snap
run/diff/validate --out /dev/stdout` already match their file form byte for
byte.

The status line now goes to stderr when the destination names this process's
stdout, and stays on stdout for every other destination. The stream rows run
the script in a child process, because the question is what reaches the real
descriptors, and compare against the bytes the same command writes to an
ordinary file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from prompt_regression.io import names_stdout

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX descriptor names")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "render_regression_demo.py"
SUBPROCESS_TIMEOUT_S = 60
STATUS = "html wrote {dest} (verdict: fail, cosine: 0.218)"


def _render(
    dest: str, *, stdout: object = subprocess.PIPE, pass_fds: tuple[int, ...] = ()
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--no-screenshot", "--out-html", dest],
        stdout=stdout,
        stderr=subprocess.PIPE,
        timeout=SUBPROCESS_TIMEOUT_S,
        cwd=str(ROOT),
        pass_fds=pass_fds,
    )


@pytest.fixture
def html_written_to_a_file(tmp_path: Path) -> bytes:
    """The bytes `--out-html FILE` writes: what a stdout destination must match."""
    target = tmp_path / "to-file.html"
    done = _render(str(target))
    assert done.returncode == 0, done.stderr.decode()
    html = target.read_bytes()
    assert html.rstrip().endswith(b"</html>")
    return html


def _stdout_names(tmp_path: Path) -> list[str]:
    link = tmp_path / "link-to-stdout"
    link.symlink_to("/dev/stdout")
    names = ["/dev/stdout", "/dev/fd/1", str(link)]
    if os.path.exists("/proc/self/fd/1"):  # Linux only; macOS has no /proc
        names.append("/proc/self/fd/1")
    return names


# --- the destination is stdout: the HTML alone, the status line on stderr ----


def test_stdout_destination_redirected_to_a_file_holds_exactly_the_html(
    tmp_path: Path, html_written_to_a_file: bytes
) -> None:
    for name in _stdout_names(tmp_path):
        redirected = tmp_path / "redirected.html"
        with open(redirected, "wb") as sink:
            done = _render(name, stdout=sink)
        assert done.returncode == 0, done.stderr.decode()
        assert redirected.read_bytes() == html_written_to_a_file, name
        assert STATUS.format(dest=name) in done.stderr.decode(), name


def test_stdout_destination_piped_holds_exactly_the_html(
    tmp_path: Path, html_written_to_a_file: bytes
) -> None:
    for name in _stdout_names(tmp_path):
        done = _render(name)
        assert done.returncode == 0, done.stderr.decode()
        assert done.stdout == html_written_to_a_file, name
        assert STATUS.format(dest=name) in done.stderr.decode(), name


def test_stdout_destination_appended_to_a_log_adds_only_the_html(
    tmp_path: Path, html_written_to_a_file: bytes
) -> None:
    log = tmp_path / "log"
    log.write_bytes(b"earlier line\n")
    with open(log, "ab") as sink:
        done = _render("/dev/stdout", stdout=sink)
    assert done.returncode == 0, done.stderr.decode()
    assert log.read_bytes() == b"earlier line\n" + html_written_to_a_file


# --- controls: every other destination keeps the status line on stdout -------


def test_file_destination_keeps_the_status_line_on_stdout(tmp_path: Path) -> None:
    target = tmp_path / "report.html"
    done = _render(str(target))
    assert done.returncode == 0, done.stderr.decode()
    assert done.stdout.decode() == STATUS.format(dest=target) + "\n"
    assert done.stderr == b""


def test_stderr_destination_keeps_the_status_line_on_stdout(html_written_to_a_file: bytes) -> None:
    """The HTML is on stderr here, so stdout is the stream that is free."""
    done = _render("/dev/stderr")
    assert done.returncode == 0, done.stderr.decode()
    assert done.stderr == html_written_to_a_file
    assert done.stdout.decode() == STATUS.format(dest="/dev/stderr") + "\n"


def test_another_descriptor_keeps_the_status_line_on_stdout(
    tmp_path: Path, html_written_to_a_file: bytes
) -> None:
    target = tmp_path / "fd-target.html"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        done = _render(f"/dev/fd/{fd}", pass_fds=(fd,))
    finally:
        os.close(fd)
    assert done.returncode == 0, done.stderr.decode()
    assert target.read_bytes() == html_written_to_a_file
    assert done.stdout.decode() == STATUS.format(dest=f"/dev/fd/{fd}") + "\n"
    assert done.stderr == b""


# --- the rule itself -----------------------------------------------------------


@pytest.mark.parametrize("name", ["/dev/stdout", "/dev/fd/1", "/dev/fd/01"])
def test_names_of_descriptor_1_are_stdout(name: str) -> None:
    assert names_stdout(name) is True
    assert names_stdout(Path(name)) is True


@pytest.mark.parametrize(
    "name",
    [
        "/dev/stderr",
        "/dev/stdin",
        "/dev/fd/0",
        "/dev/fd/2",
        "/dev/fd/3",
        "/dev/fd/10",
        "/dev/fd/11",
        "/dev/null",
        "/dev/stdout/x",
        "stdout",
        "report.html",
        "-",
    ],
)
def test_other_names_are_not_stdout(name: str) -> None:
    assert names_stdout(name) is False


def test_symlink_names_stdout_only_when_it_leads_to_descriptor_1(tmp_path: Path) -> None:
    to_stdout = tmp_path / "out"
    to_stdout.symlink_to("/dev/stdout")
    chained = tmp_path / "chained"
    chained.symlink_to(to_stdout)
    to_stderr = tmp_path / "err"
    to_stderr.symlink_to("/dev/stderr")
    to_file = tmp_path / "file-link"
    to_file.symlink_to(tmp_path / "plain")
    assert names_stdout(to_stdout) is True
    assert names_stdout(chained) is True
    assert names_stdout(to_stderr) is False
    assert names_stdout(to_file) is False
