#!/usr/bin/env python3
"""Deterministic capture orchestrator for the prompt-regression-suite 60-second demo.

Sequences the three demo flows from issue #15's spec under explicit
stage banners + configurable inter-stage pause, so a screen recorder
can re-capture and land on the same frames each time.

Stages:

- **STAGE 1 (auto, hermetic).** Calls `render_regression_demo.main()`
  in-process against a temp `--out-html`, so the recording shows the
  synthetic regression report being regenerated without clobbering the
  committed `docs/regression_demo.html`.
- **STAGE 2 (browser).** Opens the freshly-rendered HTML in the
  operator's default browser so the side-by-side diff + slot table
  appear in the recording.
- **STAGE 3 (auto, hermetic).** Subprocess `prompt-snap diff
  --snapshot examples/snapshots/creative_kite_v1.yml --candidate <text>
  --threshold 0.9` — demonstrates the CLI surface from #5 with the
  per-snapshot tolerance pattern from #6: the kite snapshot carries
  `tolerance: 0.75`, which overrides the run's `--threshold 0.9`, and the
  diff's notes line says so on screen. The candidate is a rewrite (cosine
  ~0.04), so it fails under the tolerance and would fail under any
  threshold; the flag is there to make the override visible, not to flip
  the verdict (#205). The kite snapshot is used (not the refund-window
  one) because it ships embedded with `hash-embedder-128d-ngram2`,
  matching the CLI's default `--embedder hash` and keeping STAGE 3
  hermetic — no `--force-embedder` override needed.

Usage:

    python scripts/capture_demo.py [--pause-seconds 2.0] [--no-open]
                                   [--output-dir docs/demo-artifacts]

Closes the AC3 row on #15. AC1 (committed GIF/MP4) and AC2 (README
embed) remain operator-only. Locked by `tests/test_capture_demo_smoke.py`,
same hermetic contract as `tests/test_render_regression_demo.py`.
"""

from __future__ import annotations

import argparse
import importlib
import io
import math
import subprocess
import sys
import time
import webbrowser
from contextlib import redirect_stdout
from pathlib import Path

from prompt_regression.io import _eprint, _print, standing_in_for_a_missing_stderr

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "docs" / "demo-artifacts"

STABLE_REGRESSION_HTML = "regression_demo.html"

# Snapshot used for the STAGE 3 CLI diff. The kite poem snapshot is
# the one embedded with `hash-embedder-128d-ngram2` (the same embedder
# the CLI's `--embedder hash` default reaches for) — picking that one
# keeps STAGE 3 fully hermetic, no `--force-embedder` override needed.
# The snapshot's `tolerance: 0.75` overrides `--threshold` (#6), so the
# threshold flips nothing here: the candidate is a rewrite that fails at
# any threshold. This comment used to say 0.9 flipped a `pass` to `fail`;
# without the flag the verdict was the same `fail` (#205).
STAGE3_SNAPSHOT_REL = "examples/snapshots/creative_kite_v1.yml"
STAGE3_CANDIDATE_TEXT = (
    "The flying toy moves through the sky over the sand. Children watch from below."
)
STAGE3_THRESHOLD = "0.9"

# Upper bound for `--pause-seconds` (#279). `time.sleep` overflows a finite
# value near 9.2e9 s ("timestamp out of range for platform time_t"), and the
# exact limit is platform-dependent, so bound well inside it: a pause longer
# than a day is never a meaningful cue point for a screen recording.
MAX_PAUSE_SECONDS = 86400.0


def _fail(message: str) -> int:
    """Print a clean `error:` line to stderr and return exit code 2.

    Same message shape as `cli._write_output` (#99/#111). This script is an
    entry point too, so it owes the same documented `0 / 1 / 2` contract the
    library CLI honors (#140).
    """
    _eprint(f"error: {message}")
    return 2


def _validate_pause_seconds(seconds: float) -> str | None:
    """Return an error message for an unusable `--pause-seconds`, else `None`.

    `type=float` is not validation, and both directions were live (#140):
    `inf` reached `time.sleep` and raised a raw `OverflowError` from `_pause` —
    i.e. after STAGE 1 had already regenerated the report — while `nan` and
    negatives were the quiet half, since `_pause` guards `if seconds > 0` and
    `nan > 0` is `False`. That exits 0 having paused nowhere, and the
    inter-stage pauses are the script's whole reason to exist. `bool` is
    excluded because `True` is an `int` worth `1.0`.

    Rejecting only `inf` left the finite half of the same crash: `1e10` passed
    the guard and raised the identical `OverflowError` from `_pause`, again
    after STAGE 1 (#279). Hence the `MAX_PAUSE_SECONDS` ceiling.
    """
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        return f"--pause-seconds must be a number; got {seconds!r}"
    if math.isnan(seconds) or math.isinf(seconds):
        return f"--pause-seconds must be finite; got {seconds!r}"
    if seconds < 0:
        return f"--pause-seconds must be >= 0; got {seconds!r}"
    if seconds > MAX_PAUSE_SECONDS:
        return f"--pause-seconds must be <= {MAX_PAUSE_SECONDS:g} (one day); got {seconds!r}"
    return None


def _banner(stage: int, title: str) -> str:
    line = "=" * 72
    return f"\n{line}\n  STAGE {stage}  {title}\n{line}\n"


def _pause(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def _import_render_demo_main():
    """Fresh-import `render_regression_demo` and return its `main` callable.

    Mirrors the path-bootstrapping pattern in
    `tests/test_render_regression_demo.py` (which adds `scripts/` to
    `sys.path` then imports `render_regression_demo` directly).
    """
    scripts_dir = REPO_ROOT / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    if "render_regression_demo" in sys.modules:
        del sys.modules["render_regression_demo"]
    mod = importlib.import_module("render_regression_demo")
    if not hasattr(mod, "main"):
        raise RuntimeError("scripts/render_regression_demo.py must expose a `main()` callable")
    return mod.main


def _run_render_demo_into(out_html: Path) -> tuple[int, str]:
    """Run the render script into `out_html`; return `(rc, stdout)`.

    This used to raise `RuntimeError` on a non-zero `rc`, with nothing catching
    it. That was harmless only because `render_regression_demo.main` never
    returned non-zero for a write failure — it let the `OSError` escape. Giving
    that script its exit-2 guard (#140) is exactly what would have *armed* this
    raise, converting a clean 2 into an uncaught `RuntimeError` traceback at
    exit 1 and discarding the code. Returning it lets `main` propagate it
    verbatim, so both scripts had to change together.
    """
    render_main = _import_render_demo_main()
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = render_main(["--out-html", str(out_html), "--no-screenshot"])
    return rc, buf.getvalue()


def _run_prompt_snap_diff_fail() -> tuple[int, str, str]:
    """Run `prompt-snap diff` via subprocess against a rewritten candidate,
    with a `--threshold` the snapshot's own tolerance overrides (#6, #205).

    Returns ``(returncode, stdout, stderr)``. Exit 1 with a `verdict: fail`
    line is the success path here: the CLI exits 1 on a failing diff, which
    is the visible demonstration the recording captures.

    Uses `python -m prompt_regression.cli` rather than the
    ``prompt-snap`` console script so this works on a fresh clone
    before the editable install has put the entry point on PATH —
    same posture as the CLI surface tests.
    """
    cmd = [
        sys.executable,
        "-m",
        "prompt_regression.cli",
        "diff",
        "--snapshot",
        str(REPO_ROOT / STAGE3_SNAPSHOT_REL),
        "--candidate",
        STAGE3_CANDIDATE_TEXT,
        "--threshold",
        STAGE3_THRESHOLD,
        "--format",
        "text",
    ]
    result = subprocess.run(  # noqa: S603 — invoked with sys.executable, no shell.
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout, result.stderr


def main(argv: list[str] | None = None) -> int:
    # Started with `2>&-` there is no stderr, and the `error:` and `[capture]`
    # abort lines and argparse's usage text were written to stdout (#351).
    with standing_in_for_a_missing_stderr():
        return _main(argv)


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic 60-second demo capture orchestrator for prompt-regression-suite."
    )
    parser.add_argument(
        "--pause-seconds",
        type=float,
        default=2.0,
        help=(
            "Pause between stages so the screen recorder has cue points. "
            "Default 2.0; set to 0 for CI and tests. "
            f"At most {MAX_PAUSE_SECONDS:g} (one day)."
        ),
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help=(
            "Skip launching the system browser on the rendered HTML. "
            "Required for CI/tests; default is to open the report so "
            "the recording captures the rendered side-by-side diff."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=(
            "Where the freshly-rendered HTML lands. Default: "
            "docs/demo-artifacts (gitignored). Avoids clobbering the "
            "committed docs/regression_demo.html."
        ),
    )
    args = parser.parse_args(argv)

    output_dir: Path = args.output_dir
    # Validate before anything runs: the pre-fix `inf` crash fired from
    # `_pause`, after STAGE 1 had already regenerated the report (#140).
    if (msg := _validate_pause_seconds(args.pause_seconds)) is not None:
        return _fail(msg)

    # Bare `mkdir` let an --output-dir that is a file raise FileExistsError,
    # and one under a file parent raise NotADirectoryError, as raw tracebacks.
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return _fail(f"failed to create output directory {output_dir}: {e}")

    # STAGE 1 — regenerate the regression report under a temp out path.
    _print(_banner(1, "Regenerate regression report (scripts/render_regression_demo.py)"))
    out_html = output_dir / STABLE_REGRESSION_HTML
    render_rc, render_stdout = _run_render_demo_into(out_html)
    _print(render_stdout, end="")
    if render_rc != 0:
        # Propagate the render script's own code verbatim — a write failure is
        # a 2 and must stay a 2. It has already printed its own `error:` line,
        # so don't restate the cause; just say which stage aborted (#140).
        _eprint(
            f"[capture] scripts/render_regression_demo.py exited {render_rc}; "
            "aborting demo capture."
        )
        return render_rc
    _print(f"[capture] HTML written to: {out_html}")
    _pause(args.pause_seconds)

    # STAGE 2 — browser open on the freshly-rendered HTML.
    _print(_banner(2, "Inspect the report in a browser"))
    _print(f"[capture] opening: {out_html}")
    if not args.no_open:
        # `Path.as_uri()` refuses a relative path with a ValueError, and the
        # usage block's own `--output-dir docs/demo-artifacts` is relative: the
        # run ended here in a traceback, the report written and STAGE 3 never
        # reached (#355). `resolve()` rather than `absolute()` because a browser
        # collapses `..` textually, which names a different file than the one
        # STAGE 1 wrote whenever the segment before it is a symlink.
        webbrowser.open(out_html.resolve().as_uri())
    _pause(args.pause_seconds)

    # STAGE 3 — prompt-snap diff with a tight threshold making it fail.
    _print(_banner(3, "prompt-snap diff: the snapshot's tolerance overrides --threshold 0.9"))
    rc, out, err = _run_prompt_snap_diff_fail()
    if out:
        # The same child, the same `subprocess` call, the same locale
        # handler as the `err` relay two lines below — whose comment is the
        # reason this one needed the funnel too (#163).
        _print(out, end="")
    if err:
        # A child's stderr, decoded by `subprocess` with the locale handler --
        # so it can carry a lone surrogate for exactly the same reason `sys.argv`
        # can. Passing it through the shared helper keeps this relay total (#160).
        _eprint(err.rstrip("\n"))
    # A failing verdict IS the demo point: exit 1 with its `verdict: fail`
    # line. Anything else -- exit 2 (a usage or I/O error), a traceback, a
    # pass -- is a stage that did not run. This used to accept every
    # non-negative code, so a missing snapshot (exit 2, no verdict) printed
    # "that's the demo" and the capture exited 0 (#205).
    if rc != 1 or not any(line.startswith("verdict: fail") for line in out.splitlines()):
        _eprint(
            f"[capture] STAGE 3 did not produce a failing verdict (prompt-snap diff exit {rc}); "
            "aborting."
        )
        return 1
    _print(f"[capture] prompt-snap exit code: {rc}  (a failing diff; that's the demo)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
