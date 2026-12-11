"""A symlink loop given as `--snapshots` / `--snapshot` is `error:` + exit 2 (#340).

Measured on `main` 40d5e78, macOS, with `ln -s b a; ln -s a b`: on Python
3.11.14 `run --snapshots a`, `update --snapshot a` and `diff --snapshot a`
each ended in `RuntimeError: Symlink loop from '.../a'` at exit 1, the
"regressions found" code. On Python 3.14 the same commands printed one
`error:` line and exited 2.

Before Python 3.13 a non-strict `Path.resolve()` raises `RuntimeError` on a
loop, and the three call sites in `cli.py` guard `resolve()` with
`except OSError`. So the arms that use a real loop fail against the old code
only on 3.11 and 3.12, which are the interpreters CI runs. The arms named
`simulated` replace `Path.resolve` with one that raises the way 3.11 does, so
they fail against the old code on every interpreter.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from prompt_regression import cli
from prompt_regression.cli import main

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX symlinks")

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "snapshots"
CANDIDATES = ROOT / "examples" / "candidates.jsonl"


@pytest.fixture
def loop(tmp_path: Path) -> Path:
    """`a -> b -> a`: a path that exists as a link and can never be opened."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.symlink_to(b)
    b.symlink_to(a)
    return a


def _commands(path: str) -> dict[str, list[str]]:
    return {
        "run": ["run", "--snapshots", path, "--candidates", str(CANDIDATES)],
        "update": ["update", "--snapshot", path, "--canonical", "x", "--force"],
        "diff": ["diff", "--snapshot", path, "--candidate", "x"],
    }


COMMANDS = sorted(_commands(""))


def _assert_one_error_line(err: str) -> None:
    assert "Traceback" not in err
    lines = err.splitlines()
    assert len(lines) == 1, err
    assert lines[0].startswith("error: ")


# --- a real loop: red on 3.11 / 3.12 without the fix -------------------------


@pytest.mark.parametrize("command", COMMANDS)
def test_absolute_loop_path_exits_2_with_one_error_line(
    command: str, loop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_commands(str(loop))[command]) == 2
    captured = capsys.readouterr()
    _assert_one_error_line(captured.err)
    assert captured.out == ""


@pytest.mark.parametrize("command", COMMANDS)
def test_relative_loop_path_exits_2_with_one_error_line(
    command: str,
    loop: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(loop.parent)
    assert main(_commands(loop.name)[command]) == 2
    _assert_one_error_line(capsys.readouterr().err)


def test_update_leaves_the_loop_as_it_was(loop: Path) -> None:
    """`update --force` writes the snapshot it loaded; a loop was never loaded."""
    assert main(_commands(str(loop))["update"]) == 2
    assert sorted(p.name for p in loop.parent.iterdir()) == ["a", "b"]
    assert loop.is_symlink()
    assert (loop.parent / "b").is_symlink()


def test_resolved_returns_the_absolute_path_of_a_loop(loop: Path) -> None:
    resolved = cli._resolved(str(loop))
    assert resolved.is_absolute()
    assert resolved.name == "a"
    assert resolved.is_symlink()


# --- the 3.11 behaviour simulated: red on every interpreter without the fix --


@pytest.fixture
def resolve_raises_like_3_11(loop: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make `Path.resolve()` raise for the loop, as it does before Python 3.13."""
    real = Path.resolve

    def resolve(self: Path, strict: bool = False) -> Path:
        if os.path.abspath(self) == os.path.abspath(loop):
            raise RuntimeError(f"Symlink loop from {str(self)!r}")
        return real(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)


@pytest.mark.usefixtures("resolve_raises_like_3_11")
@pytest.mark.parametrize("command", COMMANDS)
def test_simulated_runtime_error_from_resolve_exits_2(
    command: str, loop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_commands(str(loop))[command]) == 2
    _assert_one_error_line(capsys.readouterr().err)


@pytest.mark.usefixtures("resolve_raises_like_3_11")
def test_simulated_resolved_falls_back_to_the_absolute_path(loop: Path) -> None:
    assert cli._resolved(str(loop)) == Path(os.path.abspath(loop))


# --- what the helper must keep doing -----------------------------------------


def test_resolved_still_follows_an_ordinary_symlink(tmp_path: Path) -> None:
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    assert cli._resolved(str(link)) == target.resolve()


def test_resolved_does_not_swallow_an_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The callers' `except OSError` guards own this one (#334): it must still reach them."""

    def resolve(self: Path, strict: bool = False) -> Path:
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(FileNotFoundError):
        cli._resolved(str(tmp_path / "x"))


# --- controls: these hold with and without the fix ---------------------------


def test_control_run_on_the_real_examples_still_resolves_and_runs(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The committed examples exit 1 (one regression), as the README says."""
    rc = main(
        ["run", "--snapshots", str(EXAMPLES), "--candidates", str(CANDIDATES), "--format", "json"]
    )
    assert rc == 1
    assert json.loads(capsys.readouterr().out)


def test_control_loop_as_candidates_already_exits_2(
    loop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "--snapshots", str(EXAMPLES), "--candidates", str(loop)]) == 2
    _assert_one_error_line(capsys.readouterr().err)


def test_control_loop_as_out_already_exits_2(
    loop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = main(
        ["run", "--snapshots", str(EXAMPLES), "--candidates", str(CANDIDATES), "--out", str(loop)]
    )
    assert rc == 2
    assert "error: failed to write" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["validate", "stats"])
def test_control_validate_and_stats_already_exit_2(
    command: str, loop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([command, str(loop)]) == 2
    _assert_one_error_line(capsys.readouterr().err)
