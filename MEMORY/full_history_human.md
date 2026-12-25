# Session History (human-readable)

Chronological log of work sessions. Most recent first below the divider.

---

## 2026-05-19 — Issue #17: snapshot lock README numeric/identifier defaults to source constants
**Duration:** ~28 min · **Branch:** `session/2026-05-19-1921-issue-17` · **PR:** [#18](https://github.com/jt-mchorse/prompt-regression-suite/pull/18) (ready)

- Added `tests/test_readme_defaults_snapshot.py` (4 tests) closing the orthogonal axis the existing demo-HTML + CLI tests don't cover: README claims that quote source constants (`threshold=0.85` ↔ `DEFAULT_THRESHOLD`, pip extras), the console-script name (`prompt-snap` ↔ pyproject `[project.scripts]`), and the "What this is" subcommand bullet (`prompt-snap run | update | diff` ↔ live argparse).
- Source is the truth — every failure message tells the operator to update the README to match the new live value. The threshold test asserts the README's two threshold mentions agree with each other *before* comparing to source (so a half-updated README fails loudly with a "pick one and align both anchors" message rather than silently picking one over the other). The subcommand-surface test discovers live names via `build_parser()._actions` choices rather than parsing `--help` text, so it's robust to argparse formatting changes.
- Tamper-verified 3 of 4 (`DEFAULT_THRESHOLD` 0.85→0.75, pyproject `prompt-snap → prompt-snap-renamed`, README dropping the `diff` subcommand) — each fires with the source symbol referenced in the failure message; revert restores green. Full suite 125/125 (was 121); ruff check + format clean.

**Why this work, this session:** Phase A repo selection ran with `priority:high` empty across the portfolio and the existing `priority:med`/`priority:low` issues either had open PRs against them or required screen capture (demo issues). Filing #17 + working it kept the portfolio's snapshot wave honest by closing the orthogonal source-constants gap — sister to the same pattern landed in llm-eval-harness (#22→#23) and llm-cost-optimizer (#20→#21) earlier in the same session.

**Open questions / blockers:** None.

**Next session:** Continues with whichever repo Phase A selection picks; remaining defaults-snapshot candidates in the portfolio are `agent-orchestration-platform` (model IDs, eval extras) and any repo that still quotes source constants in its README without a snapshot lock.

## 2026-05-19 — Issue #14: drop "Issue [#N] ships" framing + drift lock
**Duration:** ~25 min · **Branch:** `session/2026-05-19-issue-14`

- Rewrote "What this is" paragraph 2 from "Issue [#1] ships the schema and the loader/saver; issue [#2] adds the embedding-similarity..." to a six-bullet past-tense list covering every shipped issue (#1 schema, #2 similarity diff, #3 HTML report, #4 caught regression, #5 CLI, #10 per-snapshot tolerance).
- Demo section: replaced "A 60-second video pending; the static HTML demo is runnable today." with today's two-command path (`scripts/render_regression_demo.py` + opening the HTML) plus the captured-asset follow-up filed as #15.
- Extended `tests/test_regression_demo_snapshot.py` with three drift-lock tests (5 total): all six (#N) refs appear in "What this is", no `Issue [#N] ships|adds|documents` framing remains, Demo section names a follow-up + references the renderer script.

**Why this work, this session:** Sister to the portfolio-wide drift-lock pattern; prompt-regression-suite still carried the present-tense issue-N-ships framing.

**Open questions / blockers:** None.

**Next session:** Continues with Phase A; #15 is priority:low demo capture.

## 2026-05-14 — Issue #1: snapshot YAML schema + loader/saver
**Duration:** ~55 min · **Branch:** `session/2026-05-14-1408-issue-01`

- Shipped the v1 snapshot schema as four dataclasses (`Prompt`,
  `ResponseShape`, `CanonicalResponse`, `Snapshot`) with manual
  validation in `__post_init__` — no pydantic dep (D-002).
- Shipped `load_snapshot` / `save_snapshot` with YAML round-trip
  identity and a strict `schema_version` check on read.
- Committed `examples/snapshots/refund_window_v1.yml` as the working
  reference snapshot — issue #2's diff layer will use it as its
  day-one input.
- Real CI replaces the stub echos: `ruff` + `pytest --cov` matrix on
  py3.11 and py3.12. 29 tests pass locally with 95% coverage on the
  package.
- README "What this is" and "Quickstart" replaced with real content;
  `docs/schema.md` added.

**Why this work, this session:** Issue #1 is the foundation for #2/#3/#4
— every later layer reads the schema. The repo had been at bare
scaffolding since bootstrap (2026-05-10).

**Open questions / blockers:** None.

**Next session:** Issue #2 (semantic similarity diff with tunable
threshold). Inputs are now in place: load the sample snapshot, compute
cosine vs. a new response's embedding, enforce slot extraction.

## 2026-05-15 — Issue #2: Semantic similarity diff with tunable threshold
**Duration:** ~55 min · **Branch:** `session/2026-05-15-1659-issue-02`

- Shipped `prompt_regression/diff.py`: `diff_response()` end-to-end with two channels AND-ed into one verdict (D-004). Cosine channel + structured-slot extraction channel + optional semantic-category scoring. `DiffResult` carries each channel's raw signal so callers can see *which* one regressed.
- `Embedder` Protocol parallel to the rest of the portfolio (D-005); `HashEmbedder` reference for hermetic CI.
- `EmbedderModelMismatchError` refusal by default (D-006) with `force=True` escape hatch — silently re-embedded comparisons are the failure mode where the suite looks like it's working but the cosine numbers don't mean what the operator thinks.
- Slot extraction heuristics: integer/number with hint-anchored disambiguation, quoted-string preferred over keyword-fallback, boolean keyword detection with negative-pattern-first ordering. `type_unknown` reported for unrecognized types so callers can see we didn't try.
- 25 new hermetic tests (5 cosine/embedder + 7 slot extraction + 8 diff_response end-to-end + 2 model-mismatch refusal + 3 result-shape contract). Acceptance criteria from #2 all exercised: identical → 1.0, paraphrase → high pass, off-topic → fail, default threshold 0.85.
- Backfilled README "Diff layer (#2 · this PR)" section with snippets and the model-mismatch refusal rationale.

**Why this work, this session:** The diff layer is what makes the snapshot schema useful — without it the snapshots are just YAML files. Locking the `DiffResult` shape and the two-channel verdict logic now lets the HTML report (#3) and the real-regression demo (#4) consume a stable interface.

**Open questions / blockers:** None. Real-embedder integration is BYO via the Protocol; the operator picks Cohere/Voyage/sentence-transformers. The "real regression caught" screenshot is issue #4.

**Next session:** Issue #3 (HTML diff report) is the natural sibling — consumes `DiffResult` from this PR and renders it via jinja2 for PR review.

## 2026-05-16 — Issue #4 (and #3): HTML report layer + regression demo
**Duration:** ~35 min · **Branch:** `session/2026-05-16-0420-issue-4`

- Scope expansion (deliberate): #4 asks for an HTML diff screenshot, but the HTML report layer is #3 (priority:med, not yet shipped) — the two are tightly coupled. **This PR closes both.**
- `prompt_regression/html_report.py` renders a list of `(snapshot_id, DiffResult, candidate_text, baseline_text)` entries into a self-contained HTML page with embedded CSS, no JS, no external assets (D-007). Each entry gets an HTML anchor (`#snapshot-<id>`) so a CI artifact URL can deep-link to a specific failure. Failing sections render the semantic-category table, slot deltas (with per-status color), and the baseline + candidate responses side-by-side; passing sections collapse to a one-line note so the report stays scannable. Verdict colors mirror the diff layer's vocabulary.
- `scripts/render_regression_demo.py` builds the baseline snapshot in-process via `HashEmbedder.embed(_BASELINE_TEXT)`, runs `diff_response` against an `_UPGRADED_TEXT` that drops the eligibility-caveat slot and rephrases "14 days" as "two weeks", and writes the full report to `docs/regression_demo.html`. Verdict: `fail`, cosine `0.218`. Screenshot via Playwright or `wkhtmltoimage` if either is installed; honest fallback writes just the HTML when neither is available.
- D-008 frames the demo's honesty: the two response strings are synthetic and labeled as such in the snapshot's `notes` field and the README's section title. The path to a real captured regression is documented as "replace the two strings and re-run the same script" — keeps issue #4 shippable without fabricating cross-model claims, which is exactly what the portfolio's no-fabricated-benchmarks rule exists to prevent.
- 16 new tests: 13 in `tests/test_html_report.py` (verdict-class on each section, anchor slugification, summary stats, fail section renders categories/slots/responses, pass section collapses, warn section still renders details, HTML escaping for unsafe inputs, full-document shape, multi-entry distinct anchors + preserved order). 3 in `tests/test_render_regression_demo.py` (the synthetic regression actually fails the diff; the baseline still passes against itself; the eligibility-caveat slot specifically regresses; CLI writes to the requested path). Suite total: 70/70 pass; ruff lint+format clean.

**Why this work, this session:** With #2 (diff layer) shipped and #3 + #4 closing in this PR, prompt-regression-suite hits its v0.1 quality bar: README + architecture + quickstart that works on a fresh clone + a real demo of the suite catching a regression + MEMORY + MIT license. The remaining open work (#5/#6 if filed) is improvement-mode rather than v0.1.

**Open questions / blockers:** None. Real-LLM regression capture is documented as a two-string swap when an operator runs the script against a real API.

**Next session:** Either #5 (whatever lands as the next priority issue) or a fresh repo — prompt-regression-suite is at v0.1.

## 2026-05-16 — Issue #5: `prompt-snap` CLI (run / update / diff)
**Duration:** ~40 min · **Branch:** `session/2026-05-16-2001-issue-5`

- Shipped `prompt_regression/cli.py` plus a `prompt-snap` console script registered via `[project.scripts]` in `pyproject.toml`. Three subcommands, pure glue over existing types (`diff_response`, `load_snapshot`, `save_snapshot`, `HashEmbedder`); no new core decisions.
- `prompt-snap run` walks a directory of `*.snapshot.yaml` files recursively, loads candidates from a JSONL keyed by either the snapshot path relative to the snapshots dir or by `snapshot.id`, runs `diff_response` per pair, prints a per-snapshot status table (or JSON via `--format json`), and exits non-zero on any `fail` verdict. Snapshots without a candidate are surfaced as `skipped` and do not fail the run. `EmbedderModelMismatchError` becomes an `error` row that counts as a failure.
- `prompt-snap update` re-baselines one snapshot's canonical response (re-embeds via the configured embedder) and writes back via `save_snapshot`. **Requires `--force`** — without it exits 2 with a clear "refusing to update without --force (prevents accidental re-baselining of a failing snapshot)" message. New text via `--canonical` or `--canonical-stdin`; mixing both is rejected, an empty/whitespace value is rejected.
- `prompt-snap diff` is the ad-hoc single-snapshot version. Candidate from `--candidate` or stdin; output text or JSON; exits 1 on `fail`. Honors `--force-embedder` to skip the D-006 mismatch guard.
- `make_embedder("hash")` returns `HashEmbedder`; reserved names `voyage`/`openai`/`cohere` raise `NotImplementedError` with a clear "implement the Embedder protocol locally" message so misconfigured runs fail loud at startup instead of silently against a stale stub.
- 25 new hermetic tests in `tests/test_cli.py` covering embedder resolution, parser help across subcommands, `run` happy/fail/skip/JSON/missing-dir/empty-dir paths, `update` without-force/with-force/stdin/empty/both-sources-conflict, `diff` pass/fail/JSON/stdin. Full suite 95/95 pass; ruff clean.
- README "CLI: `prompt-snap` (#5 · this PR)" subsection with the three subcommands, sample output, and the candidates JSONL row shape.

**Why this work, this session:** #5 was the last open issue in this repo (low priority); closing it brings prompt-regression-suite from v0.1 to v0.1+CLI. Picking a new repo here also keeps the multi-issue session prompt's "spread across repos" intent honest after four PRs concentrated in `rag-production-kit`, `mcp-server-cookbook`, `llm-eval-harness`, and `llm-cost-optimizer`.

**Open questions / blockers:** None. Real-embedder backends (Voyage, OpenAI, Cohere) are intentionally reserved-but-not-wired; an operator implements the `Embedder` protocol locally and passes their own instance via the library API until those integrations land.

**Next session:** prompt-regression-suite has zero open issues. Loop to a different portfolio repo, or schedule operator follow-ups for Voyage/OpenAI/Cohere embedder integrations.

## 2026-05-18 — Issue #10: Per-snapshot tolerance override
**Duration:** ~30 min · **Branch:** `session/2026-05-18-1607-issue-10` · **PR:** [#11](https://github.com/jt-mchorse/prompt-regression-suite/pull/11) (ready)

- Added an optional `Snapshot.tolerance: float | None` field that pins the cosine threshold for a single snapshot, overriding the per-run `--threshold` flag. When unset, the per-run default applies — every existing fixture round-trips byte-stably.
- `diff_response` now resolves the effective threshold from the snapshot first, falling back to the kwarg; `DiffResult.threshold` carries the value actually applied so HTML reports and PR-comment surfaces never lie about which bar a verdict was computed against. A note is appended to `DiffResult.notes` whenever the snapshot's tolerance differs from the run-level threshold, so the audit trail is explicit.
- Shipped `examples/snapshots/creative_kite_v1.yml` with `tolerance: 0.75` and an explanatory `notes:` line as a worked example of when to lower the bar (creative-writing prompt + high-temperature sampler).

**Why this work, this session:** Every original `priority:high` issue is closed. The remaining cluster of operator pain is the "real suites mix tight extraction prompts with loose creative prompts" case where one global threshold is wrong for at least one cluster — and the schema already supports the field naturally via the D-002 dataclass pattern. Low-risk, high-leverage extension.

**Open questions / blockers:** None — PR ready for review.

**Next session:** Move to next zero-open-issue repo in build sequence (rag-production-kit per §8 dependency order).

## 2026-05-18 — Issue #12: snapshot test for `docs/regression_demo.html`
**Duration:** ~20 min · **Branch:** `session/2026-05-18-1927-issue-12`

- Added `tests/test_regression_demo_snapshot.py` (2 tests). The first runs `render_regression_demo.main(... --no-screenshot)` against a `tmp_path` and asserts byte equality with the committed `docs/regression_demo.html`. The second checks the synthetic-disclosure framing ("across model versions") survives — a light belt-and-braces test against a future refactor that drops the disclosure language.
- The existing `test_render_regression_demo.py` covered the diff math and the structural shape of the HTML, but didn't lock the committed file. A tweak to a constant or title would have passed every test while quietly desyncing the README's Demo link from the live script.
- Verified the failure path by tampering the title string in `scripts/render_regression_demo.py`; the snapshot fired with the regen hint visible. Restored the file.

**Why this work, this session:** Same hygiene pattern landed today in `llm-cost-optimizer` (lock the committed `docs/savings.{json,md}` and README table to bench output). The handoff §10 commits the portfolio to "no fabricated benchmarks" / "no fabricated demo"; snapshot tests are the enforcement mechanism for both.

**Open questions / blockers:** None — PR ready for review.

**Next session:** Continue the multi-issue loop; next build-sequence repo is `rag-production-kit`.

## 2026-05-19 — Issue #19: Public-surface snapshot test
**Duration:** ~20 min · **Branch:** `session/2026-05-19-2336-issue-19` · **PR:** [#20](https://github.com/jt-mchorse/prompt-regression-suite/pull/20) (ready, CI green, merging)

- Issue filed in-session as the third instance of the public-surface snapshot pattern in today's portfolio loop (after `llm-eval-harness` #25 and `llm-cost-optimizer` #23, both merged earlier). Same risk class: the README quotes three `from prompt_regression import …` library-use snippets but no test locked the shape, so a future submodule rename would silently drop names.
- Adapted the pattern for *relative* imports: `__init__.py` uses `from .diff import …` rather than absolute `from prompt_regression.diff import …`, so the AST walk filters on `ImportFrom.level >= 1` instead of a module-name prefix. Otherwise the same four axes: `__all__` round-trip, all-bound-non-none, README-regex auto-discovery + guard, one anchor per submodule (diff / html_report / io / schema).
- Tamper-verified 3-of-4. Full suite 135/135 (+10 new). Lint and format clean.

**Why this work, this session:** Three-strikes confirms the pattern. Going forward the snapshot can land in the remaining six Python repos (embedding-model-shootout, chunking-strategies-lab, vector-search-at-scale, python-async-llm-pipelines, rag-production-kit, mcp-server-cookbook's Python example) without further decision overhead — same four axes, swap the package name and the submodule anchors.

**Open questions / blockers:** None.

**Next session:** Loop to a fresh repo or wrap up the session.

## 2026-05-22 — Broaden `prompt-snap run` glob to find committed examples (#22)

**Duration:** ~25 min. **Issue:** [#22](https://github.com/jt-mchorse/prompt-regression-suite/issues/22). **PR:** TBD.

`prompt-snap run --snapshots ./examples/snapshots` exited 2 with `error: no *.snapshot.yaml files under ...` — but the directory the README quickstart sends a reader to contains two committed examples (`refund_window_v1.yml`, `creative_kite_v1.yml`). The CLI's `_SNAPSHOT_GLOB = "*.snapshot.yaml"` hard-coded one opinionated convention; the committed examples followed a different one. The README's Python API section uses the `.yml` files happily; the CLI section's example output uses `.snapshot.yaml`. Inconsistency between (a) what the README shows, (b) what's committed, and (c) what the CLI accepts.

The fix broadens `_SNAPSHOT_GLOBS` to a tuple of four patterns (`*.snapshot.yaml`, `*.snapshot.yml`, `*.yml`, `*.yaml`) — `_iter_snapshot_paths` rglob's each, dedupes via a seen-set, and sorts. The opinionated `*.snapshot.yaml` convention is still preferred for fresh projects (clearly distinguishes snapshot files from other yaml), but the bare extensions now just work for pre-existing conventions and for the committed examples. The zero-find error message now lists every glob the walker considered, so a pointed-at-the-wrong-dir caller can verify extension coverage without reading the source. Three new tests in `tests/test_cli.py` lock the surface: the walker finds both committed examples in `examples/snapshots/`, all four patterns are individually covered on a synthetic fixture, and `foo.snapshot.yaml` (which matches both `*.snapshot.yaml` and `*.yaml`) deduplicates to a single entry. The pre-existing `test_run_empty_snapshots_dir_exits_2` is tightened to assert every glob name appears in the error message.

Why prioritized: this is the sixth post-v0.1 drift fix today across the portfolio (after embedding-model-shootout #17, chunking-strategies-lab #19, vector-search-at-scale #19, python-async-llm-pipelines #21, agent-orchestration-platform #21). All six different shapes, same family — README/docs/contracts that drift from code behavior; promote to runtime + source locks so they can't drift again. Open questions / followups: none. The new globs cover both old and new naming conventions; operators choose.

## 2026-05-22 — Issue #24: architecture doc reflects all six shipped surfaces, not the snapshot-PR-only pre-shipping state

**Duration:** ~25 min. **Issue:** [#24](https://github.com/jt-mchorse/prompt-regression-suite/issues/24). **PR:** [#25](https://github.com/jt-mchorse/prompt-regression-suite/pull/25).

`docs/architecture.md` was committed alongside the snapshot-schema PR (issue #1) and never reframed when issues #2 (semantic similarity diff), #3 (HTML report), #4 (caught regression demo), #5 (CLI), and #10 (per-snapshot tolerance override) shipped. The mermaid diagram had four `:::pending` nodes (NewResp / Diff / Report / Reviewer) all describing surfaces that had been on disk and exercised by CI for months. The L17 section header said "Shipped (this PR — issue #1)" and a bottom-of-doc "Pending" section listed #2 / #3 / #4 as future work. The root README and the `docs/regression_demo.html` worked example were already correct (locked by `tests/test_readme_defaults_snapshot.py` and `tests/test_regression_demo_snapshot.py`); only `docs/architecture.md` lagged.

Rewrote the diagram so every node is `:::shipped`; the unused `classDef pending` is dropped. Each diagram node carries its origin issue annotation. Added per-layer sections for the snapshot schema (#1), the diff layer (#2 + #10 per-snapshot tolerance override), the HTML report (#3), and the CLI (#5). Added a "Cross-cutting surfaces" section listing the hygiene patterns (#12 HTML demo snapshot, #14 README pivot, #17 README defaults, #19 public surface, #22 CLI glob fix) — each is locked elsewhere but should still appear in the architecture doc as a reference for where the locks live. Replaced "Pending" with a "Where to look next" footer parallel to the rest of the portfolio.

Lock-against-drift: `tests/test_architecture_doc.py` is the fourth Python architecture-doc lock to land this session (after `embedding-model-shootout` PR #20, `vector-search-at-scale` PR #22, `llm-eval-harness` PR #30). Three invariants: path-token reachability with `<...>` / `{...}` / `*` placeholder skipping; closed-feature-issue coverage for `KNOWN_SHIPPED_ISSUES = (1, 2, 3, 4, 5, 10)` (hygiene-only #12 / #14 / #15 / #17 / #19 / #22 excluded, each locked elsewhere); banned phrases (`this pr`, `(unfiled)`, `to-be-filed`) absent. Three belt-and-braces hard-pin tests lock `BANNED_PHRASES`, `KNOWN_SHIPPED_ISSUES`, `RESOLVABLE_PREFIXES`. Tamper-verified three ways. Full suite 145/145 (was 138; +7 new). `ruff check . && ruff format --check .` clean.

Fifteenth post-v0.1 drift fix in the portfolio pattern, sixth architecture-doc lock in this session. The portfolio now has nine repos with an architecture-doc lock test. The remaining three repos with `docs/architecture.md` files (`rag-production-kit`, `agent-orchestration-platform`, `chunking-strategies-lab`, `python-async-llm-pipelines`, `llm-cost-optimizer`) are already in clean steady-state — verified earlier this session — and don't have drift to fix.

**Why this work, this session:** Loop iteration in a day session. Five architecture-doc fixes already landed today across other repos with the same shape; `prompt-regression-suite` was the last repo with verified drift. Issue #24 was filed mid-session as `priority:med` then closed in the same session per the session prompt's loop protocol.

**Open questions / blockers:** None — PR opened ready for review.

**Next session:** No remaining architecture-doc drift in the portfolio. Loop forward into another hygiene pattern or wrap session within the cap.

## 2026-05-23 — Architecture-doc active-decision-range axis + 7-decision backfill (#26)

**Duration:** ~18 min. **Issue:** [#26](https://github.com/jt-mchorse/prompt-regression-suite/issues/26). **PR:** [#27](https://github.com/jt-mchorse/prompt-regression-suite/pull/27).

Eighth of twelve repos to ship the active-decision-range upper-bound axis. `docs/architecture.md` had **zero** D-NNN citations before this PR — all 7 active non-baseline decisions were governing real shipped surfaces (dataclasses-not-pydantic, inline embedding in YAML, two-channel ANDed diff, Embedder Protocol, embedder model-name refusal, single-file no-JS HTML, honestly-labeled synthetic demo) but none were cited inline. Backfilled. Tamper-verified three axes.

**Why this work, this session:** Fourth issue in today's multi-issue loop. Pattern is rolling cleanly across the Python half of the portfolio — three of the four backfilled-on-first-run repos this session (vector-search-at-scale, prompt-regression-suite, plus partial backfill in llm-eval-harness) caught real omissions the first time the test ran.

**Open questions / blockers:** none — PR ready for review.

**Next session:** Apply same pattern to `agent-orchestration-platform` (last remaining arch-doc test lacking the D-axis).

## 2026-05-23 — 60-second demo capture script (#15, AC3 of 3)

**Duration:** ~25 min. **Issue:** [#15](https://github.com/jt-mchorse/prompt-regression-suite/issues/15). **PR:** [#28](https://github.com/jt-mchorse/prompt-regression-suite/pull/28).

Third issue in the day-session multi-issue loop, after [`llm-eval-harness#33`](https://github.com/jt-mchorse/llm-eval-harness/pull/33) and [`llm-cost-optimizer#29`](https://github.com/jt-mchorse/llm-cost-optimizer/pull/29). Three stages match the three sub-flows the issue specified:

- **STAGE 1 (auto, hermetic).** `scripts/capture_demo.py` calls `render_regression_demo.main(["--out-html", <tmp>, "--no-screenshot"])` in-process so the recording shows the synthetic regression report being regenerated under controllable conditions. The committed `docs/regression_demo.html` is **not** clobbered — a separate test (`test_capture_demo_does_not_clobber_committed_html`) asserts the committed file's bytes are unchanged after running.

- **STAGE 2 (browser).** `webbrowser.open()` on the fresh HTML so the rendered side-by-side diff + slot delta table appears in the operator's pre-positioned tab. `--no-open` suppresses for CI.

- **STAGE 3 (auto, hermetic).** Subprocess `python -m prompt_regression.cli diff --snapshot examples/snapshots/creative_kite_v1.yml --candidate <divergent-text> --threshold 0.9 --format text`. The **kite** snapshot is used (not refund-window) because it ships embedded with `hash-embedder-128d-ngram2`, matching the CLI's default `--embedder hash`. The refund-window snapshot was embedded with `text-embedding-3-small-truncated-8d`, which trips the D-006 embedder-model-vs-snapshot guard and demands a `--force-embedder` override — that would have made the stage non-hermetic-by-default. The kite-snapshot path keeps the recording reproducible with no override flags. The CLI exits **1** on the failing diff; the capture script treats that as the visible demo outcome.

`tests/test_capture_demo_smoke.py` adds three tests under the same hermetic contract as `tests/test_render_regression_demo.py`. Pass count: 151 → 154.

**Why this work, this session:** Third loop iteration. AC3 is the only Claude-actionable row across the seven `[demo]` issues in the portfolio; this PR moves issue #15 from 0/3 to 1/3 and gives the remaining two demo issues (rag-production-kit #25 and mcp-server-cookbook #16) a third worked example to mirror.

**Open questions / blockers:** AC1 + AC2 are operator-only (screen recorder + README embed). The PR is ready for review on AC3 standalone — issue #15 stays open until JT records.

**Next session:** Two remaining repos with AC3 still open — `rag-production-kit` #25 (build-sequence pos 4) and `mcp-server-cookbook` #16 (pos 10). Build-sequence picks rag-production-kit next.

## 2026-05-24 — Issue #29: `prompt-snap run --format html --out` for direct CI HTML artifacts

**Duration:** ~30 min. **Issue:** [#29](https://github.com/jt-mchorse/prompt-regression-suite/issues/29). **Branch:** `session/2026-05-24-0324-issue-29`.

`prompt-snap run` supported `--format text|json` only, even though `render_report()` was a public surface (#3) and the HTML report is the repo's headline deliverable. CI that wanted an HTML artifact had to detour through the Python API — reconstruct a `ReportEntry` list, call `render_report`, write to file — instead of running the CLI as one shell line.

Added `html` to `--format` and a generic `--out <path>` flag (which now works for every format, not just HTML). The HTML path reuses the library-level `render_report` directly, so the CLI is dispatch only. A guard refuses `--format html` without `--out` and exits 2 with a clear stderr message — mirrors the `update --force` loud-failure pattern; dumping a multi-KB HTML payload into a terminal is a UX bug we'd rather refuse than commit. Renamed `_print_text_table` to `_format_text_table` so it returns a string instead of printing — that lets the dispatch to stdout-vs-file be uniform across all three formats.

Skipped entries (no candidate supplied) don't have a `DiffResult` and are intentionally omitted from the HTML report; one of the five new tests pins that behavior. The other four cover the html-without-out error path, HTML written to a nested tmpdir asserting `<!doctype html>` + inline styles + per-snapshot anchors, and `--out` parity for text and json.

The README's HTML-report section gains a one-line CLI alternative directly under the existing Python snippet — the Python stays as the library entry point.

**Why this work, this session:** Third issue in the night-session multi-issue loop after `llm-eval-harness` #34 and `llm-cost-optimizer` #30. All three are surface-parity CLI fixes — same shape of work, different repos. The pattern surfaces by reading each repo's CLI source for "advertised in README but missing as a flag" gaps.

**Open questions / blockers:** none — PR ready for review.

**Next session:** Continue the loop to build-sequence #4 (`rag-production-kit`). Survey its CLI / scripts surface for similar gaps.

## 2026-05-24 — Issue #31: `diff` gains `--format html` and `--out` for parity with `run`

**Duration:** ~15 min. **Issue:** [#31](https://github.com/jt-mchorse/prompt-regression-suite/issues/31). **Branch:** `session/2026-05-24-1519-issue-31`.

`prompt-snap diff` had `--format text|json` and stdout-only output, while sibling `run` (post-#29) already supported `text|json|html` with a generic `--out PATH` and a loud-failure stance for `--format html` without `--out`. A user wanting a one-snapshot HTML report had to glue `render_report` together by hand or fabricate a one-row candidates JSONL to detour through `run`. This PR finishes the parity.

`_diff_command` refactored from inline `print()` calls to a string-builder + shared `--out`-or-stdout sink, mirroring `_run_command`. The HTML branch constructs a single-entry `ReportEntry` list and calls `render_report()` — the same call `_run_command` uses. The loud-failure guard for `--format html` without `--out` is the same stderr message shape #29 introduced for `run` (reused verbatim, not a new policy). Inline text rendering extracted into `_format_diff_text` so the sink decision lives in one place and the text shape is exercisable from tests without `capsys`.

New `tests/test_cli_diff_html.py` (5 tests): html-without-out exit-2 with stderr message; html `--out` happy path against a nested tmpdir (asserts doctype + snapshot anchor); text `--out` with stdout silent; json `--out` with parseable JSON body; stdout-only regression guard for the no-`--out` text path. Tail: 161 / 161 pass, ruff clean.

**Why this work, this session:** Second Phase B+C target of a 180-min day session, after `llm-eval-harness` #37 brought `list` in line on the `--out` axis. This is the same shape of fix but for a `--format html` axis on this repo. After both: every public CLI subcommand on `llm-eval-harness` and `prompt-regression-suite` accepts `--out` and the full set of advertised formats, with no surprise terminal dumps and no shell-redirect detours.

**Open questions / blockers:** none — PR ready for review.

**Next session:** Continue the day-session loop. Build-sequence position #5 (`embedding-model-shootout`), #6 (`chunking-strategies-lab`), or #10 (`mcp-server-cookbook`) are good next pick-ups. Survey their CLIs for the same parity shape; if nothing surfaces, drop to the per-script defaults-bug audit pattern that landed `llm-cost-optimizer` #31 this morning.

## 2026-05-24 — Issue #33: Snapshot.from_dict raises SnapshotValidationError for missing id
**Duration:** ~20 min · **Branch:** `session/2026-05-24-issue-33`

- `Snapshot.from_dict` at `schema.py:255` documents itself as raising `SnapshotValidationError` for any structural problem, and `load_snapshot` in `io.py` propagates that contract upward. The implementation wrapped only the nested-section constructors inside `try / except KeyError`; the top-level `data["id"]` read at line 276 sat outside. A snapshot YAML missing `id` surfaced as a raw `KeyError("id")`, breaking the docstring contract and any loader that catches only the canonical exception type.
- Hoisted `snapshot_id = data["id"]` inside the existing try block so the same `except KeyError as e: raise SnapshotValidationError(...)` arm catches the missing-id case with the same `Snapshot missing required section: 'id'` message shape. Inline comment documents why all required top-level reads must stay inside the try.
- Converted the missing-section test coverage into a `@pytest.mark.parametrize` lock over `("id", "prompt", "response_shape", "canonical")` — every required top-level key now provably surfaces the same exception type, and any future required field gets the same lock for free. The original `_missing_section` test stays as a focused regression pin on `canonical`.

**Why this work, this session:** Asymmetric existing coverage (only `canonical` tested for missing-top-level-key) hid the bug. Sister to today's `llm-cost-optimizer` #32 (`UncertaintyRouter` signal-name uniqueness) and `llm-eval-harness` #38 (`diff_runs` negative-threshold-drop). Three repos in a row in the same day-session, same family — "the public boundary's contract isn't enforced uniformly across all inputs."

**Open questions / blockers:** none — PR ready for review.

**Next session:** Continue the day-session loop. With three iterations behind, time check before picking the next. `rag-production-kit` (build sequence #4) is the next reasonable target.

## 2026-05-25 — Issue #35: diff_response validates warn_band upper bound at effective_threshold
**Duration:** ~25 min · **Branch:** `session/2026-05-24-issue-35`

- `diff_response` at `prompt_regression/diff.py:362-363` validated `warn_band` only as `>= 0`. The cosine warn-band logic at `:387` is `cosine_score >= max(0.0, effective_threshold - warn_band)` — so when `warn_band > effective_threshold`, the warn floor silently clamps to `0.0` and every sub-threshold cosine becomes `"warn"` indistinguishably. The fail/warn distinction on the cosine channel collapses without any signal. Same harm class as D-006's "suite looks fine but a class of regressions can no longer trip the verdict."
- Added an upper-bound guard immediately after the existing `warn_band < 0` check: `warn_band > effective_threshold` raises `ValueError("warn_band must be <= effective_threshold ({effective_threshold}); got {warn_band}")`. Inclusive at the boundary — `warn_band == effective_threshold` is accepted (warn floor exactly `0.0`, which is meaningful). The guard validates against the *effective* threshold (snapshot.tolerance override per #10), not the kwarg, so a tight-tolerance snapshot with a loose default `warn_band` fails loud rather than slipping by.
- Nine new tests in `tests/test_diff.py` under a `#35` comment header: parametrized rejection over `[0.51, 0.6, 0.9, 1.01, 5.0]` with `threshold=0.5`; parametrized acceptance over `[0.0, 0.25, 0.5]` (strict, mid, equal-to-threshold); one tolerance-override test that pins the "effective, not kwarg" semantics. Full suite 174/174 (was 165 after #33).

**Why this work, this session:** First Phase B+C target in the 360-min night session. Continues the contract-tightening sweep that landed across the portfolio on 2026-05-24 in PRs #35 (cost-optimizer), #37 (rag-kit), #41 (eval-harness), #28 (chunking-lab), #30 (emb-shootout), #28 (vector-search). Same harm shape (silent degeneracy from operator-supplied numeric input out of contract range), same fix shape (validate at construction/entry, loud error).

**Open questions / blockers:** none — PR ready for review.

**Next session:** Continue the loop. `agent-orchestration-platform` (build seq #9) and `mcp-server-cookbook` (build seq #10) are the natural next pickups — both have zero open issues and haven't been touched in the contract-tightening sweep yet.

## 2026-05-26 — Issue #37: HashEmbedder.ngram + CanonicalResponse.embedding finiteness extension
**Duration:** ~30 min · **Branch:** `session/2026-05-25-2100-issue-37`

- `HashEmbedder.__init__(ngram)` at `prompt_regression/diff.py:61` upgraded from sign-only `ngram < 1` to the portfolio positive-int contract (`not isinstance(int) or isinstance(bool) or <= 0`). Closes three silent failure modes — `ngram=True` silently bound and made `model_name="hash-embedder-128d-ngramTrue"` which tripped the D-006 model-name-mismatch refusal at diff time *far* from the construction bug; `ngram=1.5/2.0` silently bound, then `range(len - ngram + 1)` raised `TypeError` deep in `embed()`; `ngram=NaN/Inf` silently bound (NaN < 1 is False), surfaced as range() errors at embed time. New error shape `"ngram must be a positive integer; got {ngram!r}"` is uniform with the rag-production-kit #43 and embedding-model-shootout #36 sweeps.
- `CanonicalResponse.embedding` element loop at `prompt_regression/schema.py:178-183` extended with `math.isnan(v)` / `math.isinf(v)` rejection per element, kept *below* the existing `bool` / non-numeric reject so the upstream diagnostic shape stays stable. Index-bearing error `"CanonicalResponse.embedding[{i}] must be a finite number; got {v!r}"`. Closes the silent failure where a YAML snapshot with `embedding: [.nan, ...]` (which YAML parses as `math.nan`) loaded successfully, propagated NaN through `cosine()` (dot, na, nb all NaN), and surfaced as verdict `"fail"` with no diagnostic about the malformed source — same harm class as D-006.
- 33 new parametrize tests in `tests/test_deferred_validation_sweep.py`: HashEmbedder.ngram 15-value reject matrix plus 5-value acceptance plus default-ngram pin; CanonicalResponse.embedding parametrized over `(bad ∈ {NaN, +Inf, -Inf}) × (position ∈ {head, middle, tail})` plus index-in-error pin plus bool-precedes-finiteness pin plus a finiteness-NOT-non-negativity pin (negative components in a unit vector remain accepted). Full suite 174 → 207. Ruff clean.

**Why this work, this session:** Second Phase B+C target in the 360-min night session. Direct continuation of today's portfolio-wide validation sweep — Phase A rescued and merged four format-failing PRs (`rag-production-kit#43`, `embedding-model-shootout#36`, `llm-eval-harness#45`, `llm-eval-harness#47`) earlier in this session; the prompt-regression-suite gaps were the unexamined symmetric sites in this repo. Picked via build-sequence order (#3) among repos not yet targeted in this night's sweep.

**Open questions / blockers:** none — PR ready for review.

**Next session:** Continue the multi-issue loop. `chunking-strategies-lab` (build seq #6) and `vector-search-at-scale` (build seq #7) are the natural next pickups — both had only one PR earlier today and may have un-swept construction sites in the same shape.

## 2026-05-26 — Issue #39: Atomic snapshot saves and --out writes (the load-bearing repo for this arc)
**Duration:** ~30 min · **Branch:** `session/2026-05-26-1523-issue-39`

- `save_snapshot` is the load-bearing helper for the entire repo — round-trip identity (`load_snapshot(save_snapshot(s)) == s`) is the documented contract that the diff layer relies on. Pre-fix it used `p.open("w") + yaml.safe_dump(stream=f)`, which is non-atomic: SIGINT during a long-running `prompt-snap update --force` invocation (the very command meant to be safe to re-run) could leave the snapshot YAML zero-length or partial.
- Added `atomic_write_text(path, text)` to `prompt_regression/io.py` — natural home, since the module already owns snapshot file IO. Same shape as the helpers in `llm-eval-harness/eval_harness/cli.py` (#48) and `llm-cost-optimizer/scripts/_io.py` (#42), filed and merged earlier this session.
- `save_snapshot` now renders YAML to a string via `yaml.safe_dump(payload, None, ...)` (yaml returns a string when stream is None) and routes through the helper, preserving `sort_keys=False` / `default_flow_style=False` / `allow_unicode=True` flags. The three other call sites — `cli.py:246` (`prompt-snap run --out`), `cli.py:373` (`prompt-snap diff --out`), `scripts/render_regression_demo.py:183` (`docs/regression_demo.html`) — also route through it.
- 10 new tests in `tests/test_atomic_write.py`: six unit tests on the helper (happy path / parent-dir create / overwrite / `os.replace`-raises destination-absent / temp-cleanup-on-failure / overwrite-fails destination-unchanged) plus four integration tests. The load-bearing integration test is `test_save_snapshot_overwrite_failure_preserves_existing_snapshot`: save a snapshot, capture bytes, mutate the in-memory snapshot, simulate `os.replace` failure on second save, assert disk bytes are bitwise identical to the pre-failure save **and** `load_snapshot` still returns the original (not the mutated copy). The other three integration tests cover `save_snapshot` first-write failure (destination absent), `prompt-snap run --out` failure, and `prompt-snap diff --out` failure. Full suite 217 → 227. Lint + format green.

**Why this work, this session:** Third Phase B+C target in today's 180-min DAY session, third PR in the portfolio-wide atomicity arc. `llm-eval-harness#48` opened the arc; `llm-cost-optimizer#42` propagated the pattern to a second repo; this repo's load-bearing surface is the YAML snapshot itself, so the harm class lands at the most consequential layer of the repo (corruption breaks the round-trip-identity contract the entire diff layer rests on).

**Open questions / blockers:** none — PR ready for review.

**Next session:** `rag-production-kit` cost-telemetry rollup is the natural fourth — same pattern, fourth repo. Or pivot to a different harm class on a TypeScript repo. Three consecutive same-shape PRs in one session is plenty of compounding evidence that the helper shape is settled.

## 2026-05-26 — Issue #41: README decision-range upper-bound lock
**Duration:** ~7 min · **Branch:** `session/2026-05-26-2324-issue-41`

- Added `tests/test_readme_decision_range.py` with the active-decision-range upper-bound invariant.
- Bumped README's architecture-section to cite `D-002…D-008`.

**Why this work, this session:** Propagation 3 of 10 of the cross-portfolio drift class authored in chunking-strategies-lab.

**Open questions / blockers:** none.

**Next session:** Continue propagation to rag-production-kit (next per build sequence).

## 2026-05-27 — Issue #43: drop stale "· this PR" from four README section headers + banned-phrase lock
**Duration:** ~15 min · **Branch:** `session/2026-05-27-0321-issue-43`

- Four section headers in `README.md` still carried pre-shipping framing ("· this PR") for surface that's been shipped for weeks: `Diff layer (#2 · this PR)`, `HTML report (#3 · this PR)`, `Regression demo (#4 · this PR)`, `CLI: prompt-snap (#5 · this PR)`. Same drift class `docs/architecture.md` had at issue #24, which seeded that file's `BANNED_PHRASES` lock at `tests/test_architecture_doc.py:63`.
- Rewrote the four headers to steady-state form (drop the suffix).
- New lock: `tests/test_readme_banned_phrases.py` with `BANNED_PHRASES = ("this pr",)` — pytest-parametrized case-insensitive substring match against `README.md`, plus a hard-pin test asserting the tuple is exactly what got committed (prevents a future loose edit from silently weakening the guard). Mirrors the architecture-doc lock's tuple-pin shape but applies it to README rather than `docs/architecture.md`.
- Tuple intentionally minimal — only `"this pr"` because that's the only drift this README actually had; speculative additions would be premature.
- Verified: lock fires loudly on a synthetic reintroduction of one suffix (single failure with the assertion's "rewrite to steady-state form" message); restored README passes; full suite **221/221** pass.

**Why this work, this session:** Iteration 3 of an autonomous NIGHT session. Validation arc is saturated; per-repo doc-hygiene gaps are now where the high-ROI quick wins live.

**Open questions / blockers:** none — PR ready for review.

**Next session:** Loop continues across portfolio repos this NIGHT session.

## 2026-05-27 — Issue #45: CONTRIBUTING.md cadence-wording propagation
**Duration:** ~3 min · **PR:** #46

- Replaced pre-D-008 `~60-minute session cap` line with D-008 (180/360 min, multi-issue loop) and D-004 (Phase A PR auto-merge) wording, matching the bootstrap template post-portfolio-ops#3.

**Why this work, this session:** Iteration in the autonomous NIGHT session propagation arc for portfolio-ops#3.

**Open questions / blockers:** none.

**Next session:** continue portfolio propagation.

## 2026-06-01 — Issue #47: `prompt-snap stats` directory-wide summary
**Duration:** ~45 min · **Branch:** `session/2026-06-01-1533-issue-47`

- Added `prompt_regression/stats.py`: `collect_stats(directory) -> StatsReport` walks the same `*.yml` / `*.yaml` glob `prompt-snap run` uses, returns a frozen `StatsReport` with per-`prompt.model` / per-`canonical.embedding_model` / per-`schema_version` / per-`structured_slots`-count `HistogramEntry` tuples (descending by count, alphabetical tiebreak so the JSON is deterministic across Python builds), plus a `ToleranceDistribution` summary (count_default + count_explicit + count_always_pass + min/median/max over explicit values, `None` when no explicit tolerance is present so the dict shape is well-defined on directories that don't use the per-snapshot override).
- Wired `prompt-snap stats DIRECTORY [--json]` in `prompt_regression/cli.py`. Exit 0 / 2 matches the `run` / `diff` / `update` convention. `StatsError` carries the two failure modes (missing directory, empty directory) so the CLI can render a clear `error:` line on stderr and exit cleanly.
- Re-exported `StatsReport`, `StatsError`, `ToleranceDistribution`, `HistogramEntry`, `collect_stats`, `render_summary` from `prompt_regression/__init__.py` so external consumers can build their own surfaces without the CLI module dep.
- 11 new tests in `tests/test_stats.py` cover the committed-examples happy path, mixed-tolerance distribution math (synthetic directory: default + 0.7 + 1.0 → min=0.7 / max=1.0 / median=0.85 / always_pass=1), histogram descending-then-alphabetical ordering (model-a×2, model-b, model-c → [(a,2),(b,1),(c,1)]), missing- and empty-directory error paths, `to_dict` shape lock, `render_summary` surface, CLI text + json + missing-dir end-to-end, and a glob-parity lock between the stats walker and `prompt-snap run`'s globs.
- README CLI bullet (#5) extended; `docs/architecture.md` Layer 4 CLI block + cross-cutting surface section name the new shape. `test_architecture_doc.py::KNOWN_SHIPPED_ISSUES` + its hard-pin assertion both bumped to include 47. The `test_readme_defaults_snapshot.py` lock caught the README drift on first pytest run — validation arc is doing its job.

**Why this work, this session:** Third DAY-session iteration of 2026-06-01. Build sequence selected `prompt-regression-suite` next after `llm-cost-optimizer`. All 12 portfolio repos sit at zero open priority:high; the right pattern when there's no actionable backlog is the build-sequence "file a real feature issue per §2 spec" fallback. The CLI's `run/update/diff` covers per-snapshot regression signal but nothing surfaced aggregate population shape — useful for any team running a regression suite over dozens of snapshots before a model upgrade.

**Open questions / blockers:** none — pytest 256 pass, ruff clean, live CLI smoke (`prompt-snap stats examples/snapshots`) returns the expected 2-snapshot summary with the 0.75 explicit tolerance from `refund_window_v1.yml` visible in the tolerance line.

**Next session:** a natural follow-up would be `prompt-snap stats --since DAYS` so an operator can isolate snapshots created in the last week (the `created_at` field is already on every snapshot). Out of scope for #47; would be a clean follow-up.

## 2026-06-01 — Issue #49: `prompt-snap validate` subcommand
**Duration:** ~40 min · **Branch:** `session/2026-06-01-1926-issue-49`

- New module `prompt_regression/validate.py` with `validate_snapshots(directory) -> ValidationReport`. Walks every snapshot file under the dir (same globs the runner uses) in *collecting* mode and returns one `ValidationFinding` per malformed file plus one per duplicate-id collision. Finding codes `parse | schema_version | schema | duplicate_id | empty`. The `schema_version` code is split out from the general `schema` bucket so migration tooling can route on the code without parsing prose, and `duplicate_id` catches the silent key-collision that the runner's `_load_candidates` lookup would otherwise swallow.
- `prompt-snap validate <dir>` CLI subcommand wired into `cli.py`: per-finding stderr lines with the relative file path, a one-line totals row on stdout, `--json` toggle to emit `to_dict()`. Exit codes 0/1/2 (clean / findings / missing-dir-or-IO) matching `eval-harness validate` and `scripts/audit_phase_a.py` so CI consumers can chain validators uniformly.
- 17 new tests in `tests/test_validate.py`: glob parity lock (validator must see the same files the runner sees), happy path against `examples/snapshots/`, each finding code (non-mapping top-level YAML, decode error, schema_version mismatch, schema missing-required-field, duplicate_id with shadow-row exclusion locked, empty dir), missing-dir and file-not-dir both raising `FileNotFoundError`, `ValidationReport.to_dict` shape lock + frozen-instance check, CLI end-to-end across clean / fail / `--json` / missing-dir.
- README "What this is" CLI bullet (#5) extended to `prompt-snap run | update | diff | stats | validate` with an inline description of the use case (caught by the `test_readme_subcommand_bullet_matches_live_argparse` snapshot test on first pytest run — validation arc keeps catching drift). `docs/architecture.md` gains a CLI shape line and a Cross-cutting Surfaces entry pairing the validator with `stats` and `run`. `tests/test_architecture_doc.py::KNOWN_SHIPPED_ISSUES` extends to `(..., 47, 49)`.

**Why this work, this session:** Iteration 2 of today's DAY session. Iteration 1 closed llm-eval-harness#58 (`validate --calibration`). The natural Phase B follow-on in this repo is the same pattern: `prompt-snap run` aborts on the first bad snapshot inside its loop, `stats` silently swallows load errors, no dedicated pre-flight existed. Filing #49 and shipping it inside the day session keeps the validation arc landing across the portfolio.

**Open questions / blockers:** none — full pytest pass, ruff check + format clean, live CLI smoke against `examples/snapshots`, missing path, and `--json` all behave as expected.

**Next session:** the validator currently treats embedding vectors as opaque lists in the schema check. A future hardening could cross-check dimensionality consistency across the dir (e.g., flag a snapshot whose canonical vector has a different length than its siblings under the same embedder). Out of scope here; would be a clean follow-up if embedding-shape drift ever surfaces in practice.

## 2026-06-02 — Issue #51: explicit .to_dict() field contracts
**Duration:** ~30 min · **Branch:** `session/2026-06-02-0348-issue-51`

- Replaced `dataclasses.asdict`-based JSON shapes with explicit field-by-field `.to_dict()` methods on **seven** dataclasses across `diff.py` and `schema.py`:
  - `SlotDelta` (4-field), `SemanticCategoryScore` (2-field), `DiffResult` (8-field, nests `slot_deltas` / `semantic_category_scores`).
  - `Prompt` (6-field), `ResponseShape` (2-field), `CanonicalResponse` (3-field), `Snapshot` (8-field, nests `prompt` / `response_shape` / `canonical`).
- `cli.py` `_serialize_diff` collapses to `result.to_dict()` — the field-by-field contract now lives on `DiffResult` itself. Dropped the `asdict` import; no `dataclasses.asdict` reference remains in `diff.py`, `schema.py`, or `cli.py`.
- Shallow-copy safety: `extra` mapping in `Prompt`, embedding list in `CanonicalResponse`, lists/mappings in `ResponseShape` — all copied so caller mutation of the returned dict can't bleed back into the frozen dataclass. Three guard tests pin this.
- `Snapshot.to_dict` preserves the existing `None`-drop tidy-up for `notes`/`tolerance` so committed `snapshots/*.yaml` stay clean (no explicit `notes: null` lines on snapshots that don't use them). The round-trip identity test `Snapshot.from_dict(s.to_dict()) == s` is preserved.
- 21 new tests (10 in `test_diff.py`, 11 in `test_schema.py`) covering per-class field-set pins, nested-shape ownership, shallow-copy safety, and the CLI acceptance regression `cli._serialize_diff(result) == result.to_dict()`. Full suite 268/268 pass (was 258). Ruff check + format clean.
- `docs/architecture.md` Layer 2 section gains a paragraph citing #51 alongside the four sister-repo PRs in the same observability-parity arc. `KNOWN_SHIPPED_ISSUES` arch-doc pin extended from `(1,2,3,4,5,10,47,49)` to include `51`.

**Why this work, this session:** Iteration 5 of the night session loop. Audit of the recently-touched Python repos surfaced `prompt-regression-suite` as the only one in the observability-parity arc (closed across `python-async-llm-pipelines`, `rag-production-kit`, `llm-cost-optimizer` ×2, and `vector-search-at-scale` earlier tonight) with remaining `asdict` reliance — both in `cli.py`'s `_serialize_diff` and `schema.py`'s `Snapshot.to_dict`. Closing both saturates the Python side of the arc at five repos.

**Open questions / blockers:** none — ready for review.

**Next session:** Future iterations should pivot to either operator-blocked items (demo-capture issues, trending workflow secrets) or look for novel parity opportunities outside the observability-parity arc, which is now saturated across all Python JSON-emitting repos.

## 2026-06-17 — Issue #53: Workflow YAML-parseability lock
**Duration:** ~8 min · **Branch:** `session/2026-06-17-1921-issue-53`

Added `tests/test_workflows_yaml_parseable.py` (3 tests for `ci.yml`).
`pyyaml` is already a runtime dep, so no `pyproject.toml` change
needed.

**Why this work, this session:** Sixth hop of the `portfolio-ops#30`
propagation arc.

**Open questions / blockers:** none — PR #54 open.

**Next session:** continue propagation to the remaining 6 repos.

## 2026-06-17 — Issue #55: timeout-minutes guard for ci.yml
**Duration:** ~12 min · **Branch:** `session/2026-06-17-2326-issue-55`

- `timeout-minutes: 15` on each ci.yml job.
- `tests/test_workflows_timeout_minutes.py` — 10 new tests, same shape as the canonical lock.

**Why this work, this session:** third propagation of `llm-eval-harness#62` in the multi-issue day-session loop, after llm-cost-optimizer#58.

**Open questions / blockers:** none.

**Next session:** continue propagation across remaining 9 repos.

## 2026-06-18 — Issue #57: concurrency guard + lock test
**Duration:** ~9 min · **Branch:** `session/2026-06-18-1528-issue-57`

- Added top-level `concurrency:` to `ci.yml`.
- Copied lock test from llm-eval-harness; docstring origin updated.

**Why this work, this session:** sixth per-repo hop in the
concurrency-lock arc; first non-tier repo after the priority tier
completed 5/5 this session.

**Open questions / blockers:** none. Test count 278 → 285.

**Next session:** continue propagation to remaining 6 repos.

## 2026-06-19 — Issue #59: prompt-snap validate --out for sink-parity
**Duration:** ~22 min · **Branch:** `session/2026-06-19-0327-issue-59`

- Added `--out PATH` to `prompt-snap validate` so its output (human
  summary or `--json` payload) atomic-writes to disk instead of stdout.
  Third hop in the validate-CLI sink-parity propagation arc (after
  llm-eval-harness#66 and chunking-strategies-lab#45).
- `_validate_command` builds the rendered string once, then routes
  through `prompt_regression/io.atomic_write_text` when `--out` is set,
  else `print(rendered, end="")`. Findings continue to print to stderr
  in human-readable mode regardless of `--out`.
- 6 new tests; README unchanged.

**Why this work, this session:** sibling-of-#66 / sibling-of-#45 propagation.
After this PR, three of the four Python validate CLIs in the portfolio
share one shape; one more hop remains (embedding-model-shootout
`emb_shootout.validate.validate_corpus`).

**Open questions / blockers:** none. 285 → 291 pytest passes. PR #60
open and ready.

**Next session:** continue the arc into embedding-model-shootout to
close it out across all four repos.

## 2026-06-22 — Issue #61: CLI — preserve per-snapshot tolerance across update
**Duration:** ~20 min · **Branch:** `session/2026-06-22-1135-issue-61`

- Found during Phase A (Explore subagent over cli/schema/validate/io/html_report after I'd cleared diff.py and stats.py): `_update_command` rebuilt the `Snapshot` on re-baseline copying every field forward except `tolerance`. Since the field defaults to `None`, `prompt-snap update --force` silently reverted an author's tuned per-snapshot threshold (issue #10) to the per-run default, quietly changing the diff verdict on subsequent runs. Reproduced 0.75 → None.
- Fix: one line — `tolerance=snap.tolerance` in the rebuild, mirroring the existing `notes` preservation.
- 2 new tests (explicit tolerance preserved; None stays None). Verified the first fails pre-fix. Suite 291 → 293, ruff clean. PR #62 ready.

**Why this work, this session:** the repo had no open priority issues (saturated); this was a real, high-confidence data-loss bug in a user-facing CLI command, found by reading the update path. Higher value than a synthetic fill.

**Open questions / blockers:** none.

**Next session:** no specific lead — diff/stats/cli/schema are well-hardened, and the other Snapshot fields are all verified to be copied on update. If a future session needs work here, the HTML report escaping path and the validate module are the remaining surfaces to audit.

## 2026-06-23 — Issue #63: empty candidate silently skipped (missed regression)
**Duration:** ~20 min · **Branch:** `session/2026-06-23-0336-issue-63`

- Fixed a silent-regression-escape in `prompt-snap run`. The candidate lookup used `candidates.get(rel) or candidates.get(snap.id)`; an empty-string candidate (the model returned nothing — itself a severe regression) is falsy, so the `or` fell through and the snapshot was counted "skipped", the run exited 0, and CI went green on the exact failure the suite exists to catch. The loader already stored `""`, so the value was present — the `or`-chain discarded it.
- Switched to explicit key-membership (rel precedence preserved) so a present empty candidate is diffed to a `fail`. Added a `--format json` CLI test (verdict fail, exit 1). Red pre-fix, green post-fix. Suite 293 → 294, ruff clean.

**Why this work, this session:** found by the night session's Phase A dogfood wave; a real correctness/safety bug on the primary CI entry point, where the most severe regression was passing silently.

**Open questions / blockers:** none.

**Next session:** the sibling `or` in `_load_candidates`'s key resolution is safe (keys are non-empty by validation) and was left out of scope.

---
## 2026-06-23 — Issue #65: dimension-mismatched embedding crashed the whole run batch
**Duration:** ~25 min · **Branch:** `session/2026-06-23-0426-issue-65`

- Fixed a batch-abort bug. The D-006 embedder guard compares only the `embedding_model` string and is dimension-blind, so a snapshot whose model name matches but whose stored vector is a different length (older build, hand-edited YAML) reached `cosine()` and raised a raw `ValueError: vector length mismatch`. In `prompt-snap run` that escaped the per-snapshot loop and aborted the whole batch.
- Added a catchable `EmbeddingDimensionMismatchError` raised in `diff_response`, handled per-row in `run` and `diff` like the model-name case. Added diff + CLI tests. Behavioral red pre-fix, green post-fix. Suite 293 → 295, ruff clean.

**Why this work, this session:** found by a different-angle second pass in the night session's Phase A dogfood wave; a real correctness bug on the primary CI entry point where one bad snapshot took down the whole run.

**Open questions / blockers:** none.

**Process note:** I initially staged this on `main` and skipped filing the issue first — caught it before any push, reset `main` to origin, moved the work to a proper branch, filed #65, posted the plan, then recommitted. No push to `main` occurred.

**Next session:** none specific.

---
## 2026-06-24 — Issue #67: non-finite candidate embedding produced a nan cosine_score
**Duration:** ~30 min · **Branch:** `session/2026-06-24-0355-issue-67`

- `diff_response` enforced the stored snapshot embedding's finiteness (schema load) and the candidate's dimension (#65), but not the candidate's finiteness. A BYO embedder (Protocol: Cohere/OpenAI/custom) returning a NaN/±Inf component slipped through `cosine()` into a `nan` cosine_score — collapsing the verdict to a misleading `fail` and leaking `nan` into the HTML/JSON/PR-comment output.
- Added `NonFiniteEmbeddingError` + a candidate-finiteness guard after the dimension check, wired into the two run/diff except tuples so it lands as a per-row `error` and the batch continues. Symmetric to the stored-embedding guard.
- 5 new tests (parametrized NaN/±Inf at diff_response, finite-still-diffs, cli per-row-error). Red (guard disabled) / green. Suite 296 → 301, ruff clean.

**Why this work, this session:** prompt-regression-suite was the earliest non-tier repo in build sequence after the priority tier was exhausted this run; the diff/validate/cli paths were saturated, so a dogfood sweep surfaced the candidate-embedding finiteness asymmetry.

**Open questions / blockers:** none. Process: cut the branch + filed issue/plan before editing this time (corrected from the prior round). Two test gotchas worth remembering: HashEmbedder's model_name is `hash-embedder-128d-ngram2` (not `hash-v1`); and the red-check can't `git stash` just diff.py because the new error symbol is imported elsewhere — neutralize the guard block instead.

**Next session:** stats.py / html_report.py / io.py remain; the html_report `nan`/`inf` rendering is now unreachable from the diff path (guarded upstream) but a defensive `:.3f` formatter check is a small optional follow-up.

---
## 2026-06-24 — Issue #69: semantic-category cosine channel wasn't finiteness-guarded
**Duration:** ~25 min · **Branch:** `session/2026-06-24-1931-issue-69`

- #67 guarded the main `cosine_score` path, but `score_semantic_categories` re-embeds the candidate and each category label and called `cosine()` unguarded. A BYO embedder returning a non-finite component for a *category label* (candidate finite) slipped past the #67 guard, producing a `nan` `cosine_to_response` that leaked into the HTML/JSON/PR-comment output.
- Validated finiteness of the response and each category-label embedding in `score_semantic_categories`, raising the same catchable `NonFiniteEmbeddingError` the `run` batch records per-row. Extracted a shared `_first_non_finite` helper and refactored the #67 check onto it. 7 tests (red→green); existing #67 tests still green; full suite + ruff clean.

**Why this work, this session:** the 4th issue of a multi-issue DAY run; explicitly hinted at by the `llm-cost-optimizer` #88 commit comment ("the sibling prompt-regression-suite"). Completes a cross-repo cosine/embedding finiteness sweep alongside rag-production-kit (#82) and chunking-strategies-lab (#66) this run; all three cosine consumers in this repo are now covered (schema-stored #67-load, main candidate #67, semantic-category #69).

**Open questions / blockers:** none.

**Next session:** all cosine consumers here are now finiteness-guarded; the repo is healthy.

## 2026-06-25 — Issue #71: HTML report silently dropped error verdicts (failure masking)
**Duration:** ~40 min · **Branch:** `session/2026-06-25-0330-issue-71` · **PR:** #72

- The `run --format html` report — documented as the CI artifact operators read to see "which snapshots failed and why" — omitted **error verdicts** (embedder/snapshot model mismatch per D-006, dimension mismatch, non-finite embedding). The CLI counts these in `failed` and exits non-zero, and JSON/text include them, but the `run` except path appended only to `rows`, never to `entries`; HTML renders `render_report(entries)`, so erroring snapshots vanished and the summary `total` undercounted with no error stat. A failing run could read as "all pass" in the human-facing report. Reproduced e2e: exit 1 + JSON `failed: 1` but HTML `total: 1` with the bad snapshot absent.
- Added an `ErrorEntry(snapshot_id, message)` type (error rows have no `DiffResult`; a synthetic one would fabricate numbers), rendered as a red section; `_summarize` now counts `error` and includes it in `total`; the summary header gains an `error` stat shown only when non-zero (clean runs keep the original four-stat header). Wired the CLI error path to append an `ErrorEntry`. Regenerated `docs/regression_demo.html` for the 3 new CSS rules. Full suite 312 passed, ruff clean.

**Why this work, this session:** found via a NIGHT-session parallel dogfood sweep across eight repos — the only repo with a real, reproducible bug (the rest were clean; a chunking "whitespace drop" finding was a false positive, since semantic chunking is offset-recoverable, not exact-concat, by design). A failure-masking bug in a regression tool's primary artifact is high-value to close.

**Open questions / blockers:** none.

**Next session:** `skipped` (no-candidate) rows are still intentionally omitted from HTML (not a failure, exit 0) — if a future run wants them shown for completeness, that's a separate, lower-value follow-up.

---
## 2026-06-25 — Issue #73: reject a non-finite warn_band in diff_response
**Duration:** ~18 min · **Branch:** `session/2026-06-25-2338-issue-73`

- `warn_band` was validated only by sign checks (`warn_band < 0`, `warn_band > effective_threshold`). Both are `False` for `NaN`, so a non-finite `warn_band` slipped past both and reached the cosine warn floor `max(0.0, effective_threshold - warn_band)`, where `max(0.0, NaN)` collapses to `0.0` — demoting every failing cosine (down to a 0.0, off-topic answer) from "fail" to "warn", silently disabling the regression gate. Same fail/warn collapse the #35 guard prevents, reached through a value its `>` comparison can't catch; the sibling `threshold` range check already rejected NaN.
- Fix: a `math.isfinite(warn_band)` guard ahead of the sign checks (one consistent message for NaN/±Inf). Four tests (NaN/±Inf rejected + a pin on the fail→warn demotion). Red-green verified: without the guard the NaN case did not raise (verdict was "warn"). Suite 312 → 316, ruff clean. Continues the repo's finiteness sweep (#68/#69/#70).

**Why this work, this session:** third issue of a multi-issue DAY session. The priority-tier repos' real bugs were exhausted (llm-eval-harness #98, llm-cost-optimizer #93 shipped; the rag/chunking/nextjs leads were all design-choice false positives), so per the loop bias I rotated to a non-tier repo; a strict defensive-gap sweep surfaced the one float param in `diff_response` that NaN slips past.

**Open questions / blockers:** none.

**Next session:** `diff_response`'s float params are now all NaN-safe; future work here is more likely on verdict semantics or reporting than input validation.

## 2026-06-26 — Issue #75: load_snapshot accepts an unquoted-int schema_version
**Duration:** ~25 min · **Branch:** `session/2026-06-26-2033-issue-75`

- `load_snapshot` compared the YAML-parsed `schema_version` directly to the string `"1"`. YAML parses an unquoted `schema_version: 1` as the *int* `1`, so `1 != "1"` rejected the snapshot with a genuinely baffling message — *"schema_version is 1, this reader only supports '1'"* (the values look identical apart from the repr quotes). `save_snapshot` writes the quoted `'1'`, so generated snapshots round-trip fine, but the repo is built around hand-authored, PR-reviewable snapshots (D-003) plus a `validate` linter, and a human naturally omits the quotes. `validate` inherited the bug (it loads via `load_snapshot`).
- Fixed by comparing on the string form (`str(version) != SCHEMA_VERSION`) and normalizing to the canonical string before `from_dict` (whose strict `_require_str` would otherwise re-reject the int). A genuinely-different version (`"2"`, `2`, `"1.5"`) still rejects. 3 new tests (unquoted-int loads + round-trips, different-int still rejects, validate clean on unquoted-int). Suite 316 → 319, ruff clean.

**Why this work, this session:** first non-priority-tier repo of a multi-issue DAY run after the priority tier was largely worked; a Phase A code-read of the loader seam surfaced a real false-rejection on the repo's central hand-authored-snapshot workflow.

**Open questions / blockers:** none.

**Next session:** the loader now tolerates YAML's int/str scalar ambiguity for the version field; the schema dataclasses keep their strict in-memory `_require_str` contract (normalization stays at the IO seam).

## 2026-06-26 — Issue #77: array/object/null slots mislabeled "missing" instead of "type_unknown"
**Duration:** ~20 min · **Branch:** `session/2026-06-26-2356-issue-77`

- `diff_slots` gated the `type_unknown` status on `slot_type not in SLOT_TYPE_PYTHON`, but `SLOT_TYPE_PYTHON` lists `array`/`object`/`null`. Those types are schema-valid (`schema._ALLOWED_SLOT_TYPES`) yet have no extractor in `extract_slots`, so they passed the gate and fell through to the `missing` branch. Reproduced: each of array/object/null reports `missing` while the schema-*illegal* `"blob"` correctly reports `type_unknown` — the valid types got worse (false model-regression) treatment than an invalid one.
- Impact: `missing` is the red "the model failed to produce this slot" status across the HTML report, `diff --json`, and PR comments; any snapshot declaring an array/object/null slot failed every diff permanently regardless of the candidate, blaming the model for a tool limitation. Contradicts the `extract_slots` docstring contract.
- Fixed by adding `_EXTRACTABLE_SLOT_TYPES` (the types the extractor actually handles) and gating `type_unknown` on it, so array/object/null — and any unrecognized type — route to `type_unknown`. 4 regression tests; suite 319 → 323, ruff clean.

**Why this work, this session:** sixth issue of a multi-issue DAY run, the first non-tier repo after completing the priority-tier sweep. prompt-regression-suite had no open backlog, so I dogfooded with an Explore agent and filed #77 from a reproduced finding.

**Open questions / blockers:** a transient `gh` GraphQL 401 hit during issue creation; re-exporting `GH_TOKEN=$(gh auth token)` cleared it. Two runners-up remain unfiled — `count_always_pass` mislabels `tolerance==1.0` (the strictest setting) as always-pass, and the HashEmbedder degenerate single-token false-PASS (same class as llm-cost-optimizer#98).

**Next session:** consider the HashEmbedder degenerate false-PASS — it is a missed-regression (false PASS), the worst harm class for a regression tool.

## 2026-06-27 — Issue #79: slot extraction misread hyphenated tokens as negatives
**Duration:** ~20 min · **Branch:** `session/2026-06-27-0331-issue-79`

- `_INTEGER_RE = r"-?\b\d+\b"` / `_NUMBER_RE = r"-?\b\d+\.?\d*\b"` — the optional leading minus is followed by `\b`, but the boundary between a hyphen and a digit is *always* a `\b`. So a hyphenated token (`W-2`, `ABC-7`, `P-1`) had its hyphen consumed as a unary minus, extracting a spurious negative. That value passed the `isinstance(int)` check and was reported `ok` — and could **mask a real regression**: a model answer that dropped the number but mentioned a hyphenated code (`See section W-2`) yielded a passing integer slot instead of `missing`. Reproduced: `extract_slots("See section W-2 …", integer-slot)` → `{'refund_days': -2}`.
- Fixed with a `(?<![\w-])` lookbehind so `-` is only a sign when not glued to a preceding word char or hyphen. Hyphenated identifiers no longer yield negatives; genuine negatives (`-30`, `-2.5`) and `14-day` → 14 are preserved. Added 3 regression tests. Suite 323 → 326, ruff clean.

**Why this work, this session:** fourth issue of a multi-issue NIGHT run; a high-confidence, clean dogfood find with a one-liner repro and a regex-only fix.

**Open questions / blockers:** none.

**Next session:** numeric slot extraction is robust to hyphenated identifiers; broader numeric parsing (thousands separators, scientific notation) remains out of scope.

## 2026-06-27 — Issue #81: tolerance=1.0 mislabeled "always-pass" (it's the strictest gate)
**Duration:** ~20 min · **Branch:** `session/2026-06-27` (committed on main-tracking session branch via PR)

- The diff gate is `cosine >= tolerance`, so a higher tolerance is *stricter*; `tolerance=1.0` passes only an embedding-identical response. But `ToleranceDistribution.count_always_pass`, the `prompt-snap stats` summary token `always_pass=N`, the docstring, the README, and architecture.md all called `tolerance=1.0` "always-pass — useful for intentionally-drifting prompts" — the exact inverse. The operator-facing stats summary pointed operators at the suite's *strictest* snapshots as if they were the *laxest*.
- This is a labeling/semantics fix (the count is computed correctly). Renamed `count_always_pass` → `count_strictest` (field, `to_dict` key, summary token), corrected the docstring/README/architecture.md, updated the public-surface key-set test, and added a behavioral test pinning `tolerance=1.0` ⇒ identical passes / drift fails (constructed with empty structured_slots so the cosine channel drives the verdict). Suite 323 → 324, ruff clean.

**Why this work, this session:** fifteenth issue of a multi-issue NIGHT run; a second-pass dogfood of prompt-regression-suite surfaced this operator-facing label inversion.

**Open questions / blockers:** none.

**Next session:** the stats output now correctly labels strictest tolerances; the behavioral test guards the semantics.

## 2026-06-27 — Issue #83: type_unknown slots forced verdict=fail
**Duration:** ~25 min · **Branch:** `session/2026-06-27-1536-issue-83`

- Any snapshot declaring an `array`/`object`/`null` slot was permanently red: `SlotDelta.is_failure` was `status != "ok"`, counting `type_unknown` (the #77 status meaning "the tool has no extractor for this schema-valid type — didn't try") as a real failure. Since `diff_response` ANDs the slot channel into the verdict, every diff against such a slot returned `fail` even for a byte-identical, zero-drift response — #77's intent leaked at the verdict level.
- Fixed `is_failure` to `status not in ("ok", "type_unknown")` (`missing`/`type_mismatch` stay failures) and added regression tests: identical candidate with array/object/null slot now passes (parametrized), a genuinely missing extractable slot still fails. Negative-checked the fix is load-bearing.

**Why this work, this session:** third find of a multi-issue DAY run; surfaced by a second Phase A dogfood sweep over the 5 non-tier repos after the priority tier was exhausted.

**Open questions / blockers:** none.

**Next session:** the verdict now honors the type_unknown contract end-to-end; real extractors for array/object/null remain a deliberate non-goal (feature, not a fix).

## 2026-06-28 — Issue #85: low per-snapshot tolerance aborted the whole run batch
**Duration:** ~40 min · **Branch:** `session/2026-06-28-0319-issue-85`

- A snapshot with `tolerance < DEFAULT_WARN_BAND` (0.05) lowered the effective threshold under the default warn_band, firing the #35 guard even when the operator set no `--warn-band`. That guard raised a *bare* `ValueError`, which the `run` loop (catching only the three typed sibling guards) let escape and abort the whole batch — the failure mode the #65/#66/#69 batch-isolation guards exist to prevent.
- Fixed via **Option A (conservative)**: new typed `WarnBandThresholdError(ValueError)`, caught in the run loop so it lands as a per-row `error` verdict; `diff_response` still raises, preserving #35's fail-loud guard (D-006). Added 3 tests; full suite green, ruff check + format clean.
- **Decision-revisit posture:** problem (1), the batch abort, is an unambiguous robustness bug fixed here. Problem (2), the A-vs-B semantics (whether a low tolerance under default warn_band should raise at all vs clamp), is a genuine call **deferred to JT** — Option B silently narrows warn_band and brushes D-006. PR opened ready for review, not auto-merge. Same posture as the mcp-server-cookbook #54/#55 revisits this run.

**Why this work, this session:** the only remaining `priority:high` actionable issue in the portfolio; the conservative half (problem 1) closes cleanly while honoring the deliberate JT-facing semantics question.

**Open questions / blockers:** Option B (operator-friendly clamp) awaits a JT semantics decision.

**Next session:** —

## 2026-06-28 — Issue #87: HTML report showed a type_unknown slot as green/OK
**Duration:** ~20 min · **Branch:** `session/2026-06-28-1611-issue-87`

- `_render_slots` keyed the slot row's CSS class off `is_failure` (`"slot-ok" if not is_failure else f"slot-{status}"`). Issue #83 had redefined `is_failure` to return `False` for `type_unknown` (an unevaluable slot — the tool has no extractor for that schema-valid type — not a regression). So a `type_unknown` row got `class="slot-ok"` and was rendered **green**, while the dedicated amber `.slot-type_unknown` CSS rule sat dead. A slot the tool literally couldn't evaluate looked clean in the report. `html_report.py` predated #77/#83, so it was never updated for the new status — a report-layer regression riding on the diff-layer change.
- Fixed by driving the row class off `status` directly (`klass = f"slot-{html.escape(slot.status)}"`); every status already has a matching CSS rule, so each maps to its intended color and the `is_failure` branch is retired. No CSS change. Added a regression test that parses each slot row's class-to-status mapping (proven to fail pre-fix); suite 335 → 336, ruff clean.

**Why this work, this session:** fifth substantive issue of a multi-issue DAY run, and the third real dogfood find (after llm-eval-harness #114, chunking #84, emb-shootout #69) — a genuine report-correctness bug where the chart's color lies about a slot the tool couldn't evaluate.

**Open questions / blockers:** none.

**Next session:** continue the loop if time remains.

## 2026-06-28 — Issue #89: `diff` command crashed on a low-tolerance snapshot (WarnBandThresholdError uncaught)
**Duration:** ~15 min · **Branch:** `session/2026-06-28-1946-issue-89`

- The `diff` command's `except` tuple caught the embedder config errors but not `WarnBandThresholdError`, so a schema-valid snapshot whose per-snapshot `tolerance` is below the default warn band (0.05) escaped `diff_response` as a raw traceback (exit 1) — indistinguishable from a normal `fail` verdict for a CI consumer. The sibling `run` command was fixed for this exact case in #85; `diff` was the missed sibling. Reproduced firsthand before filing.
- Fixed by adding `WarnBandThresholdError` (already imported) to `diff`'s `except` tuple, so it lands as a clean `error: ...` + exit 2 like the command's other configuration errors. (Unlike `run`, which is a batch and treats it as a per-row error to keep processing; `diff` is single-snapshot, so a clean exit 2 is right.) Added a regression test mirroring the `run` low-tolerance test; suite 336 → 337 passed, ruff clean.

**Why this work, this session:** fifth substantive issue of a multi-issue DAY run. The 4 Python priority-tier repos were worked earlier this run (#116, #104, #96, #86); only the JS/demo nextjs work remained in the tier, so per the D-007 fall-through + D-008 fuller-utilization intent I dropped to the earliest non-tier Python repo in build sequence (prompt-regression-suite) and dogfooded it. One weaker finding deferred (out-of-range `--threshold` raw ValueError escaping both commands).

**Open questions / blockers:** none.

**Next session:** continue the loop if time remains.

## 2026-06-29 — Issue #91: docs said three CLI subcommands, but five ship
**Duration:** ~11 min · **Branch:** `session/2026-06-29-0353-cli-subcommand-count`

- `cli.py`'s module docstring and README:243 said the `prompt-snap` CLI has "three subcommands" (run/update/diff), but `build_parser()` registers five — `stats` (#47) and `validate` (#49) shipped with handlers and dedicated test files. The README feature bullet already listed all five and is test-locked; only the prose count drifted.
- Enumerated all five in the cli docstring + README prose and added the stats/validate bullets. Doc-only; the bullet-lock test still passes.

**Why this work, this session:** seventh issue of the night run, from a parallel doc-contract subagent sweep of the logic-clean repos I'd earlier cleared with a logic-bug lens — the doc-contract lens surfaced drift I'd missed.

**Open questions / blockers:** none.

**Next session:** the CLI subcommand count is now consistent across docstring, README prose, and the test-locked bullet.

## 2026-06-30 — Issue #93: `run` leaked a raw traceback (exit 1) on a missing/malformed `--candidates` file
**Duration:** ~20 min · **Branch:** `session/2026-06-30-1549-issue-93`

- `_run_command` translated a missing snapshots dir / no-snapshot-files to a clean `error:` + exit 2 (`cli.py:157-167`), but the very next line `candidates = _load_candidates(Path(args.candidates))` was unguarded. `_load_candidates` raises `FileNotFoundError` (missing file) and `ValueError` (malformed JSON / non-object row / missing fields / duplicate key / zero rows) — all escaped `main` as a raw traceback at exit 1, the "regressions found" code, breaking the documented `0/1/2` contract. Reproduced all three firsthand.
- Fixed by wrapping the call in `try/except (OSError, ValueError)` → `error: <msg>` + `return 2`, mirroring the adjacent snapshots-dir handling. +3 lock tests (missing/malformed/empty), confirmed failing pre-fix by reverting only the try/except. Suite 337 → 340, ruff clean.

**Why this work, this session:** fifth issue of a DAY multi-issue run, and the first **non-tier** repo — the priority tier was exhausted for actionable code work this run (eval-harness #126, cost-optimizer #114, rag #106, chunking #92 all shipped; nextjs operator-blocked), so per D-009 I rotated to `prompt-regression-suite` (next in build sequence). It had zero open issues, so dogfood-and-file: I cleared stats.py/io.py myself (both robust) while an Explore hunter scanned cli/diff/html_report/schema/validate, surfacing this exit-code gap plus a sibling (`_read_text_arg` `SystemExit(msg)` → exit 1, filed as **#94**).

**Open questions / blockers:** none — ready for review. #94 left for a future session (same-repo MEMORY-conflict avoidance). Also noted but not filed: `load_snapshot` inside the per-snapshot loop (`cli.py:187`) leaks on a corrupt snapshot YAML — a distinct per-row-vs-top-level design question.

**Next session:** continue the loop on another repo.

## 2026-06-30 — Issue #94: diff/update usage errors exited 1 instead of 2
**Duration:** ~15 min · **Branch:** `session/2026-06-30-1951-issue-94`

- `_read_text_arg` signaled usage errors (both `--canonical` and `--canonical-stdin` passed; text empty after stripping) with `raise SystemExit("error: …")`. A `SystemExit` with a *string* argument prints the string but exits with code **1** — the "regressions found" code — for what is a usage error. Used by both `diff` and `update`. Fixed by introducing a typed `_UsageError`; `_diff_command` and `_update_command` (both already return `int`) catch it, print the `error:` line to stderr, and `return 2`, honoring the `0/1/2` contract.
- +2 new diff lock tests (empty `--candidate` → exit 2; a valid-candidate over-rejection guard). Updated the two pre-existing update usage tests (`test_update_rejects_empty_canonical` / `_both_canonical_sources`) from the old `pytest.raises(SystemExit)` assertion to the new exit-2 contract (added `capsys`). Dropped two initially-added redundant update tests since the updated pre-existing pair already covers those paths. Suite 340 → 342, ruff clean.

**Why this work, this session:** sixth issue of a DAY multi-issue run and the second non-tier repo, after the priority tier's clean work was exhausted. Sibling of #93 (same dogfood sweep). This time I followed the order strictly — branch, then plan comment, then code (no code-before-plan slip).

**Open questions / blockers:** none — ready for review.

**Next session:** continue the loop.

## 2026-07-01 — Issue #97: cosine() overflow leaks nan into cosine_score (hole in the NonFiniteEmbeddingError guard)
**Duration:** ~25 min · **Branch:** `session/2026-07-01-1538-issue-97`

- `NonFiniteEmbeddingError` documents a guarantee: a corrupt BYO embedder must raise a catchable per-row error, never leak a `nan` `cosine_score` into the HTML/JSON/PR-comment output. The `_first_non_finite` guard (#67/#69) enforced that only for non-finite *input components* — but `cosine()` can produce `nan` from all-finite inputs: `sum(x*x)` overflows to `+inf` for out-of-range magnitudes, so `dot/(na*nb) = inf/inf = nan` (two identical `1e200` vectors score `nan` instead of `1.0`). That `nan` slipped the input guard and landed in `cosine_score`/`to_dict()` as a misleading `fail`. Reproduced firsthand both directly and end-to-end before fixing.
- Fixed with a symmetric output guard (`_finite_or_raise`) at both BYO-vector call sites (`diff_response` main score + `score_semantic_categories` per-category), raising the same catchable error. Fail-loud, matching the module's posture toward non-normalized/corrupt vectors. +4 tests (both overflow paths raise, direct cosine-nan root cause, finite over-rejection guard); suite 341 → 345, ruff + format clean. Filed `priority:low` — realism is low (needs ~1e153+ magnitude, which no L2-normalizing production embedder emits), but the threat model is identical to #67/#69 and the guard was demonstrably incomplete.

**Why this work, this session:** second issue of the DAY run. The portfolio is deeply saturated — a broad 4-repo parallel dogfood sweep (chunking, embedding-shootout, prompt-regression, python-async) returned NO_BUG on three after exhaustive fuzzing; only this cosine-overflow contract gap held up under firsthand repro.

**Open questions / blockers:** none — ready for review.

**Next session:** continue the loop; portfolio saturation is deep (this run: ~11 hunter/self reads across 7 repos, only 3 real bugs total — 2 in mcp postgres, 1 here).

## 2026-07-03 — Issue #99: prompt-snap run leaked a raw traceback (exit 1) on a malformed snapshot
**Duration:** ~25 min · **Branch:** `session/2026-07-03-1532-issue-99` · **PR:** #101

- `_run_command` loaded each snapshot with an unguarded `load_snapshot(path)`, and `main()` catches nothing, so a schema-invalid snapshot (`SnapshotValidationError`) or a YAML-syntax-broken one (`yaml.YAMLError`) escaped as a raw traceback and Python exited 1 — the "regressions found" code. Reproduced firsthand for both variants. This is the same class #93/#95 fixed for the sibling `--candidates` input on the same command.
- Fixed by wrapping the load in a try/except for `(OSError, SnapshotValidationError, yaml.YAMLError)`, printing a clean `error:` that names the file and points at `prompt-snap validate <dir>` (the collecting-mode command), and returning 2. `run` still aborts on the first bad file by design (validate is the pre-flight); the abort is just legible now. `SnapshotValidationError` subclasses `ValueError` but `yaml.YAMLError` does not, so both are named. +2 regression tests (confirmed failing pre-fix). Full pytest green; ruff check + format clean.

**Why this work, this session:** third issue of the DAY multi-issue loop. Portfolio saturated (zero open issues repo-wide), so I dogfooded `prompt-regression-suite` (stalest repo past the 36h floor). Two parallel Explore hunters: one hit a leading-decimal regex bug (filed #100, working next), one returned two borderline design findings I skipped. This #99 I found firsthand during a CLI review, not from an agent.

**Open questions / blockers:** none — ready for review. Sibling note: this PR and the upcoming #100 PR both append to these MEMORY files; whichever merges second needs a trivial serial rebase (documented pattern).

**Next in this session's loop:** fix #100 (leading-decimal extraction), same repo.

## 2026-07-03 — Issue #100: extract_slots dropped the fraction on a leading-decimal number
**Duration:** ~20 min · **Branch:** `session/2026-07-03-1536-issue-100` · **PR:** #102

- `_NUMBER_RE = -?\d+\.?\d*` required a digit *before* the decimal point, so on a leading-decimal number like `.05` the leading `.` failed to start a match but `\d+` then matched `05` — the extractor captured `5.0`, dropping the fraction. Rate/probability/discount "number" slots commonly use this notation, so `.05` silently recorded `5.0` and could mask a number-loss regression as `ok`. Reproduced firsthand (agent-surfaced finding, verified before fixing).
- Fixed by adding a leading-decimal alternative: `-?(?:\d+\.?\d*|\.\d+)`. `.5`→`0.5`, `.05`→`0.05`, `-.5`→`-0.5`, `$.05`→`0.05`. Every control preserved (`0.5`, `5`, `-2.5`, `3.14`) and the #79 hyphen guards intact (`14-day`→14, `W-2`→none). `_INTEGER_RE` unchanged. +6 regression tests. Full pytest green; ruff clean.

**Why this work, this session:** fourth issue of the DAY loop, second in this repo. One of two parallel dogfood hunters surfaced it; I verified firsthand before fixing per the saturation guidance.

**Open questions / blockers:** none — ready for review. Sibling note: PR #101 (#99) and #102 (#100) both append to these MEMORY files; whichever merges second needs a trivial serial rebase.

**Next in this session's loop:** priority-tier and this repo now worked; rotate to the next repo (ai-app-integration-tests / python-async-llm-pipelines are the remaining >36h repos).

## 2026-07-03 — Issue #103: symbol-resolution doc-lock (propagates portfolio-ops #55) (~25 min)

**What got done.** Added a fifth invariant to `tests/test_architecture_doc.py`: every `<submodule>.<symbol>` ref and multi-word CamelCase public type named in `docs/architecture.md` must resolve against the `prompt_regression` package, its submodules, or the Python builtins. That closes the drift class portfolio-ops #55 catalogued (a doc naming a nonexistent type passes CI). The doc names 8 real types — `CanonicalResponse`, `DiffResult`, `ResponseShape`, `SemanticCategoryScore`, `SlotDelta`, `StatsReport`, `ToleranceDistribution`, and `ValidationFinding` (which lives in the `validate` submodule, not re-exported at package level, so submodule coverage is load-bearing). Single-word capitalized tokens and bare snake_case are excluded to avoid prose/field-name false positives. Baked in an inverse-safety-net test (inject a drifted symbol, assert it's flagged) plus hard-pins for the skip-extension and subpackage sets. Suite +4 tests, ruff clean.

**Why prioritized.** Second worked issue of the DAY run, continuing the #55 propagation after chunking-strategies-lab #104. With all priority-tier repos now carrying the symbol lock and no other actionable unblocked tier work, selection rotated to non-tier repos by build sequence; prompt-regression-suite (build-seq #3) is the earliest among the remaining gap repos.

**Open questions / blockers.** None — ready for review.

**Next in this session's loop:** continue #55 propagation to vector-search-at-scale and python-async-llm-pipelines, one small PR each.

## 2026-07-04 — Issue #105: warn_band == effective_threshold collapses the fail/warn gate
**Duration:** ~30 min · **Branch:** `session/2026-07-04-1922-issue-105` · **PR:** #106

- `diff_response`'s guard (`diff.py:562`) used `warn_band > effective_threshold`, but the collapse it exists to prevent also happens at the exact boundary `warn_band == effective_threshold`: the warn floor `max(0.0, thr - wb)` is already `0.0` there, so `cosine_warn = cosine >= 0.0` is true for every sub-threshold cosine down to maximum drift (0.0). Every regression is demoted `fail` → `warn`, and since `run`/`diff` count only `fail`, a total regression exits 0 and passes CI green — the exact silent degradation the #35 guard was meant to stop. Reachable with no `--warn-band` flag: a snapshot `tolerance == DEFAULT_WARN_BAND` (0.05) hits `warn_band == effective_threshold`. Reproduced live on `main` before fixing.
- Changed the guard to `>=` (the floor is only safe when strictly positive) and the message to `"must be < effective_threshold"`; also fixed the inverted `DEFAULT_WARN_BAND` inline comment (band is `[thr - wb, thr)`, not `[thr, thr + wb)`). An existing test was pinning the bug — it asserted `warn_band == threshold` is *accepted* — so I moved that boundary value to the reject set and added two regression tests (the kwargs boundary and the no-flag `tolerance == DEFAULT_WARN_BAND` reachability). 356 → 359 passing, ruff clean.

**Why this work, this session:** Portfolio is deeply saturated — zero `priority:high`, the two `priority:med` are JT-blocked decision-revisits. Priority-tier dogfood hunts came up empty (llm-eval-harness, llm-cost-optimizer, rag-production-kit + nextjs manual), so I rotated to a non-tier hunt round; of 4 non-tier repos (vector-search, python-async, embedding-shootout, prompt-regression-suite), only this one had a real, reproducible correctness bug.

**Open questions / blockers:** none — ready for review.

**Next in this session's loop:** non-tier round exhausted (3 clean, 1 fixed); portfolio-ops #55 verified and closed earlier this run. Wind down toward the DAY cap.

## 2026-07-05 — Issue #107: colliding snapshot ids emit duplicate HTML `id` anchors
**Duration:** ~30 min · **Branch:** `session/2026-07-05-1521-issue-107` · **PR:** #108

- The HTML report anchors each section as `#snapshot-<id>` (module docstring, line 9) so a CI artifact can deep-link to a specific snapshot. `_safe_anchor` lowercases and collapses every non-alphanumeric run to one `-`, so distinct snapshot ids differing only in case or separator style — `"My Test"`, `"my-test"`, `"my_test"` — all slugified to `snapshot-my-test`. `render_report` then emitted three `<section>`s with the same `id=`: invalid HTML, and every colliding deep-link jumped to the *first* matching section, silently defeating the per-snapshot anchoring the report exists for. Reproduced firsthand on `main` before filing.
- Fixed by assigning anchors once across all entries with GitHub-style disambiguation (`-1`, `-2` on collision), looping against the set of already-assigned anchors so a synthesized suffix can't clash with a snapshot literally named `foo-1`. `_render_entry`/`_render_error_entry` now take the pre-assigned anchor; `_safe_anchor`'s single-name behavior and the public `render_report` signature are unchanged. Added two lock tests (colliding-ids uniqueness + suffix-vs-literal-id). 359 → 361 passing, ruff clean.

**Why this work, this session:** Portfolio is deeply saturated — Phase A found no mergeable PRs (drafts are display-blocked demo captures + JT-gated lco#124), a clean six-fingerprint audit, and eight dogfood hunts across two waves (metric math, escaping/GFM, stats, MCP servers, async concurrency, RRF/citation, retry/approval) all came up empty on Python 3.14-green suites. The one real bug was a lead the prompt-regression hunter under-rated as a "defensible design choice"; duplicate HTML ids are objectively invalid, so I reproduced it firsthand and fixed it.

**Open questions / blockers:** none — ready for review.

**Next in this session's loop:** correctness surface is saturated; remaining open issues are JT-gated decision-revisits (#71 vsas, #97 lco) and display-blocked demo captures. Continue toward the DAY cap only if a further real, reproducible finding surfaces.

## 2026-07-06 — Diff-layer README quickstart crashed (issue #109, ~30 min)

A Phase-A dogfood run-the-shipped-example hunt found the README's Diff-layer quickstart crashes on a fresh clone: it paired a bare `HashEmbedder()` (128-dim) with `refund_window_v1.yml`, which is OpenAI-embedded (8-dim). The snippet failed the D-006 model-name guard, and even `force=True` hit a dimension-mismatch error (128 vs 8) — HashEmbedder can never diff that snapshot. Reproduced firsthand, deterministic.

`refund_window_v1.yml` is the test-locked schema reference (a test asserts its OpenAI model name), so I left it untouched and pointed the example at `creative_kite_v1.yml` — the shipped snapshot that IS HashEmbedder-embedded — with a high-overlap candidate, so it now runs hermetically and returns `pass`. Added a lock test that extracts the snapshot + candidate from the README and runs the example, asserting no crash. Respects D-006 (matching snapshot, not a force override). PR #110, ready.

**Why prioritized:** static issue queue still exhausted; work came from the run-the-shipped-example lens, which yielded two real hits this run (this + llm-eval-harness #144). Encoding, numeric-boundary, and nextjs stream-parse hunts all came up empty, reconfirming saturation on those axes.

## 2026-07-09 — Issue #111: diff/update leak raw traceback on a malformed snapshot
**Duration:** ~20 min · **Branch:** `session/2026-07-09-1604-issue-111` · **PR:** #112

- #99 guarded `_run_command`'s `load_snapshot` (clean `error:` + exit 2), but the sibling `diff`/`update` commands read the snapshot through the same seam unguarded, so a malformed / missing / YAML-broken snapshot escaped as a raw traceback at exit 1. Both commands already honored exit 2 for their other inputs, so the omission was an incomplete port of #99.
- Wrapped `load_snapshot` in both commands in the same `(OSError, SnapshotValidationError, yaml.YAMLError)` → exit-2 guard. 4 regression tests, all failing pre-fix. Full suite 366 pass, ruff clean.

**Why this work, this session:** found via the sibling-branch-incomplete-fix meta-lens — the sixth hit of this run via that lens; reproduced firsthand via the shipped CLI before fixing.

**Open questions / blockers:** none — ready for review.

**Next session:** the exit-2 snapshot-load contract is now uniform across `run`/`diff`/`update`. The `stats`/`validate` subcommands have their own load handling.

## 2026-07-09 (PM) — Issue #113: CLI write-seam exit-code contract (#99/#111 sibling)
**Duration:** ~25 min · **Branch:** `session/2026-07-09-1933-issue-writeseam` · **PR:** #114

**What got done.** The CLI documents a `0 = clean / 1 = regressions|findings / 2 = I/O or usage error` exit contract. #99/#111 translated read/load I/O errors to a clean `error:` line + exit 2 for every subcommand — but the write seam was left bare. `run/diff/validate --out` called `atomic_write_text` directly and `update` called `save_snapshot` directly, so an unwritable destination (a directory, read-only path, unwritable parent) escaped as a raw `OSError` traceback at exit 1. Added a `_write_output` helper translating `OSError` → `error:` + exit 2, routed the three `--out` sites through it, and wrapped `update`'s `save_snapshot` in the same guard. Migrated the two CLI atomicity tests from `pytest.raises(OSError)` (which pinned the propagation mechanism) to `assert rc == 2` + destination-absent — both invariants hold; the two `save_snapshot` *unit* tests correctly still raise (helper layer, not CLI). Added `validate --out` + `update` exit-2 regression tests. Full suite 368 pass, ruff clean.

**Why prioritized.** Found via the exit-code-contract lens — the same class as this run's ems#87 and leh#158, applied to a third repo. Reproduced firsthand on `validate` before filing.

**Open questions / blockers.** None — ready for review.

**Next session:** prs CLI exit-code contract is now complete on both axes (#99/#111 read, #113 write). Don't re-sweep this class in prs.

## 2026-07-10 — Issue #115: prompt-snap stats exit-2 loader parity (~25 min, night)

**What got done.** `prompt-snap stats` was the last snapshot loader-walk that leaked a raw traceback at exit 1 on a malformed snapshot. `_stats_command` only caught `StatsError`; `collect_stats` → `load_snapshot` can raise `SnapshotValidationError` / `yaml.YAMLError` / `OSError`, none of which were caught — while the `run` (#99), `diff`/`update` (#111), and `--out` (#113) seams all translate the same failures to a clean `error:` + exit 2. The stale docstrings justified the bare propagation with "same loud failure `run` would surface" — true when stats shipped (2026-06-01), but #99 (2026-07-03) changed `run` to exit 2 with a validate hint. Verified firsthand: schema-invalid and YAML-syntax-error snapshots both leaked tracebacks at exit 1.

Guarded the `load_snapshot` loop in `collect_stats` to raise `StatsError` (already mapped to exit 2 by `_stats_command`) naming the offending file + the `validate` hint the `run` seam gives, and refreshed both stale docstrings. Added library- and CLI-level tests locking the exit-2/no-traceback contract for both failure modes; all fail pre-fix. Full suite + ruff green.

**Why prioritized.** Static priority:high queue globally exhausted; found via the sibling-incomplete-fix meta-lens. The prs exit-2 loader contract is now complete across all five subcommands.

**Open questions / blockers.** None — PR ready for review.

## 2026-07-10 — Issue #117: exit-2 translation for a bad --embedder (~22 min, night)

**What got done.** `make_embedder(args.embedder)` was called bare (outside any try/except) at all three command entry points (`_run_command`, `_update_command`, `_diff_command`). A reserved-but-unwired name (`voyage`/`openai`/`cohere` → `NotImplementedError`) or an unknown name (→ `ValueError`) escaped `main` as a raw traceback at exit 1 (the "regressions found" code) instead of the documented `error:` + exit 2 operator-input contract that every other input to this CLI honors (#93/#94/#99/#111/#116). A typo in `--embedder` in CI thus read as a failing regression, not a config error. `make_embedder` *raising* is the intended library-level fail-loud contract and is unchanged — only the CLI-level translation was missing.

Added a `_resolve_embedder(name)` helper that translates the `NotImplementedError`/`ValueError` to `error:` + returns `None` (matching the `_write_output` print+return-code precedent); each call site returns 2 on `None`. 10 test cases (reserved + unknown `--embedder` → exit 2/no-traceback across run/diff/update, plus a regression guard that the valid `hash` embedder still works). Full suite (381) + ruff green. Verified the repro firsthand before/after. (Gotcha: `run` loads candidates before the embedder, so the `run` test needs a *valid* candidates file or the candidates exit-2 fires first.)

**Why prioritized.** Static priority:high queue globally exhausted; found via the sibling-incomplete-fix / exit-code-contract lens. The prs exit-code contract is now complete across all operator inputs.

**Open questions / blockers.** None — PR ready for review.

## 2026-07-10 — Issue #119: bad --threshold / --warn-band -> exit 2, not a traceback (~25 min, night)

**What got done.** `diff_response`'s fail-loud range guards raise a **bare `ValueError`** for a `--threshold` outside `(0, 1]` or a non-finite / negative `--warn-band` (`diff.py:540/550/552`). The per-snapshot `except` tuples in `_run_command`/`_diff_command` catch only the *typed* diff errors (`EmbedderModelMismatchError` … `WarnBandThresholdError`, all `ValueError` subclasses), so those bare `ValueError`s escaped `main` as a raw traceback at **exit 1** — the "regressions found" code — instead of the documented `error:` + **exit 2** operator-input contract. A `--threshold 5` typo in CI thus read as a failing regression, not a config error. This is the exact sibling of the just-merged #117/#118 (`--embedder` translation); the control `--warn-band 5` raises the *typed* `WarnBandThresholdError` and correctly exits 2, proving the contract its sibling range-guards violate.

Fix: added a `_validate_thresholds(threshold, warn_band)` CLI-entry helper (mirroring `_resolve_embedder`) that translates a bad value to `error:` + return 2, called in `_run_command`/`_diff_command` before the diff loop. `snapshot.tolerance` is already validated to `(0, 1]` at load, so `args.threshold` is the sole ingress that can push `effective_threshold` out of range — the CLI-arg check fully covers the reachable cases. 9 tests (bad values across run/diff → exit 2; valid still exits 0). Full suite + ruff green. Reproduced firsthand.

**Why prioritized.** Static priority:high queue globally exhausted; found via a sibling-incomplete-fix hunt on the just-merged #118 surface, reproduced firsthand.

**Open questions / blockers.** None — PR ready for review.
## 2026-07-11 — Issue #121: validate slot description is a string in ResponseShape (~20 min, night)

**What got done.** `ResponseShape.__post_init__` validated each structured-slot spec's `type` but not the sibling `description`. `extract_slots` (`diff.py:245`, also `_extract_string`) computes `(spec.get("description") or "").lower()`, so a truthy non-string `description` (int/list/dict from a hand-authored snapshot) passed `validate`/`load_snapshot` but raised a raw `AttributeError` at exit 1 the moment `diff`/`run` reached slot extraction — the "regressions found" code, so a config typo read as a failing regression in CI. Schema-parity lens of #99/#115/#117/#119: validated `type`, unvalidated sibling `description`.

Validate `description` as `str | None` in `__post_init__`, raising `SnapshotValidationError` (surfaced by `load_snapshot`/`validate` as a clean finding → exit 2). Six tests (non-string int/float/list/dict/bool rejected; string + absent round-trip). Full suite + ruff green. Reproduced firsthand before/after: a snapshot with `description: 123` went from validate exit 0 + diff raw AttributeError exit 1 → validate reports the finding + diff clean `error:` exit 2. (Needed `update --force --canonical` to re-embed to 128-dim hash first, to get past the embedder dim guards to slot extraction.)

**Why prioritized.** Static priority:high queue globally exhausted; found via the sibling-incomplete-fix / schema-validation-parity meta-lens (a prs hunt agent surfaced it; verified firsthand).

**Open questions / blockers.** None — PR #122 ready for review.

## 2026-07-13 (Night) — Issue #123: architecture tree omitted stats.py (#47) + validate.py (#49)
**Duration:** ~20 min · **Branch:** `session/2026-07-13-0532-issue-123` · **PR:** #124

- The fenced `prompt_regression/` directory tree listed 6 of the package's 8 modules — `stats.py` (#47) and `validate.py` (#49) were absent, even though the doc's own Stats/Validator prose sections and CLI cheatsheet describe both. The arch-doc lock resolves backtick paths + dotted symbols (so the prose refs passed) but never asserted the tree matches the package.
- Crucially, a "basename appears anywhere in the doc" lock (as used for leh #171 / nextjs #83) would have *passed* here since the names live in prose — so the new lock parses the **tree block specifically** and asserts its `*.py` entries equal the `prompt_regression/*.py` module set (bidirectional: omission and stale-leftover both fail), with an inverse guard exercising the real parser + set-diff. Verified it flags exactly `stats.py`/`validate.py` on the pre-fix doc. Full suite 398 pass; ruff clean (had to split a composite assert for PT018).

**Why this work, this session:** the directory-tree-completeness variant of the "arch-doc drift beyond the lock lens" — 4th repo this night (chunking #122 field-label variant, nextjs #83, llm-eval-harness #171, now prs #123).

**Open questions / blockers:** none — ready for review.

**Next session:** among the Python repos only leh and prs had fenced directory trees (rag/lco/ems/vsas/pyasync/aop have none), so this specific variant is exhausted on the Python side. Still to check: the two JS repos (mcp-server-cookbook, ai-app-integration-tests) both have `docs/architecture.md` — check their trees.

## Session 2026-07-13 (night) — issue #125: non-UTF-8 snapshot exits 2, not a raw traceback

A snapshot file containing a non-UTF-8 byte (e.g. a Latin-1 `é` from a hand-edit in a non-UTF-8 editor) raised `UnicodeDecodeError` at the `yaml.safe_load(open(..., encoding="utf-8"))` read seam. `UnicodeDecodeError` is a subclass of `ValueError` — not `OSError` and not `yaml.YAMLError` — so it slipped past the `(OSError, SnapshotValidationError, yaml.YAMLError)` catch tuples that #99/#115 added for the missing-file / bad-YAML / schema-invalid cases, escaping as a raw traceback at exit 1. For `run` and `diff`, exit 1 is the documented "regressions found" code, so a non-UTF-8 snapshot in CI would read as a *failing regression* rather than a config error — the exact harm #99/#115 were filed to eliminate.

The fix adds `UnicodeDecodeError` to the four load-seam catch tuples (`run`, `update`, `diff` in cli.py and `collect_stats` in stats.py → clean `error:` + exit 2) and to the `validate` pre-read (→ the existing `parse` finding). It's the byte-encoding sibling of the same read seam the syntax/schema/IO failure modes already cover. Reproduced all five subcommands firsthand before and after; added five lock tests, one per seam. Full suite green, ruff clean.

**Why this work, this session:** Third hit of the night run, surfaced by the sibling-incomplete-fix dogfood hunt on prompt-regression-suite and verified firsthand across every subcommand.

**Open questions / blockers:** none — PR #126 ready for review.

**Next session:** Phase A merge PR for #125.

## 2026-07-14 (night) — Issue #127: atomic_write_text overflows NAME_MAX on a long basename
**Duration:** ~10 min · **Branch:** `session/2026-07-14-0754-issue-127` · **PR:** #128

The cross-repo `atomic_write_text` temp-name-overflow bug (rag#128 / mcp#96): a destination basename near `NAME_MAX` (255 bytes) overflowed the temp name and raised `OSError` ENAMETOOLONG, though a plain `write_text` succeeds. Reachable from `save_snapshot` and CLI `--out`. Verified firsthand; ported `_cap_base_for_temp`. Full suite (404) green.

**Why this work, this session:** Eleventh hit — cross-repo atomic-write sweep (now fixed in rag, mcp, leh, chunking, lco, ems, prs; pyasync next; vsas deferred).

**Open questions / blockers:** none — PR #128 ready for review.

**Next session:** Phase A merge PR for #127.

## 2026-07-31 — ruff 0.16.1 started formatting Markdown (#129, PR)

CI installs ruff unpinned through `pip install -e '.[dev]'`, and ruff 0.16.1 —
released since the last green run — extended `ruff format` to Python code
blocks *inside Markdown*. Nothing in this repo changed; the tool's scope did.
Six portfolio repos broke the same way on the same day: rag-production-kit,
llm-eval-harness, chunking-strategies-lab and llm-cost-optimizer went red on the
morning's merges, while prompt-regression-suite and python-async-llm-pipelines
were latent, set to go red on their next push.

The trap is version skew. Local venvs still carry 0.15.13, so `ruff format
--check` passes locally and fails in CI; reproducing it at all meant installing
0.16.1 into a throwaway venv. I only found it because my own in-flight PR went
red on lint and `main` turned out to be red too.

Reformatting the Markdown would have been the wrong fix. The lint contract here
has always been "format Python source", and prose is not Python source. The
sharpest case is chunking-strategies-lab, where the same sweep wanted to rewrite
`data/corpus/05_async_pipelines.md` — a pinned benchmark corpus document.
Editing a code block inside it changes the text the chunkers run over and shifts
every canonical metric. A lint tool must never rewrite a benchmark input.

So: `extend-exclude = ["*.md"]`, which re-states the scope the config always
meant, plus a lock test so a future pyproject cleanup can't silently re-expand
it. The test asserts on the config rather than shelling out to ruff, because the
intent needs to be un-droppable and the assertion has to hold on any ruff
version — including ones predating the Markdown feature, which is the very skew
that let this land unnoticed. Amusingly, the lock test itself tripped a *second*
0.16.1 change: UP036 now flags the `sys.version_info >= (3, 11)` tomllib import
guard at `target-version = "py311"`. Lint rules drift on minor releases too, not
just formatter scope.

Pinning a ruff range in `.[dev]` is the deeper fix, but that is a dependency
policy call across six repos rather than a bug fix, so it is flagged for JT
rather than made unilaterally.

## 2026-08-04 — Issue #131: the extractor broke on the pathology it exists to catch

`_extract_number` turned a regex match into a number with a bare `int(raw)` /
`float(raw)`. Both are total for every number a model plausibly writes, and both
fail on exactly one shape: a very long digit run. That is what a degenerate
repetition loop produces — one of the best-known LLM failure modes — so the
extractor fell over on precisely the output a prompt-regression tool exists to
detect.

The two failures are different, and that asymmetry is the part worth carrying
forward.

`int` fails **loudly**. CPython 3.11+ caps int↔str conversion at 4300 digits, and
past that it raises `ValueError`. Nothing in `diff_slots` or `diff_response`
catches it, so it escaped as a raw traceback at exit 1 — the contract #99, #111,
#113, #115, #117, #119 and #126 have been closing everywhere else.

`float` fails **silently**. `float("9" * 400)` doesn't raise; it returns `inf`.
That passed the `isinstance(actual, float)` check as `status: "ok"`, so the
structural channel *approved* a garbage value, and `to_dict()` carried it into
`--format json` as a bare `Infinity` token — which `jq`, a browser `JSON.parse`
and Go/Rust decoders all reject, taking the whole document with it.

So a try/except around the coercion would have fixed half the bug and left the
worse half. The guard has to check finiteness explicitly. That generalises:
wherever untrusted text is coerced to a number, `int` overflows loudly and
`float` overflows quietly, and only one of those is visible in a traceback.

The fix makes the coercion total. An unrepresentable match is skipped and the
next one tried; if none is representable the slot reports `missing`, which
already carries a failing verdict. No new status, no change to the `--json`
contract.

Skipping rather than bailing also fixes a smaller thing: one bad token near the
hint word used to poison the whole extraction even with a perfectly good number
in the same sentence. There is a real tradeoff there, and I flagged it for JT
rather than burying it — a response containing both a garbage run and a real
number can now report `ok` on the more distant number. I chose that direction
because the stricter reading turns previously-working extractions into failures,
and because a genuine repetition loop has no other number in it, so it still
lands on `missing`.

Behaviour is unchanged for everything representable. `sorted` is stable, so the
head of the distance ordering is exactly the match `min(...)` picked before. The
parametrized tests pin hint proximity, the first-match fallback, the `W-2`
lookbehind guard, the `.5` and `3.` float shapes, a real negative, and a
4299-digit integer that must still extract — the guard rejects only what cannot
be represented, not merely what is big.

One test-writing note worth keeping. Python's `json.loads` accepts bare
`Infinity` and `NaN`, so asserting that the output round-trips through
`json.loads` would have passed on exactly the broken output. The tests parse with
a `parse_constant` that raises instead.

Also deleted `err.txt` and `err2.txt`, untracked debris an earlier session left
at the repo root. Never committed, so nothing to revert.

421 passed. Shipped as PR #132.

## Session 2026-08-06 — `validate`: one unreadable file took the whole report down (#133)

`prompt_regression/validate.py` exists for one reason, and its module
docstring says so in its opening paragraph: `prompt-snap run` aborts on
the first malformed snapshot, "a directory of 30 snapshots with two bad
ones forces the operator into fix-and-retry cycles," and this module
walks the files "in one pass, collect[ing] every problem."

One file that couldn't be *read* defeated that completely. A `chmod 000`
snapshot, a directory whose name ends in `.yaml` (the globs match a
directory just as happily as a file), or a broken symlink raised
`OSError` at the per-file read seam. Nothing in the collecting loop
caught it, so it escaped `validate_snapshots`, landed in the CLI's
*directory-level* `except OSError` arm, and printed a single line:

```
error: failed to walk snapshots directory: [Errno 13] Permission denied: '.../aaa_unreadable.yml'
exit=2
```

The walk had succeeded. One file had failed. And the report the operator
needed — three findings across the other four files in that directory,
including a schema-invalid snapshot and a duplicate-id collision — was
gone. They fix the permission, re-run, and only then learn about the
other two: exactly the fix-and-retry loop the module was written to end.

### The same seam already handled this file's other failure mode

The `path.open(...)` / `yaml.safe_load(...)` block already routed one
read-time failure into a finding, and the comment there reasons about
precisely this spot:

> `UnicodeDecodeError` (a `ValueError` subclass, not a `YAMLError`)
> surfaces **at this same read seam** when the file isn't valid UTF-8 —
> a decode failure is a parse failure, so route it to the same `parse`
> finding rather than letting it escape as a raw traceback at exit 1.

A *decode* failure was brought into collecting mode. Its *read* sibling
was not. That is the whole bug: one seam, two failure classes, one of
them handled.

`unreadable` gets its own code rather than reusing `parse`, because
nothing was parsed, and an operator routing on the code needs to go fix
a filesystem problem, not a snapshot's contents — the same reasoning
that split `schema_version` out of `schema` in the first place.
`load_snapshot(path)` re-opens the file, so that is a genuinely separate
read seam (the file can vanish between the two opens); it gets its own
arm and its own test.

### It also makes an existing promise true

Both sibling walkers, `stats` and `run`, abort on an unreadable file —
which is *correct*, they're aggregators, not collectors — and point the
operator here:

```
hint: run 'prompt-snap validate <dir>' to list every malformed snapshot in one pass.
```

Until now that hint was false for exactly the input that produced it:
`validate` reached the same file and died the same way. It's true now.

### The code list was documented in three places and derived in none

`parse | schema_version | schema | duplicate_id | empty` lived in the
module docstring, in the README's `validate` bullet, and implicitly in
the emit sites — with nothing tying the three together. Adding a sixth
code meant remembering all three by hand. So the list is now a
module-level `FINDING_CODES` tuple with three locks against it: the emit
sites, the docstring bullets, and the README span.

The emit-site lock reads the **AST**, not the file's text. The module
docstring quotes every code in backticks, so a text scan would count the
documentation as an emit site and the lock would pass no matter what —
the same vacuous-lock trap embedding-model-shootout hit in #112.

### Verification

429 tests green. For the anti-vacuous check I reverted *only the two
`except OSError` arms*, not the whole file — dropping `FINDING_CODES`
would break test collection, and a suite that never runs its assertions
proves nothing. On that tree the four behavioural tests fail and the
AST-derived code lock fails; the docstring and README locks correctly
stay green, since they key off `FINDING_CODES`, which the revert didn't
touch.

The `chmod 000` fixture is named `aaa_locked.yml` so it sorts *first* —
pinning that the loop continues past a failure rather than merely
tolerating one at the end. That test skips under root, where permission
bits don't apply; CI runs `ubuntu-latest` as a non-root user, so it
executes there.

### Filed, not fixed

`test_stats_globs_match_run_subcommand_globs` is vacuous: its
`or set(...).issuperset({"*.yml", "*.yaml"})` arm makes the assertion
unfalsifiable, and the source comment claims "the test pins the values
verbatim," which it does not. There's no present harm — `*.yaml` already
matches `foo.snapshot.yaml`, so the two glob sets are equivalent today —
so it's a separate issue rather than scope drift into this one.

## 2026-08-07 — the CI example pointed at a directory that never existed (#136)

The README's flagship CI example — "CI doesn't need the Python detour" —
told readers to run `prompt-snap run --snapshots tests/snapshots
--candidates tests/candidates.jsonl`. Neither path has ever existed here.
There is no `tests/snapshots`, and no `.jsonl` file anywhere in the tree, so
the command exits 2 on a fresh clone. The repo does ship snapshots, under
`examples/snapshots/`, and every other README reference already used that
path. Only this one block invented a `tests/` location.

It was found by porting a lens from llm-eval-harness: a README path lock
that enumerates markdown-link parentheses never looks inside a code fence,
which means it never checks a single path a reader is actually told to type.
Running that probe across all twelve repos produced three candidates, and
two of them turned out to be fine — command *outputs*, annotated `# →
writes ...`, correctly absent until you run the thing. This was the one real
input. One genuine hit per twelve repos is a decent return for a probe that
takes a minute.

My own sweep pattern had a hole worth remembering: it required a dot and an
extension, so it found `tests/candidates.jsonl` but missed `tests/snapshots`
— the *directory*, which is what the command trips over first.

The same section had a second problem. The other `run` example printed
`total=2 failed=0` with cosines of 0.940 and 0.967 against snapshot files
that don't exist. Those numbers were never produced by anything. That's the
no-fabricated-benchmarks rule at documentation scale, and it's now measured
output.

Building the fixture turned up a smaller lesson. My first candidate response
was a copy of the snapshot's canonical text, which scored a perfect 1.000
and therefore demonstrated nothing at all. The committed one is a real
rewording that lands at 0.806 — above that snapshot's own 0.75 tolerance,
below the 0.85 run default — so the per-snapshot override is visibly the
thing that lets it pass. The test asserts that band rather than the digit,
so it encodes the intent without breaking if the embedder is ever tuned.

The judgement call was what to do about the second snapshot, which reports
`error` rather than a verdict. Its stored embedding is the illustrative
eight-dimensional vector, so the default hash embedder refuses to compare
against it. There's a `--force-embedder` flag that would make the example
green. Using it in the flagship CI example would teach exactly the habit
this repo exists to prevent — comparing vectors from two different models —
so the README now explains the error instead. A real error verdict is better
documentation than a fabricated green one.
## 2026-08-07 — a parity lock that had already been broken for months, quietly passing (#135)

Three modules kept their own copy of the snapshot glob tuple, each behind a
comment asking whoever came next to keep them in sync. They had already
fallen out of sync: `stats` carried two patterns where `cli` and `validate`
carried four.

The test that existed to catch exactly this could not fail. Its second `or`
arm compared the stats tuple against the literal `{"*.yml", "*.yaml"}` — and
the stats tuple *was* that literal, so the assertion held no matter what the
runner did.

The sharpest part is the docstring. It said: "if `run` ever extends to
`*.snapshot.yaml`, the stats walker has to follow." But `run` already had
`*.snapshot.yaml`, and `stats` hadn't followed, and the test was green. A
condition written in the future tense turned out to be a claim about the
present that nobody had rechecked. That's worth carrying forward as a lens in
its own right.

The intent was never ambiguous, because the repo locks the same tuple twice:
`test_validate.py` uses strict equality with no escape arm. When one of two
locks over a single constant is strict and the other isn't, the strict one is
the evidence.

No files were actually being missed. `*.yml` and `*.yaml` match everything
`*.snapshot.yml` and `*.snapshot.yaml` match, so the walked set was identical
— by accident, not design, and only for as long as every future pattern
happens to be a subset. What *had* diverged visibly was the operator-facing
text: the three subcommands printed different "patterns considered" lists,
and their `--help` strings had drifted three separate ways, with `run` naming
one pattern, `stats` two, and `validate` none, while all three walked the
same files.

The fix is mechanism instead of a better comment. `io.py` imports only
`schema.py`, and all three modules already import `io` — so it sidesteps the
circular import that `validate.py`'s own comment gives as the reason it needed
a second copy. Each of the three duplicated walkers carried a docstring
explaining why duplication was unavoidable ("importing from cli would pull in
argparse machinery"), and each was correct about `cli` and beside the point.

Replacing an unfalsifiable test carries an obvious trap, so the check that
mattered most was proving the new one *can* fail: I put the old two-pattern
tuple back and confirmed both replacement tests go red on the exact state the
original passed on.

## 2026-08-12 — a dormant bug that fixing its callee would have armed (#140)

`cli._write_output` says in its own docstring why it exists: every `--out` site
called `atomic_write_text` bare, so an unwritable path escaped as a traceback
at exit 1. That sweep enumerated the library CLI's `--out` sites. It never
enumerated `scripts/`, and both files there had the same seam.

The interesting part isn't the seam, it's the interaction.
`capture_demo._run_render_demo_into` raised an uncaught `RuntimeError` whenever
the render script returned non-zero. That was harmless — but only because
`render_regression_demo.main` never returned non-zero for a write failure. It
let the `OSError` escape straight through, so the `rc != 0` branch was dead
code.

Giving the render script its exit-2 guard is exactly what arms that raise. Fix
the render script on its own and the `capture_demo` path is no better off: it
trades an `OSError` traceback for a `RuntimeError` traceback and now also
throws the exit code away. Worse, it would look fixed — any test driving the
render script directly would go green.

Worth carrying forward: **before teaching a callee to return a non-zero code,
grep its callers for `if rc != 0: raise`.** A wrapper that's inert while the
callee only ever returns 0 goes live the moment it doesn't. It's the inverse of
the llm-cost-optimizer case earlier in this run, where the same laundering
shape was already firing.

That's also why the anti-vacuous check was run per file rather than once.
Reverting the render script alone puts 5 tests red; reverting `capture_demo`
alone puts 9 red; and the propagation test is red under *either*. That's the
demonstration, rather than the argument, that neither half closes the path on
its own.

One small design note. The `--out-png` guard fires after the HTML has already
been written and announced. A guard that made the whole run look failed would
have been its own bug, so the test asserts both things at once: exit 2, and the
HTML exists and was reported.

## 2026-08-13 — The boolean extractor inverted seven common negations (#142)

**Duration:** ~40 min · **Issue:** #142 · **PR:** #143

`_extract_boolean` checks its negative pattern before its positive one, and the comment above it says exactly why: so that "not allowed" wins over the lone "allowed". The ordering was right. The pattern behind it wasn't — it spelled out the negated form of exactly one of the five positive terms, and recognised only the bare word "not" as a negation cue.

So "not permitted", "not enabled", "not true", "not yes", "never allowed", "isn't allowed" and "cannot be enabled" all fell through to the positive branch and came back as `True`. In a repo whose job is deciding whether model output has regressed, that isn't a noisy diff — it's a confidently wrong verdict in either direction, with a delta table showing a value the model never gave. The whole extractor had one test, on "Yes, refunds are allowed.", which is why this stayed green.

The comment was the tell. A guard whose comment names a class but whose pattern covers one member of it is a shape this portfolio has now hit three times. The fix derives the negated form from the positive term list rather than enumerating negated pairs, because enumerating pairs is the maintenance trap that created the bug — adding a sixth positive term now gets its negation for free. The cue-to-term window is deliberately bounded at two filler words and pinned by a test: unbounded negation scope would be worse than the bug, since it would start inverting any sentence that merely contains a "not".

One case is right only by accident and is now pinned as such: "no longer permitted" returns False because `\bno\b` matches inside "no longer", not because the negation was understood.

**Left for JT:** negated negatives like "not refused" still resolve to False. Flipping them is a semantic judgement rather than the repair of a stated invariant, so it's raised as a question on the issue and pinned by a test so it reads as a decision.

---

## 2026-08-21 — snapshots that quietly never ran (#144)

Three of seven snapshot files in a directory were never checked, and `validate`
called the suite clean.

The cause is small: `iter_snapshot_paths` called `rglob` once per pattern, and
`pathlib`'s glob is case-sensitive on every platform. So `three.snapshot.YAML`,
`five.Yml` and `seven.YML` matched nothing, while their lowercase neighbours
matched fine.

The consequence isn't small. All three consumers share that walker — `validate`,
`stats`, and `cli._run_command`, which *is* the regression check. Those files
weren't merely unvalidated; they never ran. For a tool whose whole purpose is
catching prompt regressions on a model upgrade, a snapshot that silently doesn't
run is the precise failure it exists to prevent.

And nothing could have told you. The run summary reports the total as the length
of the list it walked, so an operator sees "4 snapshots, 0 regressions" with
nothing to compare that 4 against. The "no snapshot files" error only fires when
a directory yields *zero* matches — the one situation a real repository never
finds itself in. A count derived from the filtered set can't detect the filter.

The old behaviour wasn't even self-consistent: `four.SNAPSHOT.yaml` *was* walked,
because `*.yaml` matches it, while `three.snapshot.YAML` wasn't. Only the final
extension's case mattered. And on macOS or Windows those two spellings name the
same file, yet the matching stayed case-sensitive regardless of what the
filesystem thinks.

The docstring on the pattern list already stated the intent this restores: the
plain extensions are accepted so that "whatever convention an operator already
uses" works "without renames". An uppercase extension is somebody's existing
convention, and the code was forcing a rename without saying so.

Two process notes worth keeping.

My first probe was entirely noise. I built a matrix of malformed snapshot files
to compare the loader against the validator, wrote them as JSON, and every single
row — including the control — came back with one finding. The tell was the
control failing: snapshots are YAML, so the walker matched nothing and every row
was reporting "no snapshot files". A matrix where every row agrees is as
suspicious as one where none do, and the fix is to always include a known-good
control and read it first. Once corrected, twenty-three of twenty-four rows
agreed and the twenty-fourth was this bug.

And the existing test suite caught my first attempt at the fix. I had added an
`is_file()` filter, which broke an earlier deliberate behaviour: a *directory*
named like a snapshot is yielded on purpose, so `validate` reports it as an
unreadable finding instead of aborting the walk. Filtering it out would have made
it vanish silently — the same defect class I was fixing, reintroduced one line
away. It has its own test now.

---

## 2026-08-24 — Issue #146: six mypy errors, and what they actually were

**What got done.** The six errors split 4/2, and the split is the interesting
part.

**Four were missing type stubs** — `Library stubs not installed for "yaml"` in
`io.py`, `validate.py`, `stats.py`, `cli.py`. That is a *dependency* gap, not a
code defect: the import is real and resolvable, only its types were missing. So
the fix is `types-PyYAML` in the `dev` extra. Deliberately **not** a blanket
`ignore_missing_imports` and not a per-module override — either would have
silenced a genuine typo'd import just as effectively, to hide a problem that has
a proper solution. (Worth contrasting with `chunking-strategies-lab` D-013,
which *did* need an override, because `sentence_transformers` has no stubs to
install. Same config shape, different right answer.)

**Two were annotation slips in `diff.py`.** `value` is bound to
`int | float | None` in the first branch of a three-branch chain and rebound to
`str | None` and `bool | None` in the others, so inference took the first
branch's type and the rest read as errors. And `SLOT_TYPE_PYTHON` mixes a bare
`type` with a `tuple[type, type]` as values, so it widened to
`dict[str, object]` and `isinstance(actual, expected_python)` became uncheckable.

Neither masked a defect, and I checked rather than assumed — confirming that
every branch writes into `out[name]` immediately and none reads another branch's
binding, and that the dict's contents are correct.

**But the checking found a real one next door.** `_coerce_match`'s finiteness
guard reads `if not want_int and not math.isfinite(value)`, so the *integer*
branch has no magnitude bound: `_coerce_match("9" * 400, want_int=True)` returns
a 400-digit `int` with `status: "ok"` where the float branch returns `None`, and
that literal decodes to `Infinity` in any double-based JSON consumer. It is the
docstring's own stated harm reached through the other branch. Filed as #147
rather than fixed here, to stay on this issue.

That is worth generalizing: checking whether an annotation error masks a defect
means reading the function around it, and the reading is where the real bug turns
up. Two repos today, both exonerated on the filed error, one of which handed over
a genuine finding on the way.

**The gate (D-009).** Adopted the non-strict baseline, mirroring
`llm-eval-harness` D-016, `llm-cost-optimizer` D-014 and
`chunking-strategies-lab` D-013 in shape — but stating this repo's own rationale,
because theirs doesn't transfer. The first two justify their gate by shipping a
`py.typed` marker, so their annotations are a downstream contract. This package
ships no marker; the case here is latent green, and #146 is the evidence rather
than the hypothesis: six errors on a green `main` until someone ran `mypy` by
hand on an unrelated issue.

Wired into the CI lint job *and* `tests/test_mypy_clean.py`, both invoking a bare
`mypy` so all three of the test, the CI step and a local run read the same
config. The gate carries its own anti-vacuous guards — parsing
`"no issues found in N source files"` and requiring `N > 1`, and asserting that
`types-PyYAML` and `mypy` are *declared* dev dependencies, since the gate is only
reproducible if the stub package is declared rather than merely present in
whoever's virtualenv ran it first.

**Scope limitation.** The gate covers the package only.
`mypy prompt_regression scripts tests` reports 17 further errors across 12 files
— and note `mypy` *starts* here, unlike `chunking-strategies-lab`, where the same
widening is blocked by a module-name collision that stops it before checking
anything. One repo's widening is real work and the other's is blocked work; they
are not the same issue.

**Tests.** 6 new; suite 499 → 505 green, ruff clean, mypy clean.

---

## 2026-08-24 — Issue #147: the finiteness guard covered one branch of its own function

**What got done.** `_coerce_match` exists to reject a number that isn't
representable, and its docstring states the harm precisely: a non-finite value
"egressed into `--format json` as a bare `Infinity` token ... so `jq` /
`JSON.parse` / a Go or Rust decoder rejects the whole document". The guard that
closed it was written as:

```python
if not want_int and not math.isfinite(value):
```

— conditioned on one branch of the function it lives in. The integer branch had
no magnitude bound at all:

```
digits            want_int=True        want_int=False
     3           int(3 digits)                 999.0
    20          int(20 digits)                 1e+20
   309         int(309 digits)                  None
   400         int(400 digits)                  None   <- the docstring's own example
  4299        int(4299 digits)                  None
```

**The same harm by a quieter road.** This is the part worth carrying forward.
The float branch produced a bare `Infinity` token, which is *invalid* JSON — so a
decoder rejects the document loudly and the pipeline stops. The integer branch
produces **valid** JSON, and every `float64`-based decoder (JavaScript, `jq`,
most Go and Rust) turns a 400-digit integer literal into `Infinity` with **no
error at all**:

```
$ node -e '... JSON.parse(doc).actual_value'
Infinity
```

Same destination, and the silent route is the worse one.

**The fix states the rule once for both branches:** the value must be
representable as a finite IEEE-754 double, which is exactly what the float
branch always enforced. One subtlety — `float()` fails *differently* depending
on the input's Python type: `float("9" * 309)` returns `inf`, while
`float(int("9" * 309))` raises `OverflowError`. A helper that only checked
`isfinite` would have crashed rather than rejected, so `_is_finite_double`
carries both arms. The boundary is exact: 308 digits accepted by both branches,
309 rejected by both.

**The hardest part was an existing test that pinned the defect.** `#131` shipped
`test_a_long_but_representable_integer_still_extracts`, asserting 4299 digits
extracts, with the comment *"The guard must reject only what cannot be
represented, not 'big' numbers."* That rationale is correct, and it is kept
verbatim in the rewritten test — what was wrong is the *threshold* it measured
at. CPython's int↔str digit cap is not the representability boundary this module
cares about; the boundary is where doubles stop, because that is where the
stated harm lives. A 4299-digit integer was never representable in the sense
that matters here; it merely survived the one conversion Python happened to do.

That generalizes: when a prior test's stated reason supports your change but its
assertion contradicts it, the reason is usually right and the threshold is
usually measured against the wrong notion. Quote the reason back in the rewritten
test rather than silently editing the number.

**Two smaller disciplines.** The 308/309 constants are *derived* in their own
test from `math.isfinite(float("9" * n))` rather than taken on faith — they are a
property of IEEE-754, not of the CI host. And the negative side is pinned too:
the bound is on magnitude, not sign, and a guard closing only the positive half
would be the same defect one operand over.

**Deliberately deferred.** Precision loss *below* the overflow threshold — a
20-digit integer survives as finite but does not round-trip a `float64` intact.
Different concern, different threshold (`2**53`), and it needs an argument about
what a slot value is *for*. A value that becomes `Infinity` needs no such
argument.

**Tests.** 33 new; 14 fail against a one-token narrowed revert. Suite 505 → 537
green, ruff clean, mypy clean.

**Note for review.** This branch is stacked on the #146 branch so the two PRs
don't collide on the append-only MEMORY files. Merge #148 first.

## 2026-08-25 — a candidates file that matched nothing exited 0 (#150, D-010)

**What got done.** `prompt-snap run` derived its exit code from `failed` alone, so
a candidate row whose key matched no snapshot was dropped with no note, no count
and no diagnostic. Measured on the shipped `examples/`, changing only the two
keys: a file where neither key matched reported `total=2 failed=0 skipped=2` and
exited **0**. The operator's likeliest mistakes — keying by absolute path, by a
since-renamed `snapshot.id`, or with a typo — all produce a clean-looking report
and a green CI step that verified nothing. Orphan keys are now named on stderr
and exit 2, with `--allow-unmatched-candidates` for a shared candidates file
across several snapshot directories.

**How it was found.** `_load_candidates` already refuses a candidates file with
*zero rows*, because a run with nothing to check is meaningless. An all-orphan
file reaches the identical state by a quieter road. When a guard in a file names
a harm, ask which other inputs reach it — that is the third run in a row that
shape has paid. The second half was forty lines below: the snapshot-to-candidate
lookup's comment says an `or` chain "silently skips it, letting the worst
regression pass CI green" — about an empty candidate *value*, while the function
above still keyed on `row.get("snapshot") or row.get("id")`.

**A rule I proposed and then dropped.** The issue asked for two remedies: report
orphans, and make `skipped == total` non-zero. Working the cases showed the second
is subsumed. A partial candidates file has `skipped > 0` and zero orphans and is a
legitimate green run; the only other route to `skipped == total` is a zero-row
file, already exit 2. A second rule could only fire where the first does, while
risking a false positive on the partial run. It is argued in D-010 rather than
quietly omitted.

**Something the rule caught that it wasn't written for.** Two rows keyed at the
same snapshot — one by relative path, one by id. The relative path wins, so the
other row's candidate was silently discarded, including when the two disagreed
about what the model returned. Now exit 2, with its own test.

**A lock gap worth remembering.** `test_readme_run_example` pinned the exit code
and the per-snapshot verdicts but not the summary line the README quotes
verbatim, so adding `unmatched=N` made the documented output wrong while the
suite stayed green. The lock now extracts the quoted line from the README and
compares it to stdout.

**Open questions.** None.

**Tests.** 12 new (`tests/test_run_unmatched_candidates.py`) plus the extended
README lock. Verified non-vacuous twice, narrowly: disabling only the exit-2 gate
reddens exactly the three tests that exercise it, and disabling only the empty-key
guard reddens exactly the three parametrized empty-key rows — whose failure
message is itself the original defect. Suite 537 → 549 green, ruff clean, mypy
clean.

## 2026-08-26 — a lock that was correct only because the doc was fake (#138)

**What got done.** The README's CLI tour documented `diff` and `update` against
`snapshots/refund-policy.snapshot.yaml` — a path that has never existed here —
annotated with `# verdict: warn` / `# cosine: 0.812`, numbers no run produced.
Both now point at committed fixtures, every number is measured, and
`tests/test_readme_cli_tour_examples.py` runs each command and asserts its exit
code and printed numbers.

**A `priority:low` label is not a severity judgement.** It was the only open
issue in the repo, and it was a fabricated number in the README — a handoff §10
violation. Read the issue.

**The most transferable finding: a lock can be correct only because the thing it
locks is fake.** `test_readme_quotes_live_default_threshold` anchored the default
threshold on `(threshold 0.85)` *inside the CLI example*. That was right only
because the example was invented. The CLI prints the **effective** threshold, and
the real snapshot carries a 0.75 tolerance that overrides the default (D-005). So
making the documentation true broke the lock.

**And the repair was to repoint the anchor, not to bend the example.** The real
output does name the default — in the line "per-snapshot tolerance 0.750
overrides run threshold 0.850", which the fabricated block could not have had,
because a made-up transcript has no override note to print. A companion test
keeps both numbers present so the narrowed anchor cannot be satisfied by deleting
the example instead.

**The anti-vacuous revert proved the architecture of the locks.** Restoring the
fabricated block leaves `test_readme_shell_input_paths_exist` green — it
deliberately doesn't match bare relative roots, since a bare dir in a generic
tour is a plausible placeholder — and turns four behavioural assertions red. When
a path lock cannot see a class by design, the answer is a lock that *runs the
command*, not a noisier regex.

**Two doc-design choices worth reusing.** Show all three exit channels in one
fence: the fence already claimed "Exits 1 on fail" in prose and never
demonstrated it, and a prose claim about an exit code is a test case. And make
the examples in one fence agree — the `diff` example now uses the same candidate
`examples/candidates.jsonl` carries, so its `0.8058` *is* the run table's
`0.806`, pinned by a test that rounds one and compares it to the other.

**A small, real portability detail.** macOS resolves `/tmp` to `/private/tmp`,
and `prompt-snap update` echoes the resolved absolute path — so a `/tmp`-based
recipe would document output that doesn't match what was typed. The fence uses a
relative copy and elides the absolute prefix; the lock asserts the suffix.

**Tests.** 13 new; suite 546 → 559 green, ruff and mypy clean.


## 2026-08-27 - #153: the rule declined as redundant, in the change that made it necessary

`#150` closed the road where every candidate key missed its snapshot: that lands
in the same "nothing was checked" state the loader already refuses for a zero-row
file, so it exits 2. The same change added `--allow-unmatched-candidates`, whose
whole purpose is to turn that rule off, and — in a comment — declined a second
rule on the grounds that "a second rule could only fire where this one already
does".

Every clause of that reasoning is true except the one about coverage, and it is
false only because of the flag consulted on the very next line. With the flag
present the orphan rule deliberately does not fire, so a `skipped == total` rule
is not redundant there; it is the only rule. Measured on the shipped examples, an
all-orphan candidates file plus the flag reports `skipped=2 unmatched=2` out of
two snapshots and exits **0**. Not one snapshot compared against anything, and a
green CI step.

The generalization is worth keeping: a redundancy argument is a coverage claim,
and an escape hatch is exactly what invalidates a coverage claim. When a comment
says "this could only fire where that one already does", the question is what can
switch *that one* off — and if the same diff introduced the switch, the claim was
never checked against it.

The declining comment was also right to worry. It declined the rule because of
false-positive risk on a partial candidates file, and that risk is real, so the
tests are a grid — control, all-orphan, partial, one-matching, each with and
without the flag — because the rows that must stay green are as load-bearing as
the row that must go red. Closing a false-accept by failing everything would be a
worse tool. The predicate needed no threshold in the end: every legitimate case
has `skipped < total` by definition, and `skipped == total` means zero
comparisons. When a rule seems to need a ratio, the predicate is probably wrong.

One pre-existing test had to change, and that is worth saying out loud rather
than burying in a diff: it typo'd both keys and asserted exit 0, which is the
hole. The property it was written for — the flag reports instead of failing — is
real, and now sits on the shape that actually has it, one orphan and one match. A
sibling test kept every assertion; only the over-broad reason in its docstring
was corrected. Correct the reason, not the assertion, when the assertion was
never wrong.

## 2026-08-28 - issue #155: the code that existed so nobody would parse the prose, computed by parsing the prose

No open issues here, so this was a hunt. Counting commits per module pointed at the
two quietest files. The report renderer turned out to be clean - it escapes every
caller- and model-controlled value it interpolates, including the model's own
response text. The validator was not.

It classified each finding with a machine-readable code, and computed that code by
testing whether the exception's message contained the word "schema_version". The
comment directly above that line says the code exists so migration tooling can route
on it without parsing the prose. It was parsing the prose.

That would be merely inelegant if the message were fixed text. It is not: these
messages embed identifiers taken from the snapshot file. An unknown field in the
prompt section produces "got an unexpected keyword argument 'x'", with the file's own
field name in the string being matched. So a snapshot with a stray field named
something like `schema_version_note` was routed as a version mismatch, while the
identical error with any other field name was routed as a schema error. Same class,
same raise site, different routing, decided by the input.

The fix is the shape the sibling repo already uses: carry the code on the exception,
set at the raise site, with a closed set that rejects a typo at construction. The
version check in the loader is now the only thing that can produce the version code.
The second benefit is larger than the bug - the code and the message are now
independent, so rewording an error can no longer silently change how it routes, and
that is asserted directly rather than left implied.

The existing lock that ties the documented code list to the emit sites went red, and
correctly: it discovered codes from the validator's syntax tree, and the schema-side
ones had moved out of that file. I extended the derivation rather than adding a
literal back, and the extension needed its own anti-vacuous arm, because a set
discovered from explicit keyword arguments cannot see a default.

One small thing worth keeping. The new suite's "the unmutated fixture is valid" test
caught a malformed base fixture immediately - three other cases had been passing on
an unrelated finding. When every case mutates a shared base, assert the base first.

## 2026-09-01 — Issue #157: one seam guarded, its twin not
**Branch:** `session/2026-09-01-0806-issue-157`

- `validate` reads every snapshot file twice, and the guard on the second read
  explains in its own comment why that is not redundant: the file can change
  between the two opens. That reason is correct, and it describes a mechanism —
  a concurrent writer — that can produce three different failures. The guard
  handled one of them. A file that became invalid UTF-8 or invalid YAML between
  the opens escaped as a raw traceback, out of the one command whose whole job
  is to collect problems rather than abort on them, and at an exit code that
  command documents as "findings".
- Rather than copy the working seam's exception list into the broken one, both
  now classify through a single table. Copying would have closed today's gap and
  kept the shape that opened it: two hand-written lists answering one question.
  The tests share a table too, with an arm that fails if the cases stop covering
  every failure class the module declares.
- An existing test went red during the refactor and was right to: it discovers
  which finding codes the module can emit by reading the source, and the codes
  had moved out of the place it looked. Teaching the discovery the new source
  kept the chain derived; re-adding a literal would have quietly ended it.

**Why this work, this session:** the repo had no open issues. Ranking modules by
issue traffic pointed at `stats.py`, which came back clean — its tolerance
handling is correct, and the range validation makes the "strictest" count and
the NaN case right by construction. Comparing the five call sites of the loader
`stats.py` uses is what found this: four have identical exception handling and
one does not.

**Open questions / blockers:** none.

**Next session:** the repo is again at zero open issues.

## 2026-09-02 — #159: an unencodable `--out` exited 1, the "regressions found" code

`io._cap_base_for_temp` shortens a destination's basename before it goes into
the temp filename `.<base>.<random>.tmp`. Its comment says "Budget is in BYTES
(NAME_MAX is a byte limit)", and that is true. The code under it counted
`base.encode("utf-8")` with the strict error handler, which is a *different*
set of bytes from the ones NAME_MAX limits.

The two counts agree for every name that is valid UTF-8. They disagree for the
rest by raising. POSIX path bytes — and `sys.argv` — decode through
`surrogateescape`, so a byte that isn't valid UTF-8 arrives as a lone surrogate
in U+DC80–U+DCFF, and strict encoding refuses it. `validate --out
$'report\xff.json'` was enough: the cap raised `UnicodeEncodeError` before it
ever got as far as measuring anything.

**Three write seams, one class, and a code they all name.** `cli._write_output`
(shared by `run` / `diff` / `validate`), `cli`'s `update` snapshot save, and
`scripts/render_regression_demo.py` all catch `OSError` and nothing else.
`UnicodeEncodeError` is a `ValueError`, so the interpreter's uncaught-exception
path exits **1** — and 1 is not a generic error here. The read-seam guards in
`cli.py` spell it out in four separate comments: a bad input "must land as a
clean `error:` + exit 2, not escape `main` as a raw traceback at exit 1 — the
*regressions found* code". Measured in a real process against a snapshots
directory holding one well-formed snapshot, the pre-fix run returns rc 1 with a
`UnicodeEncodeError` traceback: a gating CI job reads "regressions were found"
over a byte in the filename it was told to write to.

The fix is one line: measure with `os.fsencode`, the filesystem encoding plus
its own error handler, which is exactly what the kernel receives.

**The most useful thing that happened was a test failure I nearly believed.**
The first version of the exit-code test ran in-process with `capsys`, and it
went red *inside the guard's own* `print(f"error: failed to write {path}: {e}")`
— the unencodable path being interpolated into a message on its way to stderr.
That looked like a second bug. It isn't: `capsys` substitutes a strict-encoding
buffer for `sys.stderr`, while CPython gives a real process a `sys.stderr` with
`errors="backslashreplace"`, so the shipped CLI prints `report\udcff.json` and
returns 2 normally. I ran both before deciding. The test moved to a subprocess,
where it gets real stream semantics — an assertion about operator-visible
behaviour belongs where the operator stands — and the underlying asymmetry with
`llm-eval-harness`, which does route such text through `ascii()`, is filed as
#160 with the measurement attached.

**On the rest of the testing.** ext4 accepts any non-NUL byte in a filename, so
on CI the write succeeds and the exit is 0; APFS returns `EILSEQ` and it is 2
through the existing guard. Both are correct statements about the snapshots, so
what is asserted is "never 1, and if nothing was written it is 2". The
pure-function half is a variant table over short/long crossed with ASCII,
multibyte, surrogate-bearing and mixed, asserting the capped name is a
character-boundary prefix, within budget, and **maximal** — that last one
because a cap returning `""` for everything satisfies the first two.

Reverting the single measurement line turns 9 of the 15 new assertions red and
leaves the 6 encodable-name controls green.

**Why this work, this session:** found by grepping the portfolio for
`_MAX_TEMP_BASE_BYTES` after hitting the same defect in `llm-eval-harness#226`.
Nine repos carry a verbatim copy; the work per repo is establishing what the
local write-seam callers catch and what the leaked exit code *means* there.

**Open questions / blockers:** none.

**Next session:** #160 (the `ascii()` parity note above), and the remaining
copies of the helper in `embedding-model-shootout`, `vector-search-at-scale`,
`python-async-llm-pipelines`, and `mcp-server-cookbook`'s
`filesystem-sandbox-py`.

## 2026-09-03 — #160: my own issue counted three sites; there were five

#160 was mine, filed as a parity note: three write-seam guards interpolate a
path into their stderr message, and `sys.argv` decodes with `surrogateescape`,
so that path can hold a lone surrogate with no UTF-8 encoding. Writing the
message is then a candidate for the very `UnicodeEncodeError` the message is
reporting.

I re-measured before implementing, and the issue's own enumeration was wrong in
exactly the way the issue describes. Under a strict-handler `sys.stderr`, five
sites fail across four subcommands — and three of the five are **read** seams
(`validate <bad dir>`, `stats <bad dir>`, `diff --snapshot <bad>`,
`run --snapshots <bad dir>`). The population was never "write-seam guards"; it
was "stderr messages that interpolate operator input".

That correction decides the fix. `ascii()` at three interpolation sites would
have been another hand-list, and a sixth message added next month rejoins the
gap silently. So there is one `io._eprint`, used by `cli.py`,
`render_regression_demo.py` and `capture_demo.py`, and the lock is on a
population a scan can actually check: nothing outside that helper writes to
`sys.stderr`. Stated positively — the helper must be *used* — because a
negative rule is satisfied by a file that does nothing.

The retry escapes through stderr's own encoding with `backslashreplace`, not
`ascii()`. Routing every message through `ascii()` also makes the error path
total, and makes every non-ASCII diagnostic unreadable; a `café` + CJK message
is the only row that separates the two. `capture_demo`'s relay of a child
process's stderr goes through the funnel too — `subprocess` decodes with the
locale handler, so that string carries a surrogate for the same reason
`sys.argv` does.

**What this does not claim.** Not that the CLI is total. `argparse`
interpolates the same operator path into its own `error: unrecognized
arguments: ...` and writes it before any code here runs. That is stdlib and out
of reach of a message-level fix, so it is pinned as
`test_argparse_is_a_known_gap` rather than left unstated — a fix that stops
short of a boundary should say where the boundary is.

**One gotcha worth fifteen minutes of someone else's life.** I wrote
`report\udcff.json` inside an ordinary (non-raw) docstring to illustrate the
rendered output. `\u` is a live escape there, so the *compiled* docstring held
a real lone surrogate — and writing the `.pyc` marshals it, which raises
`UnicodeEncodeError` at import with a one-frame traceback that names nothing.
It surfaced as eight pytest *collection* errors, which reads like a suite
problem rather than a docstring problem. The fix is a raw docstring.

**Next session:** the repo is back to zero open issues.

## 2026-09-08 — Issue #163: the guard went on the stream that was already safe
**Duration:** ~45 min · **Branch:** `session/2026-09-08-1520-issue-163`

- `_eprint`'s own docstring explains why the stderr bug was hard to see: "It
  does not fire on a real process: CPython gives `sys.stderr`
  `errors="backslashreplace"`." That sentence is the finding. The property it
  names is exactly what `sys.stdout` lacks — stdout is `strict` in an ordinary
  environment, so the same write raises on a real process.
- **Two lines apart in `cli._update_command`**, the `except OSError` arm went
  through `_eprint` and the line after `return 2` printed the same
  `snapshot_path` bare. A successful update on an unencodable path wrote the
  file and *then* died announcing it, at exit 1, after the operation had
  happened.
- `capture_demo` relayed a child's stdout with a bare `print(out, end="")` two
  lines above the comment explaining that the *same child's* stderr can carry a
  surrogate "for exactly the same reason `sys.argv` does". Same child, same
  `subprocess` call, same locale handler.
- **My own first lock repeated the bug's mistake.** I widened the regex from
  `file=sys.stderr` to any mention of either stream — and restoring a bare
  `print` at a funnelled site left it green, because **a bare `print` names no
  stream**. Stdout is `print`'s default, so the most ordinary way to write to it
  is invisible to any rule phrased over `sys.stdout`. The population is *writes
  to a stream*; `sys.stdout` is a spelling of one of them.
- The lock is now an AST scan over three spellings —
  `print(..., file=sys.stderr)`, `sys.stdout.write(...)`, and a bare `print(...)`
  — with a fixture-based anti-vacuous test per spelling, so a scanner that stops
  matching one form goes red rather than leaving that form unlocked. Parsed, not
  grepped: the paragraphs documenting the forbidden forms name all three.
- Two of the ten sites were `sys.stdout.write(rendered)`, which my initial
  `print(` grep could not see. The lock is what found them.
- **I was wrong about the boundary, and the test said so.** I predicted
  `--json` would be where the escape changes bytes a consumer parses.
  `json.dumps` defaults to `ensure_ascii=True`, so an unencodable id is written
  as the ASCII escape and round-trips exactly; the exposed format is the *text*
  one. The test now pins that, so a later switch to `ensure_ascii=False` cannot
  quietly make it lossy.
- Six neighbours built and run: `ascii()` instead of the encoding round trip
  (3 red), `_print` holding its own copy of the escape (1 red, structural only),
  `end=` dropped from the retry branch (1 red), and three restore-a-bare-write
  neighbours that the regex lock did not catch at all. Suite 625 → 639.

**Why this work, this session:** prompt-regression-suite had zero open issues
and had not been touched since 2026-09-04, so the hunt was the work — and the
entry point was its own most recent merge.

**Open questions / blockers:** none.

**Next session:** nothing outstanding on the write seams; `argparse` remains the
one stated gap and is unchanged.

## 2026-09-09 — Issue #165: the writer never checked the version its own reader requires
**Branch:** `session/2026-09-09-0829-issue-165`

`load_snapshot` required `str(schema_version) == SCHEMA_VERSION`. `save_snapshot`
required nothing — `Snapshot.__post_init__` runs `_require_str` and stops, so the
field was checked for being a string and never for being the supported version.
`'2'`, `'1.5'` and `'01'` all round-tripped out and failed on the way back in.

`'01'` is the row that makes the case. The comparison is on `str(version)`
deliberately, because YAML parses an unquoted `schema_version: 1` as the int `1`
and rejecting a hand-authored snapshot with "is 1 … supports '1'" reads as
nonsense. `'01'` is a string that survives that leniency and still fails — the
kind of input a hand-written list of test cases never contains.

That leniency is why the rule had to be shared rather than copied. The
comparison is the obvious half; the `str()` is the half someone re-deriving
would omit. Dropping it turns four tests red, **two of them pre-existing**,
which is the evidence the split was right.

The most useful thing that happened was catching my own vacuous measurement.
The first probe table put three of its five values in the *label* only, with no
kwarg — so three rows silently exercised the default snapshot and reported
"round-trips OK". A table that agrees with the unfixed code is indistinguishable
from a clean hunt. The helper now asserts it received an override. The same
draft also only asked "did it raise", which would have passed for a writer that
silently replaced a character; the surrogate rows now compare the value.

Two axes came back clean and are committed as passing controls rather than
recorded as prose: a lone surrogate round-trips byte-identically through all
four string fields, and `CanonicalResponse` rejects a non-finite embedding at
construction, so the `nan`/`inf` class two sibling repos hit today cannot reach
this writer. A measured-clean axis is worth a test, not a sentence in a memory
file.

**Why this work, this session:** the repo had zero open issues, so the hunt was
the work, and the surface was the PR this run merged during Phase A.

**Open questions / blockers:** none.

**Also swept and empty, recorded so it is not re-hunted:** #163's stdout/stderr
AST scan covers `prompt_regression` and `scripts`, there are no Python files
outside those two roots, and none of the spellings it cannot see
(`traceback.print_exc`, `os.write`, `logging`, `sys.__stdout__`, `from sys import
stdout`) appears anywhere. The enumeration gap is theoretical here.

---

## 2026-09-10 — the validator justified itself by naming a bug in its sibling (#167)

**Focus:** `prompt-snap run`, and the id-uniqueness rule that lived only in
`validate`.

**What got done.** `validate.py`'s module docstring explains why it carries a
`duplicate_id` check, and in doing so states a live defect in another module:
"the run path silently key-collides on identical `Snapshot.id` across files, so
surfacing those at validate time saves a separate audit." `run` is the path CI
executes. `Snapshot`'s own docstring says the id "should be unique within a
repo's snapshot directory" — an operator obligation with no check where it
matters. And nothing makes `validate` a prerequisite: `run`'s hint pointing at
it only fires when a snapshot *fails to load*, and a duplicate id loads fine.

The control is what made the severity legible. With **distinct** ids and one
candidate, the second snapshot is correctly reported `skipped` with "no
candidate supplied". With a **duplicate** id it is *evaluated* — so the
collision converts an honest "you did not test this" into a verdict computed
against another snapshot's candidate. Measured through the CLI, the third
scenario is the one worth the change: a renamed copy produced `verdict=pass`,
`cosine=1.0`, **exit 0**, for a snapshot that received no candidate of its own.
A green CI run reporting two snapshots tested when one candidate was supplied.

That is precisely the silently-clean report D-010 established `run` must not
produce, and the collision defeats D-010's own mechanism:
`consumed.add(snap.id)` marks the key *used*, so the orphan-candidate detector
sees nothing wrong. A dedupe set keyed on a field that turns out not to be
unique launders the very condition it tracks.

**The answer was already in the repo.** `ErrorEntry` exists for a snapshot that
errored "before a `DiffResult` could be produced ... rather than a synthetic
`DiffResult` that would fabricate numbers", is counted in `failed` so the run
exits non-zero, and carries into the HTML artifact so the report cannot read
"all pass". So no new verdict value, no README table change, and no decision to
record — the shape had already been argued for; the only question was whether
anything routed to it.

The rule now lives once, in `validate.FirstSeenIds`, driven per file by both
walkers. An accumulator rather than a pass over the whole list, because both
callers walk sorted and act on each file as they reach it — so "first seen" has
to mean whichever came first in that walk, and collecting up front would let the
two sides disagree about which file is the shadow. A test asserts they emit the
byte-identical sentence. Uniqueness deliberately does not go in
`Snapshot.__post_init__`: it is a property of the directory, and the dataclass
cannot see its siblings.

**One assertion worth isolating.** `verdict == "error"` is not enough. The
neighbour that relabels the row but still computes the cosine passes it; only
the separate `cosine is None` assertion catches that, and it is 2 red on its
own. The "no fabricated number" claim needs its own line.

**Why this was prioritized.** The priority tier was already worked this run, so
selection rotated to the next non-tier repo in build sequence, which had zero
open issues.

**Open questions / blockers:** none. Noticed and deliberately not filed on
speculation: `load_snapshot` does `data.get("schema_version", SCHEMA_VERSION)`,
defaulting a *missing* version to the supported one rather than abstaining. That
is a separate question about what an unversioned file means, and #165 has just
settled the neighbouring rule.

## 2026-09-11 — two README run tables, neither pinned (#169)

**What got done.** The README shows `prompt-snap run`'s output twice — once in the
feature narrative and once opening the CLI-tour fence — and neither was pinned. One
had already drifted: its header read `total=2 failed=1 skipped=0` where the tool
prints `... unmatched=0`. The field was added and only one copy was updated, so the
README showed two different "same results".

Two prose claims would each have caught it, and each covered a smaller scope than it
reads as. The sentence "Every verdict, cosine and count in the block above is the
tool's actual output, pinned by `tests/test_readme_cli_tour_examples.py`" was true
only after that module's slice boundary, which started at `"# Ad-hoc diff"` — after
the `run` demonstration opening the same fence. I widened the slice rather than
narrowing the sentence.

And the one test named for the cross-block check did not make it.
`test_the_pass_cosine_is_the_same_number_the_run_table_reports` ran `diff`, never
`run`, never parsed a table, and finished with `assert "0.806" in
README.read_text()` — the substring anywhere in a 400-line file, which four separate
mentions satisfy. Its docstring says it exists "so a future edit to either cannot
silently make them describe different runs". I made that edit: rewrote **both** run
tables to `0.900`, left every `diff` example's `0.806` alone, and the whole suite
stayed green at 683 passed. It is 2 red now.

The fix discovers the population instead of listing it — every run block is located
by the header signature the tool itself prints, so a third block is covered
automatically. It compares the header's field *set* as well as its values, because
the original drift was a missing field and a cosine-only comparison is green on
that; both shapes have their own arm rather than one standing in for the pair. And
one parser serves both the CLI output and the README blocks, so the README side
cannot quietly accept a shape the tool never emits.

**A correction to my own work.** I wrote `1144 passed` into the issue body's
falsification block when the measured number is 683 — a placeholder that survived
into a filed report. Corrected in place with a note on the issue. The result was
unchanged, but a number nobody measured is exactly what this repo exists to prevent,
and it does not get a pass for being in prose rather than in a table.

**Two things measured clean, recorded so the next hunt reads them as answered.**
`docs/demo-artifacts/regression_demo.html` differs from the committed
`docs/regression_demo.html` by three `.error` CSS rules — and it is genuinely
gitignored and untracked, so it is local scratch rather than a stale committed
artifact, and `capture_demo.py`'s "(gitignored)" comment is true. And
`test_regression_demo_snapshot.py` already runs the render script and compares
byte-for-byte, which is the stronger lock shape; the gap here was only on the CLI
table axis.

**Why this was prioritized.** `prompt-regression-suite` has no open issues at all,
so the work came from hunting, and the README's own claim that its numbers are "a
tested artifact rather than prose to hand-sync" was the thing worth testing.

**Open questions / blockers:** none.

## 2026-09-21 — Issue #171: the guard walked one of the lookup's two namespaces
**Duration:** 8 min (measured) · **Branch:** `session/2026-09-21-0806-issue-171`

**How it was found.** prs had no open issues, so this was hunted from #167 — the
most recent fix, which gave `run` the directory-level uniqueness rule for
`Snapshot.id`. That guard is correct and complete *for ids*. The lookup it
protects reads two namespaces:

```python
if rel in candidates:          ...
elif snap.id in candidates:    ...
```

So the property `run` actually depends on is that no candidate key is claimed by
two different snapshots. The guard was applied to one namespace of two.

**And the overlap is by design**, which is why it is easy to miss: the README
documents keying candidates by path *or* id as a convenience, and `Snapshot.id`
is validated only as a non-empty string. Nothing keeps an id from looking like a
path.

**The table reproduced #167's own table exactly.** Control: distinct ids,
`b.yml` honestly `skipped`. Collision: `fail` at cosine 0.000. Collision with a
copy: **`pass`, cosine 1.0, exit 0** — the silently-clean report #150/D-010 says
`run` must not produce. `validate` called the same directory `ok: True`. The
control is what makes the rest legible; without the `skipped` row the `fail` row
looks like a working detector.

**A judgment call I nearly made quietly.** For an id/id collision, walk order
decides which file is the shadow. For an id shadowing a *path*, it must not — a
relative path is a file's identity, unique by construction and unchangeable
without moving the file, while an id is operator-chosen metadata. I only saw
this because I measured *both* directions (`b.id == a.rel` and `a.id == b.rel`)
and found them symmetric; the order-dependent neighbour goes red on exactly the
"id shadows a later path" case. Recorded as D-011 rather than settled in a
comment.

**Broadening a stable code rather than adding one.** `FINDING_CODES` is
JSON-routable and locked against both the module docstring and the README.
#133's precedent is that a new code exists when an operator routing on it needs
to fix a different *kind* of problem — and here the fix is the same either way:
rename a `Snapshot.id`. So one code, two reason strings, and the code list is
unchanged.

**Anti-vacuity.** 7 arms red at the pre-change sha, 3 green — the control, the
self-claim non-collision, and the inert no-arg default. Dropping the
`snapshot_id != where` clause turns two red via the self-claim arm. That is the
third time this run that an arm green on *both* trees was the only discriminator
for a neighbour; they are not filler.

**Suite:** 689 → 699 green. ruff, `ruff format --check` and mypy clean.

## 2026-09-23 — Issue #173: "the one elision" was three
**Duration:** ~7 min (measured) · **Branch:** session/2026-09-23-0750-issue-173

- The README tells the reader the CLI-tour block is the tool's actual output and names one departure from literal — `update`'s `<abs-path>`. Running the documented `run` command shows three: the snapshot paths are absolute where the block shows repo-relative ones, and each row carries a detail line the block omits.
- The repo already knew about the second one. `tests/test_readme_run_tables.py` compares basenames, with a comment saying the CLI resolves to an absolute path and the README shows the relative one — a lock compensating for an elision the prose three sections down denies exists.
- Fixed the paragraph to enumerate all three with reasons, and added a lock that *derives* the elision set by diffing real output against the block rather than trusting the list. It runs in both directions: an elision that disappears makes the paragraph over-stated and reddens it.

**Why this work, this session:** the repo had no open issues, and running a documented command and diffing its output against the fence that quotes it is the cheapest probe available.

**Open questions / blockers:** none.

**Next session:** `stats.py` is the least-worked module and came back clean on this pass; the one oddity is `_hist` tie-breaking on `str(key)`, which orders the int-keyed slot-count histogram lexicographically — reachable only at ten-plus structured slots with tied counts, and the docstring declares the rule, so it was not filed.

## 2026-09-24 — Issue #175: a near miss no longer reads "cosine 0.850 below threshold 0.850"
**Duration:** ~7 min · **Branch:** `session/2026-09-24-0741-issue-175` · **Decision:** D-012

- `diff_response` decides pass/fail at full float precision and explained the decision at a fixed three places, so a near-threshold failure published a note that contradicted itself. That is the ordinary shape of a marginal regression, and the moment an operator reads the note most carefully. The guard was never wrong — only its explanation — which is why 704 tests stayed green over it.
- `render_comparison` now widens from three places only while the two values render identically, and always returns both sides at the same precision. The rule is on the rendered strings rather than on a width: `.6f` merely needs a tighter margin to collide.
- Four surfaces render the pair and all four go through the helper. The clearest is the per-snapshot tolerance note, which fires under `snapshot.tolerance != threshold` — the inequality is established one line above the rendering, so at three places it could describe an override that changes nothing.
- The CLI's `cosine: … (threshold …)` line is deliberately excluded, and that exclusion is written as a test rather than a comment, so it fails loudly if the asymmetry it depends on is ever removed.

**Why this work, this session:** the portfolio's entire non-gated backlog was cleared earlier in this same run, so this was hunted. It came out of re-running the previous session's fixed-decimal sweep **by column instead of by repo** — which also turned up `chunking-strategies-lab#198`, filed not worked.

**Open questions / blockers:** none. The README's CLI tour output is byte-identical on all three pinned lines and the tracked demo report regenerates with zero diff.

**Next session:** the transferable finding is about my own testing, not the code: a pairwise sweep where one side is always the "interesting" one walks half the population. The neighbour that widens only one side passed all 42 arms until a reversed-orientation sweep and a structural same-precision arm were added.

---

### 2026-09-25 — #177: the exclusion that #175 wrote down was wrong twice

This morning's Phase A merged #175, which routed four surfaces through one
comparison renderer and deliberately left a fifth out — the CLI's `cosine:
… (threshold …)` line — with a two-clause reason recorded in the architecture
doc and held by a test.

Both clauses are false. "Trailing zeros keep them from ever reading as the same
number" holds only while the threshold has fewer than four decimals, and
`--threshold` takes any float. "The sentence asserts no ordering" is true of the
sentence and false of the output, because the verdict is printed on the line
directly above it.

The surprise was that the line was already broken at the *default* threshold, by
a mechanism neither the decision nor my own issue named: `0.8500` and `0.85` are
different strings that read as the same value, so a `fail` verdict sat above a
pair saying "0.85 is below 0.85". The old test could not see it because it
asserted the two strings *differ* — the wrong thing to assert. What matters is
whether the pair agrees with the verdict.

That old test was one call at `0.85` behind a docstring claiming a universal.
Its replacement is a seven-threshold table plus a structural same-precision arm,
and the two turn out to be exactly complementary against the old code: each one
catches the cases the other misses, and neither covers the table alone.

Routing the line also tried to re-run a regression from another repo — the
shared renderer hardcoded three decimal places, and this line publishes four, so
the first attempt republished the README tour's `0.8058` as `0.806`. A
byte-exact README lock caught it. The width is now a required argument.

Published output does move: the measured cosine is unchanged, and the threshold
gains trailing zeros, which is the same-precision rule doing its job. The README
tour and both locks that covered that line are updated.

## 2026-09-28 — Issue #179: a value beside its own verdict
**Duration:** ~18 min · **Branch:** `session/2026-09-28-0852-issue-179`

- The `run` command's JSON published `round(cosine, 4)` beside an unrounded
  `threshold`, so a consumer re-deriving the comparison from the row got the
  opposite of the `verdict` field sitting next to it. The text table showed one
  number with two verdicts in adjacent rows of a single table.
- Neither was reachable by #175's or #177's population arms: both require a
  threshold to be in the string, and this surface has none — and the JSON half
  was a `round()` in a dict literal, which no f-string walk can see.
- On the machine surface the fix is to stop rounding rather than to render
  better; on the text table it is a band rule per row against that row's own
  threshold, because per-snapshot tolerances make two rows showing one cosine
  with different verdicts correct.

**Why this work, this session:** found by hunting this session's own Phase A
merges — #178 had landed ninety minutes earlier, and the question was what its
decision said it was *not* covering.

**Open questions / blockers:** none. A `threshold` column for the text table is
deferred; it would change a surface four README locks pin.

**Next session:** this repo has no other open issues.

## 2026-09-29 — #181: a configured operand was republished as a number nobody set (~9 min)

Found by transferring `llm-eval-harness`#257 / D-029, shipped seventy minutes
earlier in the same run — and the transfer **falsified that decision's stated
scope**.

`render_comparison`'s loop stops as soon as the two rendered strings differ.
That is D-012's contract and it is right for an ordering. It says nothing about
whether either number survives the trip, and every threshold this package
compares against is configured: `--threshold` and `--warn-band` are `type=float`
with no width constraint, and a per-snapshot `tolerance` comes from YAML. A run
gated at `0.85004` published `threshold 0.8500` on the CLI line — the one surface
a reader copies a number back *out of* into the flag.

This is not the collision #175/#177 fixed. That one is two equal renderings of
two different numbers; this is two unequal renderings, each of a number nobody
configured. The ordering reads correctly and the policy is misstated, so no
assertion that the two are distinct can fire.

**The finding is `diff.py:813`.** leh's D-029 ships `exact_other` alone and its
docstring says there is "deliberately no `exact_value`" because "`value` is the
measured side at all six call sites". True there, false here: the tolerance note
compares `snapshot.tolerance` against `threshold`, neither measured, and at
`0.8500001` / `0.9000001` it published "per-snapshot tolerance 0.850 overrides
run threshold 0.900" — both numbers wrong, in the one sentence that tells an
operator which of their values won. The asymmetry over there is a fact about that
repo's call sites, not about the class.

**The exact-by-accident trap fired twice in one day, and the second time I walked
into it knowingly.** The end-to-end tolerance arm used `0.8500001` /
`0.9000001` — where both values need seven places — so marking only `other` made
`value` exact for free, and the arm stayed green against the one-flag neighbour.
I had already written the *unit* arm on the separating pair and left the
end-to-end one on the accidental one. The repair is two fixtures, not a better
one: no single pair can separate both directions, because each leaves the other
flag satisfied without asking.

Also decided by measurement rather than reflex: leh's `render_configured` is
**not** ported. #175/#177/#179 already routed every threshold rendering here, and
exactly one fixed-width interpolation survives — a bare measured cosine with no
verdict beside it. Porting a sibling's helper would be a guard with no harm to
name, and an arm pins the survivor list so a new inline spec fails here instead.

Recorded as D-015.

## 2026-09-30 — Issue #183: each subcommand's text-arg errors name its own flags
**Duration:** ~3 min · **Branch:** session/2026-09-30-0828-issue-183

- `diff --candidate x --candidate-stdin` told the operator to "pass --canonical OR --canonical-stdin", flags `diff` doesn't have, because the helper shared with `update` hard-coded `update`'s flags (and `diff`'s noun). The helper now takes the caller's flag and noun, and an arm ties each call site's flag to the option it reads.

**Why this work, this session:** found by trying flag combinations across the portfolio's CLIs.

**Open questions / blockers:** none.

**Next session:** none queued.

## 2026-09-30T09:40:28Z — #185: two README commands left files in the checkout

The README's HTML-report example (`--out report.html`) and the CLI tour's
`update` step (which copies a snapshot to `./creative_kite_v1.copy.yml` and
rewrites it) both wrote into the repo root. Nothing ignored those files, so
following the README and then `git add -A` would commit them. An earlier fix
(#138) moved the tour's copy away from the committed fixtures, which was right,
but the copy still landed inside the checkout. Both now write under `/tmp/`, and
the README path test gained a second half: every `--out` value and every `cp`
destination in a shell block must be under `/tmp/`.

## 2026-10-01 — Issue #187: --warn-band ≥ 1 exits 2 in run, and every run row shows the effective threshold
**Duration:** ~4 min · **Branch:** session/2026-10-01-0840-issue-187

- `run --warn-band 5` produced one error row per snapshot and exited 1, which CI reads as "regressions found". `diff` exited 2 for the same input. A warn band at or above 1 can't let any snapshot pass, so both commands now refuse it as a config error. Below 1, #85's per-row handling stays.
- The skipped and error rows in `run --format json` published the run's threshold even when the snapshot's own tolerance was in force. They now use `resolve_effective_threshold`, the same definition `diff_response` applies. 10 new tests; three revert probes all red.

**Why this work, this session:** found by this run's hunt; it's a sibling surface of D-015/#181.

**Open questions / blockers:** whether to also bound `warn_band >= --threshold` needs a decision. It doesn't fail every snapshot, so it was left out.

**Next session:** none queued.

## 2026-10-01 — Issue #189: atomic_write_text honours the umask and keeps the target's mode
**Duration:** ~3 min · **Branch:** session/2026-10-01-0852-issue-189

- `atomic_write_text` created its temp file through `NamedTemporaryFile`, which is always 0600. `os.replace` carried that mode onto the target, so with umask 022 a new snapshot or `--out` report came out 0600, and `prompt-snap update` rewriting a committed 0644 snapshot left it 0600. The temp file is now created with `O_EXCL` and mode 0o666, so the kernel applies the umask. When the target already exists, its mode is copied onto the temp file before the rename. The name cap, surrogate handling, fsync and cleanup are unchanged. A new test module checks umask 022, 077 and 002, overwrites of 0644, 0600, 0640 and 0664, and `save_snapshot` as a real caller. Suite went from 973 to 984. Restoring the old helper turned 7 tests red.

**Why this work, this session:** portfolio-ops#81 measured the same defect in every atomic-write helper in the portfolio.

**Open questions / blockers:** none.

**Next session:** none queued.

## 2026-10-02 — the test session fails if any test rewrites a committed file (portfolio-ops#79)

Ported from python-async-llm-pipelines#115, where a test overwrote a committed
artifact on every CI run. The overwrite only happened on Linux, so nobody
noticed. `tests/_committed_files_guard.py` records a hash of every git-tracked
file when the session starts and fails the session if any changed or
disappeared. It covers every tracked file, not only `docs/`, because committed
outputs live in different places in each repo and no current test writes any of
them. A self-test runs a real inner pytest session in a throwaway git repo
using the same guard file. A test that writes a tracked file fails that
session, a test that deletes one fails it, and a test that writes only under
`tmp_path` passes. Checked here by running a throwaway test that appended to
`README.md`: the session failed and named the file.

## 2026-10-02 — score_semantic_categories refuses a bare string (#192)

`ResponseShape` already refused `semantic_categories="refund"` on the snapshot
path, but the exported `score_semantic_categories` was a second way in. Called
directly with `"refund"`, it scored six one-letter categories with six embedder
calls. It now refuses a bare string before any embedder call, and the snapshot
path is unchanged. 9 new tests.

## 2026-10-02 — a one-word answer no longer passes against any other one-word answer (#195, D-016)

The built-in hash embedder builds word pairs. A one-word text has no pairs, so
every one-word text got the same fallback vector. A snapshot whose answer was
`positive` therefore passed `negative` and `Error:` at a perfect 1.0000. Every
single-word category label also scored identically: the committed demo showed
0.204 three times. Short texts are now embedded as themselves, and longer texts
are unchanged. The model name stays the same, recorded as D-016: changing it
would have made every existing snapshot unusable. The demo page was regenerated;
its categories now read 0.000 and its headline score is unchanged.

## 2026-10-02 — an identical response always passes tolerance 1.0 (#197)

The cosine of a vector with itself isn't always exactly 1 in floating point.
For un-normalized vectors, which a real embedding model often returns, it came
out slightly below 1 about a quarter of the time. So an identical response
failed the strictest setting, documented as "passes only an identical
response", with a note that looked like real drift. Identical vectors now score
exactly 1.0, and every cosine is kept within [-1, 1]. One trap I avoided: a
plain clamp would have turned NaN from an overflowing embedder into 1.0,
because `min(1.0, nan)` is 1.0 in Python. The existing overflow tests caught my
first version doing exactly that. 5 new tests.

## 2026-10-02 — a saved snapshot loads back as itself, NEL included (#199)

Saving a snapshot whose text contained U+0085, a character that often appears
in model output as a mis-decoded ellipsis, wrote it in a form the YAML loader
reads back as a space. The stored canonical text then no longer matched what was
embedded. The writer now checks that its output loads back unchanged, and if not
writes the escaped form. Every other snapshot is written exactly as before.
6 new tests.

## 2026-10-05 — a round-trip test that failed when the clock ticked (#201)

Main went red right after prs#191 merged. The changed code wasn't the cause.
`test_save_snapshot_real_caller_new_and_overwrite` built its sample snapshot
twice, once to save and once to compare against. `created_at` defaults to the
current second, so the test failed whenever the two calls landed in different
seconds. A rerun turned main green. The fix builds the snapshot once. A new
test runs the same body under a fake clock that moves forward a second on every
read; with the old two-call shape restored, it fails. A scan of every test file
found no other test comparing two separately built snapshots, and no other repo
in the portfolio has a wall-clock default.

## 2026-10-05 — warn and fail rows can't share a printed score (#203)

With a warn band, `prompt-snap run` has two cut-offs: the pass threshold, and a
lower warn floor that separates "warn" (doesn't fail the run) from "fail". The
table only made sure a printed score was on the right side of the pass
threshold, so a warn row and a fail row could both show `0.800`. The floor
itself appeared nowhere in the output, and it was computed with a float
subtraction that sometimes landed a hair off the documented value. The floor is
now computed exactly, shown in the fail note, the HTML report and the JSON, and
the printed score is widened until it reads on the right side of both
cut-offs. I quoted an unverified "48 pairs" figure in the issue and corrected it
to my own measurement.

## 2026-10-06 — the demo's third stage says what it shows (#205)

The demo's third stage was labelled "--threshold 0.9 (benign drift → fail)",
and a comment said the tight threshold turned a pass into a fail. It does not:
the example snapshot sets its own tolerance, which overrides the threshold
(the output's own notes line says so), and the example text is a rewrite that
fails at any threshold. The labels now describe that. The stage also treated
any non-zero exit as the expected failure, so a run that crashed or could not
find its snapshot still reported success. It now requires an actual failing
verdict.

## 2026-10-06 — update refuses a baseline that fails its own checks (#207)

`prompt-snap update` saved any new canonical text, even one missing the
structured values the snapshot itself requires. The resulting baseline failed
a diff against its own text, so every later run of it was red. `update` now
checks the new text against the snapshot's declared slots first and refuses,
naming the missing ones, without writing anything. Two older tests that
happened to re-baseline with text lacking those values now use text that has
them.

## 2026-10-07 — snapshots accept an unquoted created_at (#209)

A hand-written snapshot with `created_at: 2026-05-18T16:10:00Z` (no quotes)
was rejected outright, because YAML turns an unquoted timestamp into a date
object and the loader insisted on text. The loader now converts it to the
same UTC string the tool writes itself, exactly as it already did for an
unquoted schema version.
## 2026-10-07 — number slots read whole numbers (#211)

A whole-number slot read "3.5 days" as 5 and passed, and "1,000" came out as 0
for any numeric slot. Numbers are now read as complete tokens: "1,000" is a
thousand, and "3.5" in a whole-number slot is flagged as the wrong type
instead of quietly passing.
## 2026-10-07 — slot extraction isn't thrown off by Turkish "İ" (#213)

The slot extractor located the hint word in a lower-cased copy of the response
and used that position in the original. Lower-casing "İ" produces two
characters, so in Turkish text the position drifted and the wrong number or
sentence was extracted. It now searches the original text directly, ignoring
case.

## 2026-10-08 — a slot hint containing "İ" is found again (#215)

The fix for #213 searched the response without lower-casing it, but the slot's
description was still lower-cased first. Lower-casing "İ" produces two
characters that a case-insensitive search never matches back to "İ", so a
description such as "İade" or "İstanbul" was never found, even when the
response used that exact word. The number slot then fell back to the first
number in the response and the string slot reported missing. The description
is now used as written.

## 2026-10-08 — a number glued to a unit isn't read as part of itself (#217)

The slot extractor read "2.5mg" as 2, "1.5x" as 1 and "1,000kg" as 1, and
passed the slot. The pattern required a word boundary after a number, and when
a unit was glued on, it settled for the longest prefix that ended on one.
A plain "30mg" already extracted nothing. The decimal and grouped forms now
behave the same way: the slot reports missing instead of a wrong value. A
brute-force comparison over 2.4 million short strings showed the new pattern
only ever drops a match, never adds or changes one.
## 2026-10-08 — saving to a symlink updates the file it points at (#219)

The helper that saves snapshots and reports safely (write a temporary file,
then swap it into place) swapped it onto the symlink itself when the save
location was a symlink. The link turned into an ordinary file, and the file it
pointed at was never updated — so `prompt-snap update` on a snapshot linked
from a shared folder quietly forked it. A plain save writes through the link,
and now this helper does too. Ordinary paths behave exactly as before.

## 2026-10-08 — an absurdly large number in a snapshot is a clean error (#221)

A snapshot with a 400-digit whole number as its tolerance, temperature or an
embedding value crashed `validate`, `stats`, `diff` and `run` with a Python
traceback. Converting such a number to a decimal raises an error instead of
producing "infinity", so the existing "must be finite / in range" checks never
ran. The schema now reports it as an ordinary validation error naming the
field, so `validate` lists it and the other commands exit 2 with a message.

## 2026-10-08 — an impossible date in a snapshot is a parse error, not a crash (#223)

A hand-written snapshot with an impossible date such as `created_at:
2026-02-30T10:00:00Z`, or a whole number thousands of digits long, crashed
`validate`, `stats`, `diff` and `run` with a Python traceback. The YAML library
reports these with a general-purpose error rather than its own error type, so
none of the existing "invalid YAML" handling caught them, and `validate` lost
its report for every other file in the folder too. Snapshot files are now
parsed through one helper that relabels those errors as YAML errors. `validate`
lists the file as unparseable, and the other commands exit 2 with a message.

## 2026-10-09 — String slots report the whole sentence (#225)

When a response has no quoted value for a text slot, the tool reports the
sentence around the slot's keyword. It treated every full stop as the end of a
sentence, decimal points included, so "allows 3.5 days" came back as "allows
3.". Question marks, exclamation marks and non-English full stops were never
treated as an ending, so the previous sentence was included as well. A sentence
now ends at a terminator followed by a space (or at a Chinese/Japanese full
stop), using the same per-script list as the other repos.

## 2026-10-09 — A candidate the embedder cannot encode is a clean error (#227)

A candidate answer containing a broken Unicode character, either from an
escape in the candidates file or from a non-UTF-8 byte on the command line,
crashed the embedder with exit 1. In this tool exit 1 means "regression
found". The candidates loader and the `diff`/`update` text arguments now reject
such text with an error that names where it is, and exit 2.

## 2026-10-09 — The README's failing-diff example matches the real output (#229)

The README's command tour claims to show the tool's real output, but the
failing `diff` example left out two of the five lines and cut a third short.
Its test only checked that some text appeared, and the shortened line still
matched. The example now shows exactly what the tool prints, and the test
compares the documented lines against real output, line for line.

## 2026-10-12 — Over-nested snapshot or candidate files are reported, not a crash (#232)

A snapshot file nested a thousand levels deep crashed `prompt-snap validate`
with a Python recursion error, and lost the whole report. A deeply nested
candidates file did the same to `run`, in one case while just trying to print
the bad row. Both are now reported as parse errors: `validate` lists the bad
file and still checks the others, and `run` exits 2 naming the line.

## 2026-10-12 — `diff` output can't show one score for a warn and a fail (#231)

With a warn band, `prompt-snap diff` decides between "warn" and "fail" at a
second boundary, the warn floor. Its output rounded the score without
considering that floor, so a warn result and a fail result could print the same
score. The fail output even contradicted its own note. A fix earlier this
month (#203) handled the run table, HTML and JSON, but not this text. `diff`
now prints the score precisely enough to land on the right side of the floor
and states the floor. The README examples were updated to match.

## 2026-10-12 — Apostrophes no longer fake a quoted answer (#235)

For a text slot such as the plan name, the checker looks for a quoted value
in the answer. It treated any two apostrophes as quotes, so in "I don't know
the policy and I can't say" it found "t know the policy and I can" and
counted the slot as answered, and the regression check passed. A single
quote now only counts when it sits at a word boundary on both sides, so
contractions and possessives are ignored while real quotes like 'Pro' still
work.

## 2026-10-12 — One snapshot named twice in the candidates file is an error (#237)

A row in the candidates file can name its snapshot by file path or by id. If
one snapshot was named both ways, only the path row was used. The other was
reported as matching no snapshot (untrue), and with the flag that tolerates
unmatched rows, its answer was silently ignored, even when it would have
failed. That is now a clear error naming both rows, the same as a repeated key.

## 2026-10-12 — Slot sentences end at a closing quote or bracket too (#239)

When a text slot falls back to "the sentence containing the keyword", the
checker found sentence ends only where a full stop was followed by a space. A
sentence ending in `.)` or `."` didn't count as ending, so the slot value
pulled in the previous sentence too. Closing quotes and brackets after a full
stop now end the sentence, using the same list the RAG kit settled on.

## 2026-10-13 — A candidate containing a Unicode line separator is read, not refused (#241)

`prompt-snap run` cut the candidates file into rows at every character Python
treats as a line break, including three (U+0085, U+2028, U+2029) that JSON
allows inside a string and Python's own JSON writer leaves in place. A valid
row whose candidate text contained one was cut in half and refused as invalid
JSON. Rows are now split on newlines only, so the text is diffed as written.

## 2026-10-13 — A setting written twice in one snapshot is an error, not a silent pick (#243)

If a snapshot file set the same thing twice — say a `tolerance` line added at
the top while the old one was still at the bottom — the YAML reader quietly
kept the last one. `validate` called the file clean and `run` could pass a
response against a tolerance the other line contradicted. The same happened to
a candidates row with two `candidate` fields. Both are now reported as parse
errors that name the repeated key; YAML merge overrides still work.

## 2026-10-13 — An odd character inside a snapshot no longer crashes `run` (#245)

A snapshot file can spell a character with an escape such as `"\ud800"`. That
particular one is half of a character pair and has no valid encoding. `validate`
accepted it. If it was in a semantic category label, every `run` and `diff`
crashed while scoring the label and exited 1, which reads as "regressions
found". If it was in the snapshot id, the HTML report crashed while being
written. Category labels like this are now a `validate` finding and an exit-2
error, the same rule that already applied to candidate answers. Report files
written with `--out` now escape such characters the same way the terminal
output already did, so the report still gets written.

## 2026-10-13 — No warn floor on a row whose warn band was refused (#247)

If a snapshot's own tolerance is at or below the warn band, the checker
refuses to compare it and marks the row as an error ("warn_band must be <
effective_threshold"). The JSON output still gave that row a warn floor of
0.0, which describes the collapsed band the error is refusing, and no verdict
was ever decided against it. A skipped row for such a snapshot showed the same
0.0. Those rows now show no floor (null), the same as a run without a warn
band. Every other row keeps its floor.

## 2026-10-13 — The HTML report shows what the run did not compare (#249)

With the flag that tolerates unmatched candidate rows, a run can check only
some of its snapshots and throw away a candidate whose key matches nothing.
The text and JSON outputs say so (`skipped=1 unmatched=1`). The HTML report,
which is the file CI uploads, left both out and read as a complete, clean
run. It now shows a skipped count and an unmatched count in the header, plus
lists of the skipped snapshots and the unmatched keys, but only when there
are any. A run with nothing left out produces the same HTML as before.

## 2026-10-14 — A snapshot stored with an all-zero embedding is now rejected (#251)

A snapshot whose stored embedding was all zeros (or numbers so tiny their
squares round to zero) passed `validate`, but every comparison against it
scored 0 and failed, even the snapshot's own answer compared with itself. A
broken baseline looked like a regression with no hint of the cause. It is now
a schema error, just like a NaN in the embedding: `validate` lists it and
`run`/`diff` stop with exit 2 and name the field.

## 2026-10-14 — `validate --help` names every finding code (#253)

When `unreadable` became a `validate` finding code (#133), the list of codes
was updated and locked in the module's docstring and in the README. Two other
places also list the codes, and they kept the old five: the `prompt-snap
validate --help` text and `docs/architecture.md`. An operator reading `--help`
to decide what to route on in the JSON output never learned that `unreadable`
exists. The architecture doc also said `stats` quietly skips a snapshot file it
cannot load. It doesn't: `stats` stops and exits 2. The help text is now built
from the code list itself, the doc is corrected, and tests tie both to the list.

## 2026-10-15 — The embedder-mismatch error names the CLI flag (#255)

When a snapshot was embedded with a different model than the one doing the
comparison, the error said "pass force=True to override". That is how you
spell it when calling the Python function. `prompt-snap run` and
`prompt-snap diff` printed the same sentence, and on the command line there
is no `force=True`. The switch is `--force-embedder`, and typing what the
error said gave a usage error. The message now names both:
"pass force=True (CLI: --force-embedder) to override". The two README copies
of the message were updated to match, and a test checks they stay identical
to the live text.

## 2026-10-15 — The dimension-mismatch hint is now a command that works (#257)

When a snapshot's stored embedding has a different length than the current
embedder's output, the error told the operator to re-embed with
`prompt-snap update --force`. Typed as shown, that stopped with a usage error,
because `--snapshot` is required. Adding `--snapshot` led to a second error
saying the canonical text "was empty", even though no text had been passed at
all. The hint now gives the full command, `prompt-snap update --snapshot
<file> --canonical-stdin --force`, and says to pipe in the snapshot's own
canonical text. When neither `update --canonical`/`--canonical-stdin` nor
`diff --candidate`/`--candidate-stdin` is passed, the error now names the
missing flag.

## 2026-10-15 — The architecture doc's CLI synopsis matches the CLI (#259)

The command summary in `docs/architecture.md` showed `run`, `update` and
`diff` taking positional arguments. None of them do: each takes flags
(`--snapshots`/`--candidates`, `--snapshot`/`--canonical`,
`--snapshot`/`--candidate`). Typing any of those three lines as shown got a
usage error. The doc also quoted an `update` refusal message the CLI never
prints. The summary now shows the real flags and the real message. A test
checks each line against the CLI's parser and checks the quote against what
`update` actually prints.

## 2026-10-15 — A misspelled top-level snapshot key is now an error (#261)

An unknown key inside a snapshot's `prompt`, `response_shape` or `canonical`
section was already rejected, but an unknown key at the top level was quietly
thrown away. `tolerance` lives at the top level. So a snapshot that said
`tolerence: 0.95` passed `validate`, and `run` gated it at the ordinary run
threshold. A bar the author meant to raise was silently ignored, and a
candidate that should have failed passed. Unknown top-level keys are now a
schema error that names the key. `docs/schema.md` also lists `tolerance` in its
table now; it was missing before.

## 2026-10-16 — "aren’t allowed" reads as a no, however the apostrophe is typed (#263)

The yes/no slot extractor recognises negations like "isn't allowed", but only
from a short list of contractions typed with a plain apostrophe. Text that
used the curly apostrophe most AI models produce, or contractions like
"shouldn't", was read as a yes. Any "n't" contraction is now a negation, with
any of the common apostrophe characters.

## 2026-10-16 — The HTML report refuses a single name where it needs a list (#265)

The HTML report takes lists of skipped snapshots and unmatched keys. Passing a
single name as a plain string was treated as a list of letters, so the report
said "9 skipped" and listed each letter. That is now refused with a clear
error, the same way the semantic-category scorer already refuses it.

## 2026-10-19 — A huge embedding on one side is an error, not a 0.0 score (#267)

When an embedding's numbers are so large that squaring them runs past the
float range, the similarity score is meaningless. #97 already turned that into
a clear error when both vectors were huge, but when only one was, the maths
came out as a plain 0.0 instead. So a snapshot stored with such a vector
passed `validate`, then failed against its own text with "cosine 0.000", and a
custom embedder returning big vectors failed every row with a note that looked
like real drift. Now the score is treated as broken whenever either side
overflows, which raises the existing error. `validate` also refuses a stored
vector like that, naming the problem.

## 2026-10-19 — A bad byte piped into stdin is a clear error, not a crash (#269)

#227 made a text with no UTF-8 form a clean usage error (exit 2) for both the
command-line and the piped-in forms. But Python reads piped input strictly,
unlike command-line arguments. So a byte that isn't valid UTF-8, sent into
`diff --candidate-stdin` or `update --canonical-stdin`, crashed while the
input was being read, with a traceback and exit 1, the code that means "a
regression was found". It now exits 2 with a message naming the flag, the
byte, and its position. The old test had given the code text that was already
decoded, so it never tried the real read; the new tests send real bytes.

## 2026-10-20 — A vanishingly small embedding is refused, not scored wrong (#272)

#251 refused a stored embedding whose size works out to zero, and #267
refused one so large that squaring it overflows. Between those two there is a
range of tiny but nonzero sizes where the computer keeps only a few digits, so
the similarity score can be off by up to about 30%. The kite example, scaled
down into that range, passed `validate` and then failed against its own text
at cosine 0.81. `validate` now refuses such a vector with a message naming the
problem. The cutoff is the smallest full-precision float, and a sweep showed
scores are exact to rounding on its safe side.

## 2026-10-20 — A candidate keyed by a duplicate snapshot's own path is not "unmatched" (#271)

When two snapshot files share an id, `run` reports the second one as an error
and moves on. It moved on before recording that the second file's candidate
row had been matched. So a candidate keyed by that file's own relative path,
which is exactly the spelling the hint asks for, was reported as "matched no
snapshot". Without `--allow-unmatched-candidates` that error stopped the run
with exit 2 before the real cause, the duplicate id, was ever printed. With
the flag, the same file showed up as both an error and an unmatched key. The
row is now recorded as matched, so the run reports the duplicate id once and
exits 1. The duplicate file's candidate is still not compared, and a key that
really matches nothing is still refused.

## 2026-10-21 — A tiny candidate embedding can no longer make a drifted answer pass (#277)

#272 refused a stored embedding so small that the computer keeps only a few
digits of its size. The candidate's embedding comes from the embedder at diff
time, though, and was never checked. The note on #251/#272 said that side
"fails closed", which is true for an all-zero vector but not for a tiny one.
There the size came out too small, the score came out too high, and the
cap at 1.0 hid it. A "30-day" answer against a "14-day" snapshot scored a
perfect 1.0 and passed. The similarity function now scales such a vector up
before measuring it, which doesn't change the true score, so the same answer
scores 0.82 and fails. An all-zero vector still scores 0 and fails, and the
huge-vector error from #267 is unchanged.

## 2026-10-21 — `validate` flags a snapshot that fails against its own canonical (#276)

#207 stopped `update` from saving a canonical text that fails the snapshot's
own structured slots, since such a baseline fails every diff against itself.
Two other routes into that state stayed open: editing the YAML by hand (which
`update`'s own error message suggests) and the library `save_snapshot`. In
both cases `validate` said the file was fine. Now `validate` reports it under
a new finding code, `canonical_slots`, naming each failing slot, and
`save_snapshot` refuses to write one. The check is one shared helper that
`update` also uses. It is deliberately not in the loader, because then
`update` could not open the file it is meant to repair. Four test fixtures
had been writing such snapshots by accident and now give their `plan_name`
slot a description.

## 2026-10-21 — A snapshot too deep to save is refused when it is read (#278)

#232 refused a snapshot nested too deeply to read, but "too deep" meant
whenever Python ran out of stack. Reading costs two stack frames per level of
nesting and writing costs three, so a `prompt.extra` nested 340 to 480 levels
deep loaded, validated and diffed fine, and then `update --force` crashed with
a traceback (exit 1) while saving. A tiny self-referencing alias
(`&a [*a]`) crashed the save the same way. Now there is one explicit limit of
100 levels, chosen so the writer always has stack to spare, and it applies to
both reading and writing. A deeper file, an alias chain that expands past
the limit, or a structure that contains itself is a `parse` finding in
`validate` and exit 2 elsewhere, and `save_snapshot` refuses to write one.

## 2026-10-21 — A huge but finite `--pause-seconds` no longer crashes the demo capture (#279)

#140 made `scripts/capture_demo.py` refuse a pause of infinity, "not a
number" or a negative value. But Python's `time.sleep` also fails on finite
values that are big enough (about 9.2 billion seconds), so `--pause-seconds
1e10` still got through. The script regenerated the demo report and then
crashed with the same raw error #140 was meant to remove. Pauses are now
capped at one day (86400 seconds, which is still allowed). Anything longer
gets a clean `error:` line and exit code 2 before any stage runs or any
file is written. Normal pauses work exactly as before.

## 2026-10-22 — An empty answer no longer passes against a one-word canonical (#285)

#63 made `run` diff an empty candidate instead of skipping it, so the
empty response would fail. That only held as long as the empty text's
fallback vector never matched a real canonical. It can: the fallback is
slot 0, and about 1 in 128 one-word canonicals ("close", "people",
"ballot") hash entirely into slot 0. Against those, an empty or
whitespace-only response scored a perfect 1.000 and passed even at
`tolerance: 1.0`. `diff_response` now fails a candidate with no words
against a canonical that has words, whatever the score, and adds a note
to the row saying so. The embedder is untouched, so D-016 stands. A
whitespace-only canonical with an empty candidate still passes, and
every other score is unchanged.

## 2026-10-22 — `update --force` no longer hangs on a snapshot full of YAML aliases (#286)

To catch #199's NEL problem, `save_snapshot` loads both of its candidate
renderings back and compares them. That comparison followed every alias
as if it were a separate copy. A 3 KB `prompt.extra` built from ten
aliases per level, ten levels deep, loaded, validated and diffed in a
tenth of a second, and then `update --force` took over three minutes. The
comparison now remembers which pairs of shared nodes it has already
checked, so each one is compared once: 0.08 seconds. It gives the same
answer as before, so every existing snapshot is written byte for byte as
it was. Some `prompt.extra` values (tuples, `!!omap`, unusual key types)
still don't survive a save and reload, or fail with a raw YAML error.
Those are split out to #288, because fixing them needs a decision between
refusing and normalising those values.

## 2026-10-23 — Inch marks no longer read as a quoted string slot (#290)

#235 stopped apostrophes from counting as quotes, but double quotes were
left alone. So two inch marks made a pair: `Our 12" and 16" pizzas ship
today.` gave ` and 16` as the plan name, and an answer that never named a
plan tier passed the diff. A double quote straight after a digit can no
longer open a quoted value, so that text now reads as `missing`, the same
as `12-inch and 16-inch` does. A real `"Pro"` next to the inch marks is
still read. I only guarded the opening quote. Guarding the closing quote
too would have dropped real values that end in a number, like
`"Plan 2"`.

## 2026-10-23 — `diff_response` rejects a bad run threshold even when the snapshot sets its own tolerance (#292)

`diff_response` only checked the threshold it actually applied. When a
snapshot sets its own `tolerance`, that value replaces the run's
`threshold` first, so a run threshold of NaN, -1 or 5 was never checked.
It just appeared in the row note ("per-snapshot tolerance 0.75 overrides
run threshold nan"). The function now checks the run threshold on entry
and raises the same error it always raised for an out-of-range threshold.
The CLI already refused these values with exit 2, so only library
callers notice the change. A valid run threshold is still overridden by
the tolerance, and the note reads exactly as before.

## 2026-10-23 — a `created_at` at the very edge of the calendar no longer crashes every command (#291)

Since #209, an unquoted timestamp with a timezone in `created_at` is
converted to UTC on load. At the far ends of the calendar that conversion
has nowhere to go. `9999-12-31T23:00:00-05:00` would be in the year 10000
once shifted to UTC, and `0001-01-01T00:30:00+01:00` in the year 0. Python
raised an overflow error that nothing caught, so `validate`, `stats`,
`diff` and `run` all died with a traceback, and `validate` lost the report
on every other file in the folder too. That value is now refused like any
other bad `created_at`. `validate` lists it as a finding for that one file
and still reports the rest, and the other commands stop with a clean error
and exit code 2. Timestamps near the edge that still convert fine, such as
`9999-12-31T23:00:00+05:00`, load as before.

## 2026-10-26 — `'90s`, `'til` and `3½"` no longer read as a quoted plan name (#297)

The string-slot extractor still built a quoted value out of apostrophes
that are not quotes. A word-initial elision such as `'90s` or `'til`
opened a span, and a plural possessive such as `customers'` closed it. So
`back in the '90s our customers' records` read `90s our customers` as the
plan name, and a slot the answer never stated passed. #290's inch-mark
guard only knew plain digits, so `3½" and 5¼"` did the same thing with
double quotes. An apostrophe right before a digit or before a short list
of elided words can no longer open a quote, and a vulgar fraction now
counts as a number for the inch-mark rule. Real quoted values are still
read, including ones that end in "s" like `'Teams'`. One trade-off: a
single-quoted value that starts with a digit, like `'24 hours'`, now reads
as missing. That is the strict direction this extractor is meant to err in.

## 2026-10-26 — a plan-name keyword no longer matches inside `username` (#298)

When a string slot has no quoted value, the extractor falls back to
looking for a word from the slot's description and returns the sentence
around it. That search matched inside other words, so the `name` in
"plan name" was found in `username` and `renamed`. A response that never
mentioned a plan then passed. The search now matches whole words only,
ignoring case and allowing a plural "s", so `plan`, `plans` and
`Plan name` still match. The description words also kept their
punctuation, so the shipped caveat slot looked for `caveat,` and
`fees").`, and those could never match. Punctuation at either end of a
word is now stripped. The number-slot hint search still matches
substrings. That can pick the wrong number (`days` inside `Sundays`) and
is a separate fix.

## 2026-10-26 — `Corp.'s` and `'bout` no longer read as a quoted plan name (#301)

#297 stopped `'90s` and `'til` from opening a quoted value, but it did so
from a short word list. Two other apostrophe shapes still opened a span
that a plural possessive like `customers'` closed. One was a possessive
glued to punctuation, as in `Acme Corp.'s`, `(Jane)'s` and `U.S.'s`. The
other was an elision missing from the list, such as `'bout`, `'round` or
`'cos`. Either way the extractor read `s policy covers our customers` as
the plan name and a slot the answer never stated passed. Now an
apostrophe right after a full stop, a closing bracket or a closing curly
quote can never open a quote, and that rule needs no list. An apostrophe
that starts `'s`, `'ll`, `'re` and similar tails can't open one either.
The elision list grew to cover the common ones as a backstop. Real values
are unchanged: `'Pro'`, `'Teams'`, `('Pro')`, `**'Pro'**`, and single
letters like `'S'`. An elision that is not on the list and follows a
space, like `'nother`, still gets through.

## 2026-10-26 — CJK keywords match inside CJK text again (#302)

#298 made the string-slot keyword search match whole words only, so
"name" no longer matched inside "username". Python counts CJK, kana,
Hangul and Thai characters as word characters, though, and those scripts
put no spaces between words. So a Japanese description keyword like
`プラン名` could never match in `プラン名はProです。`, and a snapshot that
passed before now read its plan name as missing. Each end of a keyword is
now checked on its own. An end written in one of those scripts has no
word boundary. An end in a spaced script still refuses a neighbouring
letter from a spaced script, so `username` and `planet` stay out, while
`plan` inside Chinese text matches. Not fixed here: keywords of three
characters or fewer are skipped, which drops many CJK words (`套餐`).
The number and single-quote rules have the same boundary problem with
CJK (`14日` reads no number), but there the slot fails loudly.

## 2026-10-27 — Number-slot hint words match whole words only (#306)

A number slot picks the number closest to a word from its description.
#298 made string-slot keywords match whole words, but the number search
still looked for the word anywhere, so the hint "days" matched inside
"Sundays", "Holidays" and "weekdays". In "open Sundays 9 to 5 ... a 14.5
day refund window" the slot read 9 instead of 14.5. Since #211 treats a
fractional value in a whole-number slot as a mismatch, that turned a
failing diff into a pass. The number search now uses the same whole-word
pattern and punctuation stripping as the string slots. Across a 470,000-
form dictionary, the shipped hint words matched inside 194 other words
before and 0 after. One trade-off, the same as #298's: "refunded" no
longer counts as the hint "refund".

## 2026-10-27 — Short CJK, kana and Hangul words count as slot keywords (#307)

Slot keywords had to be longer than three characters. That rule skips
"of" and "the" in English, but it also skipped ordinary two- and three-
character words in Chinese, Japanese and Korean (`套餐`, `プラン`,
`요금제`). A slot described with those words never matched, so the
snapshot's own canonical answer failed its slots and could not be saved.
Now a word that starts or ends in one of those scripts counts at two
characters or more. Every other word keeps the old rule, and across
313,489 English dictionary entries no keep-or-skip decision changed. A
single ideograph such as `天` still does not count. Short generic CJK
words now count the way long generic English ones already did. Which
words should count at all is #303, which is waiting on JT.

## 2026-10-28 — Saving a snapshot can no longer produce a file that will not load (#310)

Snapshot settings are checked when a snapshot is created. A setting changed
afterwards, for example a tolerance of 1.5, was saved without complaint, and
the file then failed to load in every command, including the one meant to
repair it. Saving now reads its own output back through the loader before
writing, and refuses with the loader's reason. The file on disk is left
untouched. PR #311.

## 2026-10-30 — A comma decimal no longer passes as its last digits (#315)

A number written with a decimal comma, as in German, French or Spanish
(`14,5 days`), was read as the digits after the comma. An integer slot
got 5 with status `ok`, so a candidate that changed the refund window
from 14 to 14,5 passed the diff. The number pattern only recognised a
comma in a thousands group like `1,000`. Now any digit-comma-digit run
that is not a valid thousands group reads as `missing`, which fails
loudly, the same way a number glued to a unit already does. Thousands
groups, `$1,234.56`, and lists with a space after the comma (`3, 5`)
read as before. Reading `14,5` as 14.5 would be a locale decision and
is not made here. PR #317.

## 2026-10-30 — A read-only snapshot or report is no longer silently overwritten (#316)

Every write goes through a helper that writes a temporary file and renames
it over the target, so an interrupted write cannot leave a half-written
file. A rename only needs permission on the directory, though, so a file
made read-only with `chmod 444`, the natural way to freeze a baseline, was
rewritten anyway: `prompt-snap update --force` reported success, and
`--out` replaced a read-only report. A plain file write refuses in that
case, and the CLI already documented a read-only path as an `error:` with
exit 2. The helper now checks that an existing target is writable before
it starts, so both cases end with `error:` and exit 2, and the file is
left as it was. New files and writable files behave as before. PR #318.

## 2026-10-30 — Every one-number separator now splits like a comma decimal (#319)

#317 stopped `14,5 days` reading as 5, but the number pattern knew only the
comma. Every other mark that writes a decimal point or a digit group still
cut the number in two, and the slot read the nearer half with status `ok`:
`14٫5` (Arabic decimal separator), `14'5`, `14·5`, Swiss `1'250.50`, and
`1 000` written with a no-break or thin space all passed a diff against 14.
The pattern now refuses a named list of these marks, and each mark carries
a comment giving its reason. A run like this reads as `missing`, as `14,5`
already did. Marks that separate two numbers are left out on purpose:
spaces, dashes for ranges, `/`, `:`, primes, list commas. A test tries every
punctuation and space character between two digits and pins exactly which
ones no longer read as a number. PR #320.

## 2026-11-30 — A range reads the same end whichever dash is typed (#321)

The number pattern refuses to start a number straight after an ASCII
hyphen, so `14-5 days` reads 14. Only the ASCII hyphen was on that list.
The same range typed with an en dash, an em dash, a non-breaking hyphen or
any of the other Unicode dashes read 5 instead. All 25 other dashes in the
Unicode "dash punctuation" category behaved alike. They are now on the
list too, so a range reads its first value with any dash, and `W‑2` typed
with a non-breaking hyphen no longer reads as 2. Two readings changed that
a reviewer should know about. A number glued to an en dash after a space
used to read as the bare number with the sign lost; it is now `missing`,
not negative, because deciding that an en dash is a minus sign is a
separate call. A number glued to an em dash with no space (`window—14
days`) used to read 14 and is now `missing`, as `window-14` already was.
A dash followed by a space changes nothing. What a range should read as
is still open, and the true minus sign (U+2212) is not a dash and was left
alone. PR #322.

## 2026-12-02 — An exponent no longer passes as the slot's value (#324)

A number written in scientific notation with a plus sign, or as a caret
power, was read as its exponent. `1e+16 days` gave 16, `2.50e+06 days`
gave 6, `2^10 days` gave 10 and `10^-3 days` gave -3, all with status
`ok`. The form with a minus sign (`1e-05`) and the unsigned form (`1e3`)
were already `missing`, because a hyphen and a letter both stop a number
from starting; the plus sign and the caret did not. `1e+16` is what Python
prints for a large float, so a model echoing a computed value produces it.
The number pattern now refuses to start a number after a digit followed by
`e` and a sign, or after a digit followed by a caret. It also refuses the
base in front of a caret exponent and the mantissa in front of `×10^`,
because otherwise the slot would have moved from the exponent to the 2 of
`2^10` or the 6.02 of `6.02×10^23`. All of these now read `missing`.
Nothing is parsed into a value: whether `1e+3` should read as 1000 is a
separate call. `+14 days` still reads 14, and a caret after a letter or a
space (`x^2 days`, `^10 days`) reads what it read before. Three spellings
of a power were measured and left alone: `2**10` still reads 10,
`10^{23}` still reads 23, and `10⁺³` still reads 10. One side effect: a
token like `rev3e+14 days` used to read 14 and is now `missing`. PR #326.

## 2026-12-03 — `--out /dev/null`, a named pipe and `/dev/stdout` are written instead of renamed over (#323)

Every write in this package goes through one helper that writes a temp
file beside the destination and renames it into place. That is right for a
regular file and wrong for everything else. `--out /dev/null` exited 2,
because a temp file cannot be created in `/dev`. A named pipe given as
`--out` was replaced by a regular file, so the process reading the pipe
received nothing. `--out /dev/stdout`, `/dev/stderr` and `/dev/fd/3` all
exited 2 on macOS, whether the stream was a file or a pipe.

The helper now does two things before it reaches the temp file. If the
path names one of the process's own open descriptors (`/dev/stdout` and
the like, also through a symlink), it writes to a duplicate of that
descriptor. The redirect's file is not replaced and not truncated, so
`>> log` keeps its earlier lines. Otherwise, if the destination exists and
is a device, a pipe or a socket, it opens it and writes directly. A socket
cannot be opened as a file, so that case ends in `error:` and exit 2 with
the socket left alone; before, the socket was replaced by a regular file.
Regular files, new files, read-only files and directories behave exactly
as they did.

`run`, `diff`, `validate` and the demo script were each run against
`/dev/null`, a pipe, and `/dev/stdout` redirected, appended and piped, and
compared with the same command writing an ordinary file. All measurements
were taken on macOS; the PR's CI run is the check on Linux. The suite went
from 1887 to 1951 passing. PR #327.

## 2026-12-04 — An emphasised or hyphenated "not" is still a negation (#325)

A boolean slot read `True` for a negation whenever anything other than a
plain space sat between the negation word and the positive term.
`Refunds are **not** allowed.`, `Refunds are *not* allowed.`,
`Refunds are _not_ allowed.`, `Refunds are not-allowed.`,
`Refunds **aren't** allowed.` and `Refunds are **never** allowed.` all
came back `True`. The pattern that spots a negated term required bare
whitespace between its parts, and its word-boundary check counts `_` as a
letter, so `_not_` was not seen as "not" at all.

The gap between the negation word, up to two filler words and the term
may now also hold marks that wrap or join words: `*`, `_`, a backtick,
double quotes, a hyphen, and a single quote at the edge of a word. An
underscore no longer counts as a letter at the edges of the negation word
and the term. One filler word may sit in brackets, so `not (yet) allowed`
reads `False`.

Marks that can end a clause are deliberately not crossed: comma,
semicolon, colon, full stop, `!`, `?` and the en and em dashes.
`Refunds are not, however, allowed.` therefore still reads `True`,
because crossing the comma would also flip `If not, refunds are allowed.`
from a correct `True` to `False`. A struck-out `~~not~~` and a bracketed
clause (`It is not (refunds are allowed).`) also stay `True`. The issue
lists the comma case, `arent` and the two-word window as judgement calls;
none of them moved.

The PR was opened on 2026-12-03 and rebased onto the #323 fix on
2026-12-04, when the suite, the lint and type gates and the revert probe
were run again. The suite went from 1951 to 2027 passing on Python 3.12
and 3.11. With only `diff.py` put back to main, 42 of the 76 new tests
fail and 34 pass; the 34 are the controls for spellings that must not
move. PR #328.

## 2026-12-07 — A snapshot is not written to an open descriptor; two descriptor errors are reported cleanly (#330)

The #323 fix taught the package's one write helper to write to an open
descriptor when the path names one (`/dev/stdout`, `/dev/fd/3`). That is
right for a report and it opened three edge cases, all reproduced on main
before anything was changed.

First, `prompt-snap update --snapshot /dev/fd/3 ... 3<>k.yml` read the
snapshot through the descriptor, which left the offset at the end of the
file, and then wrote the new snapshot there. It printed `updated` and
exited 0. A 2520-byte snapshot became a 4459-byte file holding two YAML
documents, and `validate` refused it for its duplicate `id` key.
`save_snapshot` now refuses a path that names one of the process's open
descriptors, before writing anything, because a snapshot is a file that
is replaced whole. `update` already turned a write error into `error:`
and exit 2, so the command line needed no change, and the file is left
byte-identical. `update` is the only caller of `save_snapshot` outside
the tests.

Second, `--out /dev/fd/99999999999999999999` ended in a traceback,
because the number does not fit the integer type `os.dup` takes. It is
now the same "Bad file descriptor" error a closed descriptor gives, with
exit 2. While reproducing this a second form turned up: a number of more
than 4300 digits failed one line earlier, inside `int`. Both are handled
in the same place.

Third, when the descriptor was a directory the helper's duplicate of it
was never closed: five failed writes left five extra descriptors open.
The duplicate is now closed whatever happens, and the count stays level.

Report outputs behave exactly as they did after #323. The work was
started on 2026-12-04 by a session that was interrupted with the source
change written and no tests; this session reproduced the three cases on
main e158add, checked the change, wrote the 27 tests and ran the gates.
The suite went from 2027 to 2054 passing on Python 3.12 and also passes
on 3.11. With only `io.py` put back to main, 15 of the 27 new tests fail
and 12 pass; the 12 are controls for behaviour that must not move.
Everything was measured on macOS; on Linux `update` may resolve
`/dev/fd/3` to the real file and replace it by rename, which the
command-line test also accepts, and the PR's CI run is the check there.
PR #332.

## 2026-12-07 — `1.e+16`, `10^–3`, `6.02 x 10^23` and `5%-10%` no longer hand a slot a number the text does not state (#329)

Three spellings next to the ones #324 and #321 fixed still made a number
slot read the wrong number with status `ok`. A float printed with a bare
trailing point, which is how numpy prints one, read its exponent or its
mantissa: `1.e+16 days` gave 16 and `1.e-05 days` gave 1. A power whose
exponent sign was an en dash (`10^–3 days`), or whose multiplication mark
had two spaces beside it or was the letter x (`6.02 x 10^23 days`), read
its base or its mantissa. And a range written with an ASCII hyphen after
a percent sign, a degree sign, a prime or a closing bracket read its
second end as a negative number: `5%-10% days` gave -10.

The first two groups are now `missing`, the same as `1e+16 days` and
`10^-3 days`. The range reads its first end, 5, the same as `14-5 days`
and the en-dash form. The letter x counts as a multiplication mark in one
place only, between a number and `10^` followed by a digit, so
`2 x 4 days`, `14 x 10 days` and `3x faster` read what they read before.

One side effect: because a hyphen straight after one of those closing
marks is no longer a sign, `%-10 days`, `)-10 days` and `f(x)-5 days`
used to read the negative number and are now `missing`, like
`window-14`. `(-10)`, `x=-5` and `5% -10%` with a space still read the
negative. Currency marks and the ASCII `"` inch mark were left out of the
set, and `2**10`, `10^{23}`, superscripts, `1 000` and `1/2` are pinned as
they read today.

The code change and the test file were written by a session on
2026-12-04 that was interrupted before committing. This session rebased
them onto main e158add, reproduced every row of the issue on main, and
ran the gates. The suite went from 2027 to 2152 passing on Python 3.11
and 3.12. With only `diff.py` put back to main, 48 of the 125 new tests
fail and 77 pass; the 77 are controls for rows that must not move.
Extraction on ten 10,000-character adversarial strings took 0.3 to 2.9 ms
before and 0.15 to 2.8 ms after. The committed regression demo
regenerates unchanged. PR #331.

## 2026-12-09 — An absolute `--out` or `update` target is written from a removed working directory (#334)

Since #327, `_descriptor_alias` in `prompt_regression/io.py` called
`os.getcwd()` for every write. In a process whose working directory has
been removed that call raises `FileNotFoundError`, so `diff --out
/abs/out.txt`, `validate --out`, `run --out` and `update --snapshot
/abs/s.yml` all printed `error: failed to write …: [Errno 2] No such file
or directory` and exited 2 with nothing written, although an absolute
target does not depend on the working directory. The helper now reads the
working directory only for a relative name, and when that read fails the
name is simply not a descriptor alias and the ordinary write reports the
problem. Two neighbours ended in a traceback and exit 1 for a relative
path in the same situation, `update --snapshot s.yml` and `run
--snapshots snaps`, because `Path.resolve()` sat outside their error
guards; both now print `error:` and exit 2 as `diff` did.

The code and the test file were left uncommitted by a session on
2026-12-08 that was interrupted. This session reproduced the issue on
main 6b3045e (macOS, Python 3.12), kept the change, renamed the
relative-`--out` tests to say they are controls (they already passed
before the fix), and added an assertion that a refused relative write
leaves nothing behind. The suite went from 2179 passing (measured on Python 3.12) to 2211
passing on Python 3.11 and 3.12. With `cli.py` and `io.py` put back to main, 21 of the 32
new tests fail and 11 pass; the 11 are controls. Each command-line test
runs a child process that removes its own working directory, so the test
process never changes directory. No Linux host was available locally, so
CI is the first Linux run of these tests. PR #336.

## 2026-12-09 — Underscore emphasis no longer hides a number or a yes/no word (#333)

A model that writes `_14_` or `_Yes_` is using markdown emphasis, but the
slot matcher treated the underscore as a letter. Three patterns in
`prompt_regression/diff.py` did this: both guards of the number pattern and
the word boundaries around the two yes/no patterns. On main 6b3045e,
`The window is _14_ days.` had no number, `Order 4417: the window is _14_
days.` read 4417, `_Yes_` had no boolean, and `Is a refund allowed? _No_.`,
`Your request to be allowed a refund is _denied_.` and `Allowed: _false_`
all read True, because the emphasised negative was invisible and the plain
positive beside it was not. From the command line, a candidate written with
underscores failed a diff with both slots missing, and `update --canonical`
refused the same text.

One to three underscores at the edge of a word now count as emphasis for
all three patterns. An underscore between two letters or digits is still
part of a name, so `window_14`, `14_days`, `1_000`, `refund_allowed`,
`allow_no_reply` and `is_enabled` read exactly what they read before. Four
or more underscores are a fill-in blank and are not emphasis. The six rows
above now read 14, 14, True, False, False and False, and the command-line
case passes and updates.

Rows that moved without being named in the issue: bold and bold-italic
forms (`__14__`, `___Yes___`); emphasis that spans more than the value
(`_14 days_`, `_No, you cannot get one._`); and one-sided underscores at a
word edge (`_enabled` is True, `_14 days` is 14), which match how the `*`
forms already read. `Refunds are _allowed_.` was pinned as missing by the
#325 test file and is now True; that row was updated. The exponent and
separator guards do not look through underscores, so `1e+_16_ days` reads
16, as `1e+**16** days` does.

The first draft put the full stop and the dashes inside a negated
character class, which quietly stopped refusing them: `3._5_ days` and
`window-_14_ days` moved. The before/after matrix showed it and the guard
is now written as an alternation.

The suite went from 2179 to 2328 passing on Python 3.12 and 3.11. With
only `diff.py` put back to main, 77 of the 149 new tests fail and 72 pass;
the 72 are controls. Main's `diff.py` loaded beside the branch's gave the
same result on 200,000 random strings without an underscore and on the
2,792 test-suite string literals without one. Seven adversarial strings of
6,000 to 12,000 characters took 0.7 to 1.0 ms before and 1.2 to 9.9 ms
after. The committed regression demo regenerates unchanged. PR #337.

## 2026-12-10 — The exponent-sign, percent and multiplication-mark lists cover their Unicode class (#335)

The number pattern in `prompt_regression/diff.py` carries three short lists
of characters: the signs that may follow the `e` of an exponent, the marks
after which a hyphen is a range and not a minus sign, and the multiplication
marks that may stand between a mantissa and `10^`. Each was written by hand
and each missed members of its own class, so one number read differently
depending on how it was typed. On main 40d5e78, with a number slot described
as "Number of days", `6.02 · 10^23 days` with a spaced middle dot (U+00B7), a
bullet (U+2022) or a multiplication X (U+2715) read 6.02, where the dot
operator form was missing; `5٪-10٪ days` with the Arabic percent sign
(U+066A) read -10, where `5%-10%` read 5; and `1e﹢16 days` with the small
plus sign (U+FE62) read 16, where the fullwidth plus was missing.

The lists are now populations taken from the Unicode database rather than
from memory. The exponent signs are every character whose NFKC form is `+`,
which adds the small, superscript and subscript plus signs and the Hebrew
alternative plus sign. The percent signs are every punctuation character
whose name ends in `PERCENT SIGN`; the NFKC rule cannot find the Arabic
sign, because it has no decomposition. The multiplication marks are the four
the guard already had, the three the issue names, and every character whose
NFKC form is one of those seven, which adds the fullwidth and small
asterisks and the Greek ano teleia. The five rows above now read missing,
missing, missing, 5 and missing.

The issue leaves open how far each class goes, and this change takes the
narrowest reading it states. Closing quotation marks (`5»-10` reads -10),
the Arabic-Indic per mille and per ten thousand signs, the superscript and
subscript minus signs, and other multiplication operators such as the heavy
multiplication X are not decided and are pinned in the tests as they read
today. The Greek ano teleia is now a multiplication mark before `10^` while
#319 deliberately kept it out of the digit-separator list; the two lists
follow different rules on it.

The new test file derives each population again from `unicodedata` on the
running interpreter and compares it with the list, and scans every symbol
and punctuation codepoint to check that no other mark is treated as a
multiplication mark or an exponent sign. The suite is 2417 passing on Python
3.11 and 3.12, 57 of them new. With only `diff.py` put back to main, 16 of
the 57 fail and 41 pass; the 41 are controls. The committed regression demo
regenerates unchanged. Linux was not run locally.

## 2026-12-10 — A symlink-loop snapshot path is an error line, not a traceback (#340)

On Python 3.11 and 3.12, `prompt-snap run --snapshots`, `update --snapshot`
and `diff --snapshot` ended in a `RuntimeError` traceback at exit 1 when the
path was a symlink loop (`ln -s b a; ln -s a b`). Exit 1 is the code for
"regressions found". Before Python 3.13, `Path.resolve()` raises
`RuntimeError` on a loop, and the three call sites only caught `OSError`.
On Python 3.13 and later the same commands already exited 2.

The three calls now go through one helper that falls back to the absolute,
unresolved path when `resolve()` raises `RuntimeError`, which is what newer
Pythons do. The check or read that follows then reports the path with the
usual `error:` line at exit 2. An `OSError` from `resolve()` still reaches
the existing guards.

19 new test cases. Some use a real loop, which can only fail against the
old code on 3.11 and 3.12; four others make `Path.resolve` raise the way
3.11 does, so they fail against the old code on any interpreter. With
`cli.py` reverted, 14 of 19 fail on Python 3.11 and 7 on 3.14. The suite is
2379 passed on Python 3.11 and 3.12.

The issue was found and filed in this session by running the probe from
embedding-model-shootout#285 against the other repos. PR #341.

## 2026-12-10 — The negation search no longer slows down quadratically on a run of `___no` (#338)

`_NEGATED_TRUE_RE` in `prompt_regression/diff.py` finds a negation cue
followed, within two filler words, by a positive term. On a long run of cues
joined by underscores with no term after it, the search took time that grew
with the square of the length: on main 40d5e78 with Python 3.12,
`"___no" * n` took 188 ms at 15,000 characters, 737 ms at 30,000, 2,966 ms
at 60,000 and 12,000 ms at 120,000.

Nothing in the pattern backtracks. A cue with more of its run after it has
one way forward: the underscores are the gap, and the filler word, which is
an atomic group, reads the rest of the run to its end and then fails once.
The search then starts again at the next cue and reads the rest of the same
run again. At 30,000 characters one attempt from the first cue took 0.27 ms
and 6,000 attempts took 796 ms, which is the whole 764 ms of the search.
The pre-check the issue suggests (no positive term anywhere means no match)
would not have been enough, because the same run followed by `. allowed`
still took 781 ms.

The pattern is unchanged. A new function, `_search_negated_true`, tries it
at each place a cue starts, in order, and skips a start that an earlier
failure has ruled out: every cue of a run that has more of the run after it
arrives at the same end of the run, so once one has failed, a later one can
only match a term glued directly to it, such as `no_allowed`, and that is a
short check. `_extract_boolean` calls the function instead of the pattern's
own search. The same four sizes now take 2.9, 5.5, 12.0 and 22.5 ms. An
ordinary 1,880-character text with cues and no match went from 105 to 156
microseconds, because the loop over cue starts is now in Python.

The new test file keeps the old pattern as a string and compares it with
the new search, by match span and groups, over 23 repeated shapes with
different beginnings and endings, 50 ordinary sentences and 20,000 seeded
random strings. Outside the suite the two agreed on 1,118,480 exhaustive
strings and 1,500,000 random ones. The scaling is pinned by counting how
many times the full pattern is tried, through a stand-in for the compiled
pattern: at most twice for one run however many cues it holds, and at most
twice per run across the corpus. No test reads a clock.

The suite is 2464 passing on Python 3.11 and 3.12, 104 of them new. With
only `diff.py` put back to main, 94 of the 104 fail and 10 pass; 78 of the
94 fail because the function does not exist, and 16 fail on the attempt
count. Three wrong versions of the fix were built and run: skipping without
the glued-term check failed 13 tests, testing only the cue's start against
the failed run failed 4, and the issue's pre-check failed 3. Linux was not
run locally.

## 2026-12-16 — A keyword in underscore emphasis is found (#343)

A description keyword wrapped in underscore emphasis was never found. On
main 355db4a, `You are on the _Pro plan_.` read `missing` for a string slot
described as "plan", where `*Pro plan*` read. With a slot described as
"days", `Order 4417: ... the refund window is _14.5 days_.` read 4417 with
status `ok`, where the `**14.5 days**` form read 14.5 and `type_mismatch`.

The cause was the keyword boundary. `_keyword_pattern` refused any word
character on either side of the keyword, and `\w` includes the underscore,
so `plan_` and `days_` were refused. #337 had already given numbers and
yes/no words an emphasis-aware boundary and listed the keyword search as
not changed.

The keyword now follows the same rule. A run of one to three underscores at
the keyword's edge is looked through, and the keyword is refused only when
a letter or digit sits beyond the run, or when the run is four or more
underscores, which is a fill-in blank. An underscore between two letters or
digits still joins a word, so `plan_b`, `my_plan` and `plan_name` do not
contain the keyword `plan`. With no underscore beside the keyword the
pattern accepts and refuses what it did before. The `HashEmbedder`
docstring was also corrected to the model name the class reports.

Compared with main's `diff.py`, none of 200,000 generated strings without
an underscore read differently. Of 163,438 generated strings with one,
5,749 moved: 5,681 were a string slot going from missing to present, and
none went from present to missing. Of 2,592 pairs of the same sentence in
asterisk and underscore form, 780 read differently on main and 138 on the
branch. All 138 have the closing underscores followed directly by a letter
(`_plan_s`); that underscore is inside a word and is deliberately not read
as emphasis.

This session resumed a run that was cut off with the change written and
one test red. The code was right; the test checked the text before a match
with `$`, which also matches before a trailing newline, and now uses `\Z`.

The suite is 2612 passing on Python 3.11 and 3.12, 72 of them new. With
only `diff.py` put back to main, 37 of the 72 fail and 35 pass; the 35 are
controls for joined words, unemphasised keywords, the three open
slot-matching questions and the shape of the pattern. Linux was not run
locally.

## 2026-12-18 — The demo script keeps its status line out of HTML sent to stdout (#345)

`scripts/render_regression_demo.py --out-html /dev/stdout` wrote the HTML to
stdout and then printed `html wrote /dev/stdout (verdict: fail, cosine:
0.218)` to the same stream. Redirected to a file, the output was 5870 bytes
instead of 5816, with that line after `</html>`, at exit 0.

A new helper, `io.names_stdout`, says whether a path names descriptor 1.
When it does, the script prints its status lines to stderr; for any other
destination they stay on stdout. After the change the redirected file is
byte-identical to the one `--out-html file.html` writes.

An existing test from #323 ran every command with `/dev/stdout` as its
destination and allowed stdout to hold the artifact plus whatever the
command prints. That allowance is what kept this green. The assertion now
requires the artifact alone on stdout.

The suite is 2634 passing on Python 3.11 and 3.12, 22 of them new. With the
script put back to main, 6 tests fail: the three new stream tests and the
three demo-script rows of the tightened #323 test. Without `--no-screenshot`
the script still tries to screenshot the path it was given; that was not
changed. Linux was not run locally. About 10 minutes, PR #346.

## 2026-12-22 — The README says what `--force-embedder` does on the refund example (#347)

The README explains why `examples/snapshots/refund_window_v1.yml` shows as
`error` in the example run, and it went on to say "`--force-embedder` would
silence it". It does not. The flag skips only the embedder-name check. The
comparison then stops at the dimension check, because the fixture's stored
vector has 8 dimensions and the `hash` embedder produces 128. Measured on
main with Python 3.11: with the flag the row is still `error`, the exit
code is still 1, and the note reads `candidate embedding has 128 dims but
snapshot 'text-embedding-3-small-truncated-8d' stored 8`, followed by the
re-embed command.

The paragraph now says exactly that and quotes the start of the note. No
package code changed. A new test file runs the README's `run` command with
the flag against the shipped examples, and the `diff` form on the same
snapshot, and checks the paragraph's verdict, exit code, dimensions and
quoted note against what the command prints. The earlier #255 tests only
proved the flag on a snapshot with a matching dimension, which is why this
sentence was never checked.

The issue also asked whether the name-mismatch message should stop
offering `--force-embedder` when the stored dimension already differs.
That was left alone. The name check runs before the candidate is embedded
and an embedder does not declare its dimension, so tailoring the message
would mean calling the embedder for a comparison that is about to be
refused. That is a tradeoff for a person to decide, not a wording fix.

The suite is 2644 passing on Python 3.11 and 3.12, 10 of them new. With the
README put back to main, 5 of the 10 fail; the other 5 only run the command
and pass either way. Linux was not run locally. About 10 minutes, PR #349.

## 2026-12-22 — A single-quoted value in underscore emphasis is read (#348)

A string slot looks for a quoted span before anything else. The half of
that pattern that handles single quotes checked the character beside each
apostrophe with `\w`, and `\w` includes the underscore. So in `_'Pro'_`
both apostrophes looked as if they sat inside a word, the span was refused,
and the slot was missing where `*'Pro'*` and `_"Pro"_` read `Pro`.

The pattern now looks through a run of one to three underscores beside
either apostrophe and judges whatever is beyond the run as it did before,
which is the rule #337 and #343 use for numbers and keywords. A letter, a
digit or an attaching mark beyond the run still refuses the opener, a
letter or digit still refuses the closer, and four or more underscores are
not emphasis. An opener that is only admitted through a run also gets the
elision and contraction-tail checks on the same boundary, so
`_'til_ the customers' tickets` opens nothing. An opener with no underscore
before it is checked exactly as before.

A table of 103 hand-written rows over word-internal apostrophes,
emphasised contractions and identifier-like text was run against main and
the branch: 23 rows changed, all from missing to a value, and 80 did not.
Two generated comparisons (174,495 token strings and 150,000 word-level
sentences) moved no row from a value to missing, and no row without an
underscore changed. One consequence to know about: an apostrophe that
opens and is never closed can now be closed by an emphasised plural
possessive such as `_users'_`, as the plain and asterisk spellings of the
same text already were on main.

The suite is 2721 passing on Python 3.11 and 3.12, 87 of them new. With
`diff.py` put back to main, 25 of the new tests fail and 62 controls pass.
Two wrong versions of the fix were built and run: making every underscore
transparent failed 20 tests, and leaving out the extra elision check
failed 8. Linux was not run locally, and the `update --canonical --force`
path from the issue was not re-run through the CLI. PR #350.

## 2026-12-23 — With stderr closed, stderr lines are dropped instead of landing on stdout (#351)

A process started with `2>&-` has no stderr at all, and Python then sets
`sys.stderr` to `None`. `print(..., file=None)` writes to stdout, so every
line the CLI and the two scripts meant for stderr was written to stdout
instead. Measured on main with Python 3.11: `render_regression_demo.py
--out-html /dev/stdout` wrote 5870 bytes instead of 5816, the status line
following `</html>`; `prompt-snap validate` on a bad directory put its
per-file findings ahead of the totals row (378 bytes instead of 58); and
`error:` lines at exit 2 appeared on a stdout that should have been empty.
Exit codes were the same in both modes.

The issue said every diagnostic goes through `_eprint`, so that one
function could be fixed. That is true of the package's own lines, but
`argparse` prints its usage text itself and also picks stdout when there
is no `sys.stderr`: `prompt-snap bogus 2>&-` put 61 bytes of usage on
stdout. So the fix goes around each entry point. `prompt_regression/io.py`
has a new context manager, `standing_in_for_a_missing_stderr`, and
`cli.main` and the `main` of both scripts run their whole body inside it.
While the command runs, a missing `sys.stderr` is replaced by a stream that
discards what it is given, and a closed descriptor 2 is opened on the null
device. The second part matters because the operating system hands out the
lowest free descriptor number: before the fix the temp file behind `--out
FILE` was opened as descriptor 2. Both are put back when the command
returns, so a program that calls `main([...])` itself finds them as it left
them. Nothing changes when stderr exists.

One exit code changed, only under `2>&-`: `run --out /dev/stderr` used to
fail at exit 2 because descriptor 2 was closed, and now behaves as it does
under `2>/dev/null`. `python -m prompt_regression`, which the issue named,
is not an entry point (the package has no `__main__.py`) and was left that
way; `python -m prompt_regression.cli` is covered.

The suite is 2777 passing on Python 3.11 and 3.12, 46 of them new. The new
tests start real child processes with descriptor 2 closed and compare
stdout, the `--out` file and the exit code with the same command under
`2>/dev/null`, for 29 commands. With the four source files put back to
main, 34 of the new tests fail and 12 controls pass. A version that only
made `_eprint` skip a missing stderr was built and run: 16 tests fail.
Linux was not run locally. PR #352.

## 2026-12-25 — A snapshot subdirectory that cannot be listed is reported (#353)

A subdirectory of the snapshots directory that could not be listed was left
out of the walk with no diagnostic. With two valid files, `snaps/a.yml` and
`snaps/team_b/b.yml`, and `team_b` at mode 000, `prompt-snap validate snaps`
printed `ok: snaps files=1 valid=1 findings=0` and exited 0, and `stats`
printed `snapshots: 1 under snaps`. That was the same on Python 3.11, 3.12
and 3.14. With the *file* at mode 000 instead, `validate` had reported an
`unreadable` finding since #133, so only the directory case was silent.

The cause was one call. `iter_snapshot_paths` in `prompt_regression/io.py`
walked with `root.rglob("*")`, and pathlib's recursive glob drops the
`PermissionError` from scanning a directory. The walk now lists each
directory itself with `os.scandir` and keeps the error. There are two
functions: `walk_snapshot_paths` returns the paths together with the
directories it could not list, and `iter_snapshot_paths` keeps its old
signature and raises the error for the first such directory.

Each of the three commands that share the walk now says something.
`validate` adds an `unreadable` finding whose path is the directory, still
validates every other file, and exits 1. `run` and `stats` print an
`error:` line naming the directory and exit 2, the way both already do for
a snapshot they cannot load, so neither reports on part of the tree as if
it were all of it. A directory that has been removed by the time it is
listed is not reported.

A tree in which every directory can be listed has to walk exactly as it did
before, including the case-insensitive extension match (#144), a directory
named like a snapshot (#133), the sort order, and the way a symlinked
directory is listed but not descended into (#312, which is still waiting
on a decision). The old `rglob` walk is kept in the new test file as a
reference and compared with the new one over a tree that has nested
directories, uppercase extensions, hidden names, a directory named `x.yml`,
a symlinked file, a symlinked directory, a symlink to an ancestor, two
symlinks pointing at each other and a dangling symlink. The lists are
identical on all three interpreters. A one-off randomized comparison
against the `io.py` on main, 300 trees and 1861 paths, also found no
difference on any of them.

The suite is 2794 passing on Python 3.11, 3.12 and 3.14, 17 of them new.
The tests that need an unlistable directory make one with `chmod`, restore
the mode afterwards, and skip when the process can still list it. With the
four source files put back to main, 11 of the new tests fail and the 6
controls pass. Linux was not run locally, and `docs/architecture.md` was
left to #354. PR #356.

## 2026-12-25 — The capture script opens the report for a relative `--output-dir` (#355)

`scripts/capture_demo.py` opens the freshly rendered report in a browser in
its second stage. It built the address with `Path.as_uri()`, and that method
raises `ValueError` for a relative path. The script's own usage block shows
`--output-dir docs/demo-artifacts`, which is relative. Measured on main
(`bdd1ccd`, Python 3.11) with `webbrowser.open` replaced by a recorder: with
`--output-dir rel/out` the report was written, the STAGE 2 banner was
printed, and the run ended in `ValueError: relative path can't be expressed
as a file URI` with no browser call and no STAGE 3. An absolute directory
exited 0 with one browser call. The default directory is absolute and every
existing test passed `--no-open`, so the suite never ran that line.

The address is now built from the resolved path. `resolve()` was chosen over
`absolute()` because a browser collapses `..` in an address as text, without
asking the filesystem. For `--output-dir link/../out`, where `link` is a
symlink into another directory, the operating system writes the report next
to the symlink's target, and an address that merely had the working
directory put in front of it would name a different, empty place.

The new test file has six cases, and each one replaces `webbrowser.open`
with a recorder before the script runs, so no test opens a browser. Three
use relative directories, one an absolute directory, one the symlink case,
and one checks that `--no-open` makes no call. The open cases check exit 0,
the three stage banners in order, exactly one browser call, and that the
address names the same file the first stage wrote; the comparison is by
file identity because the temporary directory on macOS is itself reached
through a symlink.

With the script put back to main, four of the six fail and the two controls
(the absolute directory and `--no-open`) pass. With `absolute()` in place of
`resolve()`, only the symlink case fails. The suite is 2800 passing on
Python 3.11 and 3.12, 6 of them new. Linux was not run locally and no real
browser was opened.

Two things were measured and left alone because the issue does not cover
them: when `webbrowser.open` returns `False` the script exits 0 without
saying that nothing opened, and when it raises, the run ends in a traceback
before STAGE 3. PR #357.

## 2026-12-25 — Architecture doc statements checked against the tool (#354)

`docs/architecture.md` made five statements the tool contradicts, and none
of them was covered by the doc locks, because none is a path, a symbol or a
synopsis line. It said there is deliberately no separate `skipped == total`
rule; `prompt-snap run` has had one since #153, and an all-orphan candidates
file under `--allow-unmatched-candidates` exits 2 with "the run checked
nothing". It said tolerance is "bumped to `1.0`" for snapshots allowed to
drift; `1.0` is the strictest setting, and the shipped kite paraphrase
(cosine 0.8058) passes at the shipped `0.75` and fails at `1.0`. It and the
README said the HTML report has inline SVG; `<svg` occurs zero times in a
freshly rendered report and in the committed demo. It named a `check`
subcommand, which is `run`. A comment in `scripts/render_regression_demo.py`
said the demo's similarity stays high enough to pass a cosine-only check;
the script prints cosine 0.218 against a 0.85 threshold.

Each sentence now says what the tool does, and nothing in the package
changed. The validator paragraph also gained the sentence left over from
#356: an `unreadable` finding can name a subdirectory that could not be
listed.

`tests/test_architecture_doc.py` has ten new tests. They read the sentence
out of the document and run the command it describes: the quoted exit code
and message of the nothing-compared rule, the tolerance values given for a
drifting and a strict snapshot (run through `diff` on the kite example, for
the architecture doc and the README), the word SVG against a rendered
report (both documents, ignoring the badge URLs), and the subcommand names
in the `--threshold` sentence against the parser. With the two documents put
back to main, 7 of the 10 fail and the 3 controls pass.

The suite is 2804 passing on Python 3.11 and 3.12. Linux was not run
locally. The D-010 entry in the decisions file still lists the
`skipped == total` rule as a rejected alternative; it was left as written
and the doc paragraph explains the reversal. PR #358.

## 2026-12-25 — The demo screenshot is taken of the report that was written (#359)

`scripts/render_regression_demo.py` writes the demo report and then, when
Playwright is installed, photographs it. It built the browser address as
`"file://"` followed by the absolute path. Nothing was percent-encoded, so a
`#` or `?` in a directory name ended the path, `%41` was decoded to `A`, and
`link/../out` was collapsed by the browser as text. This is the sibling of
#355, found by reviewing #357.

Measured on main (`f12d418`, Python 3.11) with `playwright.sync_api`
replaced by a recorder: of five `--out-html` values (a plain directory, `C#`,
`%41`, `q?x`, and `link/../out` through a symlink), only the plain one
produced an address that names the written report. `C#/demo.html` named the
sibling path `C`, and the symlink case named `out/demo.html` while the
report was in `real/out/`. The address is now `html_path.resolve().as_uri()`,
and all five name the report on Python 3.11 and 3.12.

The `wkhtmltoimage` branch was checked and left alone. It passes the path as
typed, not an address, and with `subprocess.run` faked that path names the
report for all five inputs. A path that starts with `-`
(`--out-html=-x/demo.html`) is handed over as typed; `wkhtmltoimage` is not
installed here, so what it does with that was not measured, and the issue
does not cover it.

The new test file has 14 tests and none launches a browser or
`wkhtmltoimage`. The Playwright tests install a recorder under the module
name the script imports; the `wkhtmltoimage` tests make that import fail and
replace `shutil.which` and `subprocess.run`. They pass without Playwright
installed, which is how CI runs. With the script put back to main, 7 fail
and the 7 controls pass (the plain path, the five `wkhtmltoimage` cases and
`--no-screenshot`). With `absolute()` in place of `resolve()`, only the two
symlink tests fail.

One run with a real browser was made by hand and is not a test: Playwright
1.58.0 with headless Chromium, `--out-html='C#/demo.html'` and a sibling
directory `C` present, produced a PNG that shows the report. The suite is
2824 passing on Python 3.11 and 3.12, 14 of them new. Linux was not run
locally. PR #360.
