"""What ``scripts/render_regression_demo.py`` hands to its screenshot tool (#359).

The Playwright branch built its URL as ``"file://" + absolute path``. Nothing
was percent-encoded, so a ``#`` or ``?`` in a directory name ended the path,
``%41`` was decoded to ``A``, and ``link/../out`` was collapsed by the browser
without asking the filesystem what ``link`` is. The browser then loaded a
different file, or none, while the script reported a screenshot.

No test here launches a browser or ``wkhtmltoimage``. ``playwright.sync_api``
is replaced in ``sys.modules`` by a recorder, and the ``wkhtmltoimage`` tests
make that import fail and replace ``shutil.which`` and ``subprocess.run``.
Each fixture asserts the replacement is the object the script will reach, so
the tests behave the same whether or not Playwright is installed.
"""

from __future__ import annotations

import contextlib
import io
import os
import posixpath
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import render_regression_demo as demo  # noqa: E402

needs_symlink = pytest.mark.skipif(sys.platform == "win32", reason="needs an unprivileged symlink")

# (--out-html as typed, the file that names relative to the working directory)
PLAIN = ("plain/demo.html", "plain/demo.html")
HASH = ("C#/demo.html", "C#/demo.html")
PERCENT = ("%41/demo.html", "%41/demo.html")
QUERY = ("q?x/demo.html", "q?x/demo.html")
SYMLINK = ("link/../out/demo.html", "real/out/demo.html")

CASES = [
    pytest.param(*PLAIN, id="plain"),
    pytest.param(*HASH, id="hash-directory"),
    pytest.param(*PERCENT, id="percent-41-directory"),
    pytest.param(
        *QUERY,
        id="question-mark-directory",
        marks=pytest.mark.skipif(sys.platform == "win32", reason="'?' is not a legal name"),
    ),
    pytest.param(*SYMLINK, id="dotdot-after-a-symlink", marks=needs_symlink),
]


class _FakePlaywright:
    """Stands in for ``playwright.sync_api``; records instead of rendering."""

    def __init__(self) -> None:
        self.launches = 0
        self.gotos: list[str] = []
        self.screenshots: list[str] = []
        self.closed = 0

    # The script's call chain, in order.
    @contextlib.contextmanager
    def sync_playwright(self) -> Iterator[_FakePlaywright]:
        yield self

    @property
    def chromium(self) -> _FakePlaywright:
        return self

    def launch(self, *args: object, **kwargs: object) -> _FakePlaywright:
        self.launches += 1
        return self

    def new_page(self, *args: object, **kwargs: object) -> _FakePlaywright:
        return self

    def goto(self, url: str, *args: object, **kwargs: object) -> None:
        self.gotos.append(url)

    def screenshot(self, *, path: str, **kwargs: object) -> None:
        self.screenshots.append(path)

    def close(self) -> None:
        self.closed += 1


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A working directory with ``link`` -> ``real/deep`` where symlinks exist."""
    (tmp_path / "real" / "deep").mkdir(parents=True)
    if sys.platform != "win32":
        (tmp_path / "link").symlink_to(tmp_path / "real" / "deep", target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def playwright(monkeypatch: pytest.MonkeyPatch) -> _FakePlaywright:
    fake = _FakePlaywright()
    package = types.ModuleType("playwright")
    api = types.ModuleType("playwright.sync_api")
    api.sync_playwright = fake.sync_playwright  # type: ignore[attr-defined]
    package.sync_api = api  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "playwright", package)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)

    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    assert sync_playwright == fake.sync_playwright, "Playwright must be faked before main() runs"
    return fake


@pytest.fixture
def wkhtmltoimage(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """No Playwright, and a ``wkhtmltoimage`` that records its argv."""
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(ImportError):
        from playwright.sync_api import sync_playwright  # noqa: F401

    calls: list[list[str]] = []

    def _which(name: str, *args: object, **kwargs: object) -> str | None:
        return "/nonexistent/bin/wkhtmltoimage" if name == "wkhtmltoimage" else None

    def _run(argv: list[str], *args: object, **kwargs: object) -> None:
        assert argv[0] == "wkhtmltoimage", f"unexpected subprocess: {argv!r}"
        calls.append(list(argv))

    monkeypatch.setattr(demo.shutil, "which", _which)
    monkeypatch.setattr(demo.subprocess, "run", _run)
    assert demo.subprocess.run is _run, "wkhtmltoimage must be faked before main() runs"
    return calls


def _run_demo(out_html: str) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = demo.main([f"--out-html={out_html}", "--out-png=shot.png"])
    return rc, buf.getvalue()


def _file_a_browser_would_load(url: str) -> Path:
    """The file a ``file://`` URL names, read the way a browser reads it.

    ``#`` starts the fragment and ``?`` the query, neither of which is part of
    the path; percent-escapes in the path are decoded; and dot segments are
    removed from the URL itself (RFC 3986 5.2.4), without asking the
    filesystem what the segment before ``..`` is.
    """
    parts = urlsplit(url)
    assert parts.scheme == "file", f"expected a file:// URL; got {url!r}"
    assert parts.netloc == "", f"a local file URL has no host; got {url!r}"
    return Path(url2pathname(posixpath.normpath(parts.path)))


def _assert_names(handed_over: str, loaded: Path, written: Path) -> None:
    assert written.is_file(), f"the script should have written {written}"
    assert loaded.is_file(), f"the tool was handed {handed_over!r}, which names no file"
    assert os.path.samefile(loaded, written), (
        f"the tool was handed {handed_over!r}, which is not the report at {written}"
    )


@pytest.mark.parametrize(("out_html", "written"), CASES)
def test_playwright_is_sent_the_url_of_the_report_that_was_written(
    playwright: _FakePlaywright, tree: Path, out_html: str, written: str
) -> None:
    rc, out = _run_demo(out_html)

    assert rc == 0, out
    assert "screenshot: playwright → shot.png" in out
    assert playwright.launches == 1
    assert playwright.closed == 1
    assert playwright.screenshots == ["shot.png"]
    assert len(playwright.gotos) == 1, f"expected one page.goto; got {playwright.gotos!r}"
    url = playwright.gotos[0]
    _assert_names(url, _file_a_browser_would_load(url), tree / written)
    assert urlsplit(url).fragment == "", url
    assert urlsplit(url).query == "", url


def test_playwright_is_sent_the_url_of_an_absolute_out_html(
    playwright: _FakePlaywright, tree: Path
) -> None:
    """The default ``--out-html`` under a clone whose path contains ``#``."""
    target = tree / "C#-tools" / "docs" / "demo.html"

    rc, out = _run_demo(str(target))

    assert rc == 0, out
    (url,) = playwright.gotos
    _assert_names(url, _file_a_browser_would_load(url), target)


def test_a_sibling_directory_named_by_the_truncated_url_is_not_photographed(
    playwright: _FakePlaywright, tree: Path
) -> None:
    """``C#/demo.html`` cut at the ``#`` is ``C``; with a directory ``C`` present
    the browser loaded that instead and the script reported a screenshot."""
    (tree / "C").mkdir()

    rc, out = _run_demo("C#/demo.html")

    assert rc == 0, out
    (url,) = playwright.gotos
    loaded = _file_a_browser_would_load(url)
    assert not os.path.samefile(loaded, tree / "C")
    _assert_names(url, loaded, tree / "C#" / "demo.html")


@needs_symlink
def test_a_stale_report_at_the_collapsed_path_is_not_photographed(
    playwright: _FakePlaywright, tree: Path
) -> None:
    """``link/../out`` is ``real/out`` to the OS and ``out`` to a browser; an
    older ``out/demo.html`` was photographed in place of the new report."""
    stale = tree / "out" / "demo.html"
    stale.parent.mkdir()
    stale.write_text("<!doctype html><title>stale</title>", encoding="utf-8")

    rc, out = _run_demo("link/../out/demo.html")

    assert rc == 0, out
    (url,) = playwright.gotos
    loaded = _file_a_browser_would_load(url)
    assert not os.path.samefile(loaded, stale)
    _assert_names(url, loaded, tree / "real" / "out" / "demo.html")
    assert stale.read_text(encoding="utf-8") == "<!doctype html><title>stale</title>"


@pytest.mark.parametrize(("out_html", "written"), CASES)
def test_wkhtmltoimage_is_handed_a_path_that_names_the_report(
    wkhtmltoimage: list[list[str]], tree: Path, out_html: str, written: str
) -> None:
    """Control: this branch passes a filesystem path, not a URL, so the
    operating system reads ``#``, ``%41`` and ``link/..`` as the script's own
    write did. It passed before #359 and is pinned so it stays a path."""
    rc, out = _run_demo(out_html)

    assert rc == 0, out
    assert "screenshot: wkhtmltoimage → shot.png" in out
    assert len(wkhtmltoimage) == 1, f"expected one wkhtmltoimage call; got {wkhtmltoimage!r}"
    argv = wkhtmltoimage[0]
    assert argv[:2] == ["wkhtmltoimage", "--quiet"], argv
    assert argv[3:] == ["shot.png"], argv
    assert "://" not in argv[2], f"expected a path, not a URL; got {argv[2]!r}"
    _assert_names(argv[2], Path(argv[2]), tree / written)


def test_no_screenshot_reaches_neither_tool(
    playwright: _FakePlaywright, tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Control: ``--no-screenshot`` never built a URL."""

    def _refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("subprocess.run must not be reached")

    monkeypatch.setattr(demo.subprocess, "run", _refuse)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = demo.main(["--out-html=C#/demo.html", "--out-png=shot.png", "--no-screenshot"])

    assert rc == 0, buf.getvalue()
    assert playwright.launches == 0
    assert playwright.gotos == []
    assert (tree / "C#" / "demo.html").is_file()
    assert not (tree / "shot.png").exists()
