"""STAGE 2 of ``scripts/capture_demo.py`` with the browser faked (#355).

Every other capture test passes ``--no-open``, and the default output
directory is absolute, so nothing reached the line that turns the report's
path into a ``file://`` URI. With a relative ``--output-dir`` -- the form the
script's own usage block shows -- ``Path.as_uri()`` raised ``ValueError``
after the report was written, and the run ended in a traceback before STAGE 3.

No test here opens a real browser: ``webbrowser.open`` is replaced by a
recorder before ``main`` runs, and the fixture asserts the replacement is the
object the script will call.
"""

from __future__ import annotations

import io
import os
import posixpath
import sys
from contextlib import redirect_stdout
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

from tests.test_capture_demo_smoke import _load_capture_module

HTML_NAME = "regression_demo.html"


@pytest.fixture
def capture(monkeypatch: pytest.MonkeyPatch):
    """The capture module with ``webbrowser.open`` recording instead of opening."""
    mod = _load_capture_module()
    calls: list[str] = []

    def _record(url: str, *args: object, **kwargs: object) -> bool:
        calls.append(url)
        return True

    monkeypatch.setattr(mod.webbrowser, "open", _record)
    assert mod.webbrowser.open is _record, "the browser must be faked before main() runs"
    return mod, calls


def _run(mod, argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = mod.main(["--pause-seconds", "0", *argv])
    return rc, buf.getvalue()


def _file_a_browser_would_load(url: str) -> Path:
    """The file a ``file://`` URL names, with ``..`` collapsed textually.

    A browser normalises dot segments in the URL itself (RFC 3986 5.2.4)
    and never asks the filesystem what the segment before ``..`` is.
    """
    parts = urlsplit(url)
    assert parts.scheme == "file", f"expected a file:// URL; got {url!r}"
    return Path(url2pathname(posixpath.normpath(parts.path)))


def _assert_completed_and_opened(rc: int, out: str, calls: list[str], written: Path) -> None:
    assert rc == 0, f"capture_demo exited {rc}; stdout:\n{out}"
    assert out.index("STAGE 1") < out.index("STAGE 2") < out.index("STAGE 3")
    assert "prompt-snap exit code: 1" in out, "STAGE 3 must run after the browser stage"
    assert written.is_file(), f"STAGE 1 should have written {written}"
    assert len(calls) == 1, f"expected exactly one browser call; got {calls!r}"
    opened = _file_a_browser_would_load(calls[0])
    assert opened.is_file(), f"the browser was sent {calls[0]!r}, which names no file"
    assert os.path.samefile(opened, written), (
        f"the browser was sent {calls[0]!r}, which is not the report at {written}"
    )


@pytest.mark.parametrize("relative_dir", ["demo-artifacts", "docs/demo-artifacts", "."])
def test_relative_output_dir_opens_the_report_and_completes(
    capture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative_dir: str
) -> None:
    mod, calls = capture
    monkeypatch.chdir(tmp_path)

    rc, out = _run(mod, ["--output-dir", relative_dir])

    _assert_completed_and_opened(rc, out, calls, tmp_path / relative_dir / HTML_NAME)


def test_absolute_output_dir_opens_the_report_and_completes(capture, tmp_path: Path) -> None:
    """Control: this passed before #355; a relative directory must now match it."""
    mod, calls = capture
    target = tmp_path / "abs-out"

    rc, out = _run(mod, ["--output-dir", str(target)])

    _assert_completed_and_opened(rc, out, calls, target / HTML_NAME)


@pytest.mark.skipif(sys.platform == "win32", reason="needs an unprivileged symlink")
def test_dotdot_after_a_symlink_opens_the_file_that_was_written(
    capture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``link/../out`` is ``real/out`` to the OS and ``out`` to a browser.

    Prefixing the working directory is therefore not enough: the URL would
    name ``<cwd>/out``, a directory STAGE 1 never wrote to.
    """
    mod, calls = capture
    (tmp_path / "real" / "deep").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real" / "deep", target_is_directory=True)
    monkeypatch.chdir(tmp_path)

    rc, out = _run(mod, ["--output-dir", "link/../out"])

    _assert_completed_and_opened(rc, out, calls, tmp_path / "real" / "out" / HTML_NAME)
    assert not (tmp_path / "out").exists()


def test_no_open_makes_no_browser_call_for_a_relative_dir(
    capture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Control: ``--no-open`` never reached the URI line, relative or not."""
    mod, calls = capture
    monkeypatch.chdir(tmp_path)

    rc, out = _run(mod, ["--no-open", "--output-dir", "demo-artifacts"])

    assert rc == 0, f"capture_demo exited {rc}; stdout:\n{out}"
    assert calls == []
    assert (tmp_path / "demo-artifacts" / HTML_NAME).is_file()
