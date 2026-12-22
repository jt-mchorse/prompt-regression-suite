"""The README's `--force-embedder` sentence is what the command does (#347).

The quickstart explains the `error` row for
`examples/snapshots/refund_window_v1.yml` and went on to say
"`--force-embedder` would silence it". It does not. The flag skips the
embedder-name guard (D-006), and the comparison then stops at the next guard,
because the fixture's stored vector has 8 dimensions and `HashEmbedder`
produces 128. The row stays `error` with the same exit code; only the note
changes.

Nothing ran the documented command with the flag, so the sentence was never
checked. `tests/test_embedder_mismatch_remedy.py` proves the flag switches the
name guard off, on a snapshot built with the *same* dimension, which is the
case where the flag works and not the fixture the README is talking about.

These tests run the README's own `run` command with `--force-embedder` added,
against the shipped examples, and compare the README paragraph with what comes
back: the verdict it names, the exit code it names, and the note it quotes.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
README = REPO_ROOT / "README.md"

KITE_ID = "creative-kite-poem-v1"
REFUND_ID = "refund-window-pro-v1"
REFUND_FILE = "examples/snapshots/refund_window_v1.yml"

RUN_ARGS = (
    "run",
    "--snapshots",
    "examples/snapshots",
    "--candidates",
    "examples/candidates.jsonl",
)
DIFF_ARGS = (
    "diff",
    "--snapshot",
    REFUND_FILE,
    "--candidate",
    "Refunds are now available for 30 days after purchase.",
)

NAME_GUARD = "snapshot was embedded with"
DIMENSION_GUARD = "candidate embedding has"


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "prompt_regression.cli", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _rows(proc: subprocess.CompletedProcess[str]) -> dict[str, dict]:
    return {row["snapshot_id"]: row for row in json.loads(proc.stdout)["rows"]}


def _forced_run() -> subprocess.CompletedProcess[str]:
    return _cli(*RUN_ARGS, "--force-embedder", "--format", "json")


def _forced_note() -> str:
    notes = _rows(_forced_run())[REFUND_ID]["notes"]
    assert len(notes) == 1, notes
    return notes[0]


def _force_paragraphs() -> list[str]:
    """The README paragraphs that say what `--force-embedder` does on the examples.

    Found by content rather than by line number: a paragraph that names the
    flag and sits in the "HTML report" section, where the example run and the
    explanation of its `error` row live. Whitespace is collapsed so a re-wrap
    of the paragraph is not a failure.
    """
    text = README.read_text(encoding="utf-8")
    start = text.index("\n## HTML report")
    end = text.index("\n## ", start + 1)
    return [
        " ".join(p.split())
        for p in re.split(r"\n\s*\n", text[start:end])
        if "`--force-embedder`" in p
    ]


def _the_force_paragraph() -> str:
    paragraphs = _force_paragraphs()
    assert len(paragraphs) == 1, (
        "expected exactly one paragraph under 'HTML report' describing "
        f"`--force-embedder`; found {len(paragraphs)}"
    )
    return paragraphs[0]


# --- what the command does (true before and after the README fix) -----------


def test_control_unforced_run_stops_at_the_name_guard() -> None:
    proc = _cli(*RUN_ARGS, "--format", "json")
    assert proc.returncode == 1, proc.stderr
    row = _rows(proc)[REFUND_ID]
    assert row["verdict"] == "error"
    assert row["notes"][0].startswith(NAME_GUARD)


def test_forced_run_keeps_the_error_row_and_the_exit_code() -> None:
    plain = _cli(*RUN_ARGS, "--format", "json")
    forced = _forced_run()
    assert forced.returncode == plain.returncode == 1, forced.stderr
    plain_rows, forced_rows = _rows(plain), _rows(forced)
    assert forced_rows[REFUND_ID]["verdict"] == plain_rows[REFUND_ID]["verdict"] == "error"
    assert forced_rows[REFUND_ID]["cosine"] is None
    # The other row is untouched by the flag: its names already match.
    assert forced_rows[KITE_ID] == plain_rows[KITE_ID]


def test_forced_run_changes_only_the_note_to_the_dimension_guard() -> None:
    note = _forced_note()
    assert note.startswith(DIMENSION_GUARD), note
    assert NAME_GUARD not in note
    assert "--force-embedder" not in note


def test_forced_text_run_prints_an_error_row_for_the_refund_snapshot() -> None:
    proc = _cli(*RUN_ARGS, "--force-embedder")
    assert proc.returncode == 1, proc.stderr
    refund_rows = [
        line for line in proc.stdout.splitlines() if line.rstrip().endswith("refund_window_v1.yml")
    ]
    assert len(refund_rows) == 1, proc.stdout
    assert refund_rows[0].split()[0] == "error"


def test_forced_diff_on_the_refund_snapshot_still_exits_2() -> None:
    plain = _cli(*DIFF_ARGS)
    forced = _cli(*DIFF_ARGS, "--force-embedder")
    assert plain.returncode == forced.returncode == 2
    assert plain.stderr.startswith(f"error: {NAME_GUARD}")
    assert forced.stderr.startswith(f"error: {DIMENSION_GUARD}")
    assert forced.stdout == ""


# --- what the README says about it ------------------------------------------


def test_readme_names_the_verdict_the_forced_run_reports() -> None:
    paragraph = _the_force_paragraph()
    stated = re.search(r"the row stays `(\w+)`", paragraph)
    assert stated is not None, (
        "the README paragraph on `--force-embedder` must say what verdict the "
        f"refund row has with the flag; paragraph: {paragraph!r}"
    )
    actual = _rows(_forced_run())[REFUND_ID]["verdict"]
    assert stated.group(1) == actual


def test_readme_names_the_exit_code_the_forced_run_returns() -> None:
    paragraph = _the_force_paragraph()
    stated = re.search(r"the exit code stays (\d+)", paragraph)
    assert stated is not None, (
        "the README paragraph on `--force-embedder` must say what the exit "
        f"code is with the flag; paragraph: {paragraph!r}"
    )
    assert int(stated.group(1)) == _forced_run().returncode


def test_readme_quotes_the_start_of_the_note_the_forced_run_prints() -> None:
    paragraph = _the_force_paragraph()
    quoted = [
        span for span in re.findall(r"`([^`]+)`", paragraph) if span.startswith(DIMENSION_GUARD)
    ]
    assert len(quoted) == 1, (
        "the README paragraph on `--force-embedder` must quote the note the "
        f"forced run prints for the refund row; code spans found: {quoted!r}"
    )
    note = _forced_note()
    assert note.startswith(quoted[0]), f"README quotes {quoted[0]!r}; the command prints {note!r}"
    # The quote carries both dimensions, so it is the measured mismatch and
    # not just the first three words of the message.
    assert re.search(r"has \d+ dims but snapshot \S+ stored \d+$", quoted[0]), quoted[0]


def test_readme_dimensions_are_the_ones_in_the_forced_note() -> None:
    paragraph = _the_force_paragraph()
    stated = re.search(
        r"stored vector has (\d+) dimensions where the `hash` embedder produces (\d+)", paragraph
    )
    assert stated is not None, paragraph
    printed = re.search(r"has (\d+) dims but snapshot \S+ stored (\d+)", _forced_note())
    assert printed is not None
    assert (stated.group(2), stated.group(1)) == (printed.group(1), printed.group(2))


def test_readme_does_not_say_the_flag_silences_the_row() -> None:
    # Derived from the run, not a fixed wording ban: while the forced row is
    # still `error`, no sentence in the section may say the flag silences it.
    assert _rows(_forced_run())[REFUND_ID]["verdict"] == "error"
    for paragraph in _force_paragraphs():
        assert not re.search(r"`--force-embedder` (would|will|does) silence", paragraph), paragraph
