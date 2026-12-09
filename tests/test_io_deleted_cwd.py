"""A write does not need the working directory unless its path is relative (#334).

Measured on `main` 6b3045e (macOS, Python 3.12), in a process whose working
directory had been removed, where ``os.getcwd()`` raises ``FileNotFoundError``:

- ``diff --out /abs/out.txt``, ``validate --out /abs/out.txt``, ``run --out
  /abs/out.txt`` and ``diff --out /dev/stdout`` each printed ``error: failed to
  write <path>: [Errno 2] No such file or directory`` and exited 2 with nothing
  written. ``update --snapshot /abs/s.yml --force`` exited 2 the same way and
  left the snapshot as it was. The same ``diff`` without ``--out`` exited 0.
- ``update --snapshot s.yml --force`` and ``run --snapshots snaps`` (relative
  paths) ended in a traceback from ``Path.resolve()`` and exit 1.

A relative ``--out out.txt`` already ended in ``error: failed to write
out.txt`` and exit 2; those arms are named ``test_control_…`` and pin that the
fix keeps it.

The cause of the first group was ``_descriptor_alias`` calling ``os.getcwd()``
for every path, absolute ones included (#327).

Every CLI arm here runs a real subprocess that removes its own working
directory before it imports the package. Nothing is skipped on Linux. The child
reports what ``os.getcwd()`` did there, and the assertions do not depend on the
answer: an absolute target is written whatever the working directory is, and a
relative one cannot be reached through a directory that no longer exists, so it
is ``error:`` + exit 2 and never a traceback. The in-process arms replace
``os.getcwd`` with one that raises, so they fail against the old code on any
platform.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import prompt_regression.io as io_module
from prompt_regression.io import (
    _descriptor_alias,
    atomic_write_text,
    load_snapshot,
    save_snapshot,
)

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason="a directory in use as a working directory cannot be removed on Windows",
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "snapshots" / "creative_kite_v1.yml"
CANONICAL = "A kite rides the wind above the hill."
CANDIDATE = "A kite rides the wind above the hill today."
NEW_CANONICAL = "A new baseline sentence that was not in the file before."
SUBPROCESS_TIMEOUT_S = 60
GETCWD_MARK = "child-getcwd:"

#: Removes the working directory it was started in (argv[1]), says on stderr
#: what `os.getcwd()` does afterwards, then runs the CLI with the rest of argv.
_CHILD = f"""
import os, sys
os.rmdir(sys.argv[1])
try:
    os.getcwd()
except OSError as e:
    print("{GETCWD_MARK} raises " + type(e).__name__, file=sys.stderr)
else:
    print("{GETCWD_MARK} returns", file=sys.stderr)
from prompt_regression.cli import main
sys.exit(main(sys.argv[2:]))
"""


@pytest.fixture(scope="module")
def hash_snapshot_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    """The example snapshot re-embedded with the default embedder, so `diff` runs."""
    path = tmp_path_factory.mktemp("seed") / "s.yml"
    path.write_bytes(EXAMPLE.read_bytes())
    subprocess.run(
        [
            *[sys.executable, "-m", "prompt_regression.cli"],
            *["update", "--snapshot", str(path), "--canonical", CANONICAL, "--force"],
        ],
        check=True,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT_S,
    )
    return path.read_bytes()


class Workspace:
    """A snapshots dir, a candidates file and a directory the child will remove."""

    def __init__(self, base: Path, snapshot_bytes: bytes) -> None:
        self.base = base
        self.snapshots = base / "snaps"
        self.snapshots.mkdir()
        self.snapshot = self.snapshots / "s.yml"
        self.snapshot.write_bytes(snapshot_bytes)
        self.candidates = base / "candidates.jsonl"
        self.candidates.write_text(
            json.dumps({"snapshot": "s.yml", "candidate": CANDIDATE}) + "\n", encoding="utf-8"
        )
        self.out = base / "out.txt"
        self.gone = base / "gone"
        self.gone.mkdir()

    def run(self, *argv: str) -> subprocess.CompletedProcess[str]:
        """Run `prompt-snap *argv` in a child that removes its working directory first."""
        result = subprocess.run(
            [sys.executable, "-c", _CHILD, str(self.gone), *argv],
            cwd=self.gone,
            capture_output=True,
            text=True,
            timeout=SUBPROCESS_TIMEOUT_S,
        )
        # The precondition of every arm: the child really ran with its working
        # directory removed, and said what `os.getcwd()` does there.
        assert not self.gone.exists(), result.stderr
        assert GETCWD_MARK in result.stderr, result.stderr
        return result

    def diff_args(self) -> list[str]:
        return [
            *["diff", "--snapshot", str(self.snapshot), "--candidate", CANDIDATE],
            *["--threshold", "0.1", "--warn-band", "0"],
        ]

    def run_args(self) -> list[str]:
        return ["run", "--snapshots", str(self.snapshots), "--candidates", str(self.candidates)]


@pytest.fixture
def ws(tmp_path: Path, hash_snapshot_bytes: bytes) -> Workspace:
    return Workspace(tmp_path, hash_snapshot_bytes)


def _error_lines(result: subprocess.CompletedProcess[str]) -> str:
    """The child's stderr without the line the child script itself printed."""
    return "".join(
        line for line in result.stderr.splitlines(keepends=True) if GETCWD_MARK not in line
    )


def _assert_clean_refusal(result: subprocess.CompletedProcess[str]) -> None:
    errors = _error_lines(result)
    assert "Traceback" not in result.stderr, result.stderr
    assert result.returncode == 2, result.stderr
    assert errors.startswith("error: "), result.stderr


# --- an absolute target, from a removed working directory --------------------


def test_control_diff_without_out_runs_from_a_removed_directory(ws: Workspace) -> None:
    """Green before the fix too: the command itself never needed the directory."""
    result = ws.run(*ws.diff_args())
    assert result.returncode == 0, result.stderr
    assert "s.yml" in result.stdout or "pass" in result.stdout.lower()
    assert _error_lines(result) == ""


def test_diff_out_absolute_is_written(ws: Workspace) -> None:
    plain = ws.run(*ws.diff_args())
    ws.gone.mkdir()
    result = ws.run(*ws.diff_args(), "--out", str(ws.out))
    assert result.returncode == 0, result.stderr
    assert _error_lines(result) == ""
    assert ws.out.read_text(encoding="utf-8") == plain.stdout
    assert plain.stdout.strip()


def test_validate_out_absolute_is_written(ws: Workspace) -> None:
    result = ws.run("validate", str(ws.snapshots), "--out", str(ws.out))
    assert result.returncode == 0, result.stderr
    assert _error_lines(result) == ""
    assert ws.out.read_text(encoding="utf-8").strip()


def test_run_out_absolute_is_written(ws: Workspace) -> None:
    result = ws.run(*ws.run_args(), "--out", str(ws.out))
    assert result.returncode == 0, result.stderr
    assert _error_lines(result) == ""
    assert "s.yml" in ws.out.read_text(encoding="utf-8")


def test_out_absolute_creates_missing_parent_directories(ws: Workspace) -> None:
    out = ws.base / "made" / "here" / "out.txt"
    result = ws.run("validate", str(ws.snapshots), "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert out.read_text(encoding="utf-8").strip()


def test_update_absolute_snapshot_is_rewritten(ws: Workspace) -> None:
    before = ws.snapshot.read_bytes()
    result = ws.run(
        *["update", "--snapshot", str(ws.snapshot), "--canonical", NEW_CANONICAL, "--force"]
    )
    assert result.returncode == 0, result.stderr
    assert _error_lines(result) == ""
    assert ws.snapshot.read_bytes() != before
    assert load_snapshot(ws.snapshot).canonical.text == NEW_CANONICAL
    assert [p.name for p in ws.snapshots.iterdir()] == ["s.yml"]


def test_out_dev_stdout_still_names_the_stream(ws: Workspace) -> None:
    """An absolute descriptor name is still recognised: the report reaches stdout."""
    plain = ws.run(*ws.diff_args())
    ws.gone.mkdir()
    result = ws.run(*ws.diff_args(), "--out", "/dev/stdout")
    assert result.returncode == 0, result.stderr
    assert _error_lines(result) == ""
    assert result.stdout == plain.stdout
    assert plain.stdout.strip()


def test_out_through_an_absolute_symlink_writes_the_linked_file(ws: Workspace) -> None:
    real = ws.base / "real.txt"
    real.write_text("old\n", encoding="utf-8")
    link = ws.base / "link.txt"
    link.symlink_to(real)
    result = ws.run("validate", str(ws.snapshots), "--out", str(link))
    assert result.returncode == 0, result.stderr
    assert link.is_symlink()
    assert real.read_text(encoding="utf-8") != "old\n"


# --- a relative path, from a removed working directory -----------------------


@pytest.mark.parametrize("out", ["out.txt", "sub/out.txt", "./out.txt"])
def test_control_diff_out_relative_is_a_clean_refusal(ws: Workspace, out: str) -> None:
    """Green before the fix too, and must stay so: the fix swallows the failing
    `os.getcwd()` for a relative name, and the ordinary write still has to
    report it as `error:` + exit 2 with nothing written."""
    result = ws.run(*ws.diff_args(), "--out", out)
    _assert_clean_refusal(result)
    assert f"failed to write {out}" in result.stderr
    assert not ws.out.exists()
    assert sorted(p.name for p in ws.base.iterdir()) == ["candidates.jsonl", "snaps"]


def test_control_validate_out_relative_is_a_clean_refusal(ws: Workspace) -> None:
    """Green before the fix too."""
    result = ws.run("validate", str(ws.snapshots), "--out", "out.txt")
    _assert_clean_refusal(result)
    assert "failed to write out.txt" in result.stderr


def test_control_run_out_relative_is_a_clean_refusal(ws: Workspace) -> None:
    """Green before the fix too."""
    result = ws.run(*ws.run_args(), "--out", "out.txt")
    _assert_clean_refusal(result)
    assert "failed to write out.txt" in result.stderr


def test_update_relative_snapshot_is_a_clean_refusal(ws: Workspace) -> None:
    """Was a traceback from `Path.resolve()` and exit 1."""
    before = ws.snapshot.read_bytes()
    result = ws.run(*["update", "--snapshot", "s.yml", "--canonical", NEW_CANONICAL, "--force"])
    _assert_clean_refusal(result)
    assert "could not load snapshot s.yml" in result.stderr
    assert ws.snapshot.read_bytes() == before


def test_run_relative_snapshots_dir_is_a_clean_refusal(ws: Workspace) -> None:
    """Was a traceback from `Path.resolve()` and exit 1."""
    result = ws.run("run", "--snapshots", "snaps", "--candidates", str(ws.candidates))
    _assert_clean_refusal(result)
    assert "snapshots dir not found" in result.stderr
    assert "snaps" in result.stderr


@pytest.mark.parametrize(
    "argv",
    [
        ["diff", "--snapshot", "s.yml", "--candidate", CANDIDATE],
        ["validate", "snaps"],
        ["stats", "snaps"],
    ],
    ids=["diff-snapshot", "validate-dir", "stats-dir"],
)
def test_control_other_relative_inputs_were_already_clean(ws: Workspace, argv: list[str]) -> None:
    """Green before the fix too: these three already ended in `error:` + exit 2."""
    _assert_clean_refusal(ws.run(*argv))


def test_control_run_relative_candidates_was_already_clean(ws: Workspace) -> None:
    result = ws.run("run", "--snapshots", str(ws.snapshots), "--candidates", "c.jsonl")
    _assert_clean_refusal(result)


# --- the library, with `os.getcwd` made to fail ------------------------------


@pytest.fixture
def no_cwd(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """`os.getcwd` as it is with the directory removed; counts its calls."""
    calls: list[int] = []

    def gone() -> str:
        calls.append(1)
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(io_module.os, "getcwd", gone)
    return calls


def test_absolute_path_never_reads_the_working_directory(tmp_path: Path, no_cwd: list[int]) -> None:
    assert _descriptor_alias(tmp_path / "out.txt") is None
    assert no_cwd == []


def test_atomic_write_text_absolute_without_a_working_directory(
    tmp_path: Path, no_cwd: list[int]
) -> None:
    target = tmp_path / "new" / "out.txt"
    atomic_write_text(target, "report\n")
    assert target.read_text(encoding="utf-8") == "report\n"
    assert [p.name for p in target.parent.iterdir()] == ["out.txt"]


def test_save_snapshot_absolute_without_a_working_directory(
    tmp_path: Path, no_cwd: list[int]
) -> None:
    snap = load_snapshot(EXAMPLE)
    target = tmp_path / "k.yml"
    assert save_snapshot(snap, target) == target
    assert load_snapshot(target).to_dict() == snap.to_dict()


@pytest.mark.parametrize(
    ("name", "fd"), [("/dev/stdin", 0), ("/dev/stdout", 1), ("/dev/stderr", 2), ("/dev/fd/7", 7)]
)
def test_absolute_descriptor_names_are_recognised_without_a_working_directory(
    name: str, fd: int, no_cwd: list[int]
) -> None:
    assert _descriptor_alias(Path(name)) == fd
    assert no_cwd == []


def test_save_snapshot_still_refuses_a_descriptor_without_a_working_directory(
    tmp_path: Path, no_cwd: list[int]
) -> None:
    snap = load_snapshot(EXAMPLE)
    with pytest.raises(OSError, match="open descriptor"):
        save_snapshot(snap, "/dev/stdout")


@pytest.mark.parametrize("name", ["out.txt", "sub/out.txt", "../out.txt", "dev/stdout"])
def test_relative_name_is_not_an_alias_when_the_directory_cannot_be_read(
    name: str, no_cwd: list[int]
) -> None:
    """The failure is not raised here: the ordinary write reports what is wrong."""
    assert _descriptor_alias(Path(name)) is None
    assert no_cwd == [1]


def test_control_relative_name_is_still_anchored_at_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Green before the fix too: a relative link to a stream is still that stream."""
    (tmp_path / "console").symlink_to("/dev/stderr")
    monkeypatch.chdir(tmp_path)
    assert _descriptor_alias(Path("console")) == 2
    assert _descriptor_alias(Path("plain.txt")) is None
