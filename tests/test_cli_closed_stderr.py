"""With no stderr, diagnostics are dropped and stdout carries only the artifact (#351).

Python sets `sys.stderr` to `None` when descriptor 2 is closed at startup
(`2>&-`), and `print(..., file=None)` writes to stdout. Every line the
commands meant for stderr was written to stdout instead. Measured on 0b01ad4:
`render_regression_demo.py --out-html /dev/stdout 2>&-` wrote 5870 bytes
against 5816, the status line following `</html>`; `prompt-snap validate` put
its per-file findings ahead of the totals row; an `error:` line at exit 2 and
argparse's usage text landed on a stdout that is empty under `2>/dev/null`.

Each child-process row runs one command twice, once with descriptor 2 on the
null device and once with descriptor 2 really closed, and compares the two
stdouts byte for byte, the `--out` file where there is one, and the two exit
codes. `subprocess` has no way to say "closed" for a standard stream, so the
child closes descriptor 2 itself between `fork` and `exec`.

The entry points are `prompt-snap` (run here the way its console script runs
it, `sys.exit(main())`, so the row does not depend on which copy is
installed), `python -m prompt_regression.cli`, and the two scripts under
`scripts/`. There is no `python -m prompt_regression`: the package has no
`__main__`.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from prompt_regression import cli
from prompt_regression import io as pr_io

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "snapshots"
CANDIDATES = ROOT / "examples" / "candidates.jsonl"
KITE = EXAMPLES / "creative_kite_v1.yml"
REFUND = EXAMPLES / "refund_window_v1.yml"  # stored with an embedder `diff` does not default to
CHILD_TIMEOUT = 120

CONSOLE_SCRIPT = "import sys\nfrom prompt_regression.cli import main\nsys.exit(main())\n"
SNAP = [sys.executable, "-c", CONSOLE_SCRIPT]
MODULE = [sys.executable, "-m", "prompt_regression.cli"]
RENDER = [sys.executable, str(ROOT / "scripts" / "render_regression_demo.py")]
CAPTURE = [sys.executable, str(ROOT / "scripts" / "capture_demo.py")]

child_process = pytest.mark.skipif(sys.platform == "win32", reason="POSIX descriptors")


def _close_descriptors(*fds: int) -> None:
    for fd in fds:
        os.close(fd)


def _run(
    argv: list[str], *, closed: tuple[int, ...] = (), stderr: int = subprocess.DEVNULL
) -> subprocess.CompletedProcess[bytes]:
    """Run *argv*; the descriptors in *closed* are closed in the child before it starts."""
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=stderr,
        timeout=CHILD_TIMEOUT,
        cwd=str(ROOT),
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        preexec_fn=(lambda: _close_descriptors(*closed)) if closed else None,
    )


@pytest.fixture
def bad_dir(tmp_path: Path) -> Path:
    """A snapshots directory with one file that is not valid YAML and one that is not a snapshot."""
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "broken.snapshot.yaml").write_text("id: [unclosed\n", encoding="utf-8")
    (bad / "other.yml").write_text("just: a mapping\n", encoding="utf-8")
    return bad


# name -> (argv with {bad} / {out} / {missing} placeholders, exit code, writes to stdout)
RUN = ["run", "--snapshots", str(EXAMPLES), "--candidates", str(CANDIDATES)]
CASES: dict[str, tuple[list[str], int, bool]] = {
    # --- the rows of the issue's table ---
    "render-to-stdout": ([*RENDER, "--out-html", "/dev/stdout", "--no-screenshot"], 0, True),
    "validate-bad": ([*SNAP, "validate", "{bad}"], 1, True),
    "validate-bad-out-stdout": ([*SNAP, "validate", "{bad}", "--out", "/dev/stdout"], 1, True),
    "validate-bad-out-file": ([*SNAP, "validate", "{bad}", "--out", "{out}"], 1, False),
    "diff-embedder-mismatch-json": (
        [*SNAP, "diff", "--snapshot", str(REFUND), "--candidate", "x", "--format", "json"],
        2,
        False,
    ),
    "run-bad-json": (
        [*SNAP, "run", "--snapshots", "{bad}", "--candidates", str(CANDIDATES)]
        + ["--format", "json"],
        2,
        False,
    ),
    # --- argparse writes its usage text itself, outside the package's funnel ---
    "usage-error": ([*SNAP, "bogus"], 2, False),
    "no-subcommand": ([*SNAP], 2, False),
    "module-usage-error": ([*MODULE, "bogus"], 2, False),
    "render-usage-error": ([*RENDER, "--bogus"], 2, False),
    "capture-usage-error": ([*CAPTURE, "--bogus"], 2, False),
    # --- the other entry points and error lines ---
    "module-validate-bad": ([*MODULE, "validate", "{bad}"], 1, True),
    "validate-missing-dir": ([*SNAP, "validate", "{missing}"], 2, False),
    "stats-missing-dir": ([*SNAP, "stats", "{missing}"], 2, False),
    "run-html-without-out": ([*SNAP, *RUN, "--format", "html"], 2, False),
    "update-without-force": (
        [*SNAP, "update", "--snapshot", str(KITE), "--canonical", "x"],
        2,
        False,
    ),
    "run-out-stderr": ([*SNAP, *RUN, "--out", "/dev/stderr"], 1, False),
    "render-write-error": ([*RENDER, "--out-html", "{bad}", "--no-screenshot"], 2, False),
    "capture-bad-pause": ([*CAPTURE, "--no-open", "--pause-seconds", "nan"], 2, False),
    "capture-output-dir-is-a-file": (
        [*CAPTURE, "--no-open", "--pause-seconds", "0", "--output-dir", "{bad}/other.yml"],
        2,
        False,
    ),
    # --- controls: nothing these print is meant for stderr ---
    "help": ([*SNAP, "--help"], 0, True),
    "validate-clean": ([*SNAP, "validate", str(EXAMPLES)], 0, True),
    "validate-bad-as-json": ([*SNAP, "validate", "{bad}", "--json"], 1, True),
    "stats": ([*SNAP, "stats", str(EXAMPLES)], 0, True),
    "run-text": ([*SNAP, *RUN], 1, True),
    "run-html-to-file": ([*SNAP, *RUN, "--format", "html", "--out", "{out}"], 1, False),
    "diff-fail-verdict": (
        [*SNAP, "diff", "--snapshot", str(KITE), "--candidate", "The flying toy."],
        1,
        True,
    ),
    "render-to-file": ([*RENDER, "--out-html", "{out}", "--no-screenshot"], 0, True),
    "capture-whole-demo": (
        [*CAPTURE, "--no-open", "--pause-seconds", "0", "--output-dir", "{out}.d"],
        0,
        True,
    ),
}

# Rows whose stdout was already the same before the fix. They pin that the fix
# leaves an ordinary stdout, and the file behind `--out`, alone.
CONTROLS = {
    "help",
    "validate-clean",
    "validate-bad-as-json",
    "stats",
    "run-text",
    "run-html-to-file",
    "diff-fail-verdict",
    "render-to-file",
    "capture-whole-demo",
}


def _argv(name: str, bad: Path, out: Path) -> list[str]:
    missing = bad.parent / "no-such-directory"
    fill = {"bad": str(bad), "out": str(out), "missing": str(missing)}
    return [part.format(**fill) for part in CASES[name][0]]


def _written(out: Path) -> dict[str, bytes]:
    """What a command left at its `--out` path (a file, or the capture script's directory)."""
    found: dict[str, bytes] = {}
    for path in (out, *sorted(Path(f"{out}.d").glob("*"))):
        if path.is_file():
            found[path.name] = path.read_bytes()
            path.unlink()
    return found


def test_the_controls_are_rows_of_the_table() -> None:
    assert set(CASES) > CONTROLS
    assert len(CASES) - len(CONTROLS) >= 6


@child_process
def test_the_child_really_starts_without_a_stderr() -> None:
    """The helper is what every row rests on: check it does what it says."""
    program = "import os, sys\nprint(sys.stderr is None)\nos.fstat(2)\n"
    with_stderr = _run([sys.executable, "-c", program])
    without = _run([sys.executable, "-c", program], closed=(2,))
    assert (with_stderr.stdout, with_stderr.returncode) == (b"False\n", 0)
    assert without.stdout == b"True\n"
    assert without.returncode == 1  # `os.fstat(2)` raised: the descriptor is closed


@child_process
@pytest.mark.parametrize("name", sorted(CASES))
def test_stdout_out_file_and_exit_code_are_the_same_with_no_stderr(
    name: str, bad_dir: Path, tmp_path: Path
) -> None:
    _, code, writes_stdout = CASES[name]
    out = tmp_path / "out.txt"
    argv = _argv(name, bad_dir, out)

    with_stderr = _run(argv)
    file_with_stderr = _written(out)
    without = _run(argv, closed=(2,))
    file_without = _written(out)

    assert with_stderr.returncode == code
    assert bool(with_stderr.stdout) is writes_stdout
    assert bool(file_with_stderr) is ("{out}" in " ".join(CASES[name][0]))
    assert without.returncode == code
    assert without.stdout == with_stderr.stdout
    assert file_without == file_with_stderr


@child_process
def test_the_rendered_report_ends_at_the_closing_tag() -> None:
    """The measured case: the status line followed `</html>` in the redirected file."""
    done = _run(CASES["render-to-stdout"][0], closed=(2,))
    assert done.returncode == 0
    assert done.stdout.rstrip().endswith(b"</html>")
    assert b"html wrote" not in done.stdout


@child_process
def test_validate_prints_only_its_totals_row_with_no_stderr(bad_dir: Path) -> None:
    done = _run([*SNAP, "validate", str(bad_dir)], closed=(2,))
    assert done.returncode == 1
    assert done.stdout.count(b"\n") == 1
    assert b"[parse]" not in done.stdout  # a finding line; it belongs to stderr


@child_process
def test_the_diagnostics_still_reach_a_stderr_that_exists(bad_dir: Path) -> None:
    """Control: the lines are dropped only when there is nowhere to send them."""
    findings = _run([*SNAP, "validate", str(bad_dir)], stderr=subprocess.PIPE)
    assert b"broken.snapshot.yaml [parse]" in findings.stderr
    usage = _run([*SNAP, "bogus"], stderr=subprocess.PIPE)
    assert usage.stderr.startswith(b"usage: prompt-snap")
    status = _run(CASES["render-to-stdout"][0], stderr=subprocess.PIPE)
    assert status.stderr.startswith(b"html wrote /dev/stdout")


# --- descriptor 2 is not handed to a file the command opens ---

DESCRIPTOR_PROGRAM = """
import json, os, sys, tempfile
from prompt_regression.io import standing_in_for_a_missing_stderr

seen = {}


def is_null_device(fd):
    try:
        return os.path.samestat(os.fstat(fd), os.stat(os.devnull))
    except OSError:
        return None  # closed


with standing_in_for_a_missing_stderr():
    with tempfile.TemporaryFile() as opened:
        seen["opened_on"] = opened.fileno()
    seen["during"] = is_null_device(2)
    seen["inheritable"] = os.get_inheritable(2)
    seen["stderr_during"] = type(sys.stderr).__name__
    with standing_in_for_a_missing_stderr():
        pass
    seen["after_inner"] = is_null_device(2)
    seen["stderr_after_inner"] = type(sys.stderr).__name__

seen["after"] = is_null_device(2)
seen["stderr_after"] = type(sys.stderr).__name__
seen["stdin_after"] = is_null_device(0)
print(json.dumps(seen))
"""


@child_process
def test_a_closed_descriptor_2_is_on_the_null_device_while_the_command_runs() -> None:
    done = _run([sys.executable, "-c", DESCRIPTOR_PROGRAM], closed=(2,))
    seen = json.loads(done.stdout)
    assert seen["opened_on"] != 2
    assert seen["during"] is True
    assert seen["inheritable"] is True  # a child process gets it, as it gets any stderr
    assert seen["stderr_during"] == "_DiscardingStream"
    # A second use inside the first takes nothing away...
    assert seen["after_inner"] is True
    assert seen["stderr_after_inner"] == "_DiscardingStream"
    # ...and both are put back, for a program that calls `main` in process.
    assert seen["after"] is None
    assert seen["stderr_after"] == "NoneType"


@child_process
def test_closed_descriptors_0_and_2_leave_0_closed_afterwards() -> None:
    """`os.open` returns 0 here, so the null device is moved to 2 and 0 is closed again."""
    done = _run([sys.executable, "-c", DESCRIPTOR_PROGRAM], closed=(0, 2))
    seen = json.loads(done.stdout)
    assert seen["during"] is True
    assert seen["opened_on"] == 0  # still the lowest free number, and not 2
    assert (seen["after"], seen["stdin_after"]) == (None, None)


@child_process
def test_an_open_descriptor_2_is_left_alone() -> None:
    """Control: a stderr that exists is not replaced by anything."""
    done = _run([sys.executable, "-c", DESCRIPTOR_PROGRAM])
    seen = json.loads(done.stdout)
    assert seen["stderr_during"] == seen["stderr_after"] == "TextIOWrapper"
    assert (seen["during"], seen["after"]) == (True, True)  # `_run` put it on the null device


REPOINTED_PROGRAM = """
import os, sys
from prompt_regression.io import standing_in_for_a_missing_stderr

with standing_in_for_a_missing_stderr():
    fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT, 0o600)
    os.dup2(fd, 2)
    os.close(fd)

print(os.path.samestat(os.fstat(2), os.stat(sys.argv[1])))
"""


@child_process
def test_a_descriptor_2_the_command_pointed_elsewhere_is_not_closed(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.log"
    done = _run([sys.executable, "-c", REPOINTED_PROGRAM, str(target)], closed=(2,))
    assert done.stdout == b"True\n"


RECORDING_PROGRAM = """
import json, os, sys
from prompt_regression.cli import main

on_descriptor_2 = []
real_open = os.open


def recording_open(path, *args, **kwargs):
    fd = real_open(path, *args, **kwargs)
    if fd == 2:
        on_descriptor_2.append(os.fspath(path))
    return fd


os.open = recording_open
code = main(sys.argv[1:])
print(json.dumps({"code": code, "on_descriptor_2": on_descriptor_2, "devnull": os.devnull}))
"""


@child_process
@pytest.mark.parametrize("command", ["validate", "run-html"])
def test_the_out_temp_file_is_not_opened_on_descriptor_2(command: str, tmp_path: Path) -> None:
    """Measured before the fix: `.out.html.<random>.tmp` was descriptor 2."""
    out = tmp_path / "out.html"
    if command == "validate":
        args, code = ["validate", str(EXAMPLES), "--out", str(out)], 0
    else:
        args, code = [*RUN, "--format", "html", "--out", str(out)], 1
    done = _run([sys.executable, "-c", RECORDING_PROGRAM, *args], closed=(2,))
    seen = json.loads(done.stdout.splitlines()[-1])
    assert seen["code"] == code
    assert seen["on_descriptor_2"] == [seen["devnull"]]
    assert out.read_bytes()


# --- in process: a caller of `main` whose `sys.stderr` is `None` ---


def test_main_in_process_keeps_an_error_line_off_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    code = cli.main(["validate", str(tmp_path / "no-such-directory")])
    assert sys.stderr is None  # the caller's own setting is put back
    monkeypatch.undo()
    assert code == 2
    assert capsys.readouterr().out == ""


def test_main_in_process_keeps_argparse_usage_off_stdout(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit) as raised:
        cli.main(["bogus"])
    assert sys.stderr is None
    monkeypatch.undo()
    assert raised.value.code == 2
    assert capsys.readouterr().out == ""


def test_main_in_process_still_prints_the_artifact(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], bad_dir: Path
) -> None:
    """The totals row is all that is left on stdout; the findings belong to stderr."""
    monkeypatch.setattr(sys, "stderr", None)
    code = cli.main(["validate", str(bad_dir)])
    monkeypatch.undo()
    out = capsys.readouterr().out
    assert code == 1
    assert out.count("\n") == 1
    assert "[parse]" not in out


def test_an_existing_stderr_is_left_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    mine = io.StringIO()
    monkeypatch.setattr(sys, "stderr", mine)
    with pr_io.standing_in_for_a_missing_stderr():
        assert sys.stderr is mine
        pr_io._eprint("to stderr")  # noqa: SLF001 - the funnel under test
    assert sys.stderr is mine
    assert mine.getvalue() == "to stderr\n"


def test_none_is_put_back_when_the_command_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    seen: list[object] = []

    def command() -> None:
        with pr_io.standing_in_for_a_missing_stderr():
            seen.append(sys.stderr)
            raise ValueError("a bug")

    with pytest.raises(ValueError, match="a bug"):
        command()
    assert seen != [None]
    assert sys.stderr is None


def test_every_entry_point_runs_inside_the_stand_in() -> None:
    """`cli.main` and each `main` under `scripts/`, found by walking the directory.

    A script added later with its own `main` and no stand-in fails here rather
    than rejoining the bug.
    """
    sources = [ROOT / "prompt_regression" / "cli.py", *sorted((ROOT / "scripts").glob("*.py"))]
    assert len(sources) >= 3
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text, source.name
        body = text.split("def main(", 1)[1].split("\ndef ", 1)[0]
        assert "with standing_in_for_a_missing_stderr():" in body, source.name
