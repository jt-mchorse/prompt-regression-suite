# Architecture

`prompt_regression/` is a small Python package: one snapshot schema +
one diff function + one HTML renderer + one CLI binding them
together. Six shipped feature issues map to today's surface; the
hygiene surfaces (#12, #14, #17, #19, #22) are snapshot tests that
keep the README, the demo HTML, the public surface, and the CLI
glob behavior honest as the package evolves.

```
prompt_regression/
├── schema.py        ← #1: Snapshot / Prompt / ResponseShape / CanonicalResponse
├── io.py            ← #1: YAML load/save with round-trip identity
├── diff.py          ← #2, #10: semantic similarity + structured slot-shape diff
├── html_report.py   ← #3: single-file HTML, inline CSS, no JS
├── cli.py           ← #5: prompt-snap run | update | diff
├── stats.py         ← #47: population-level directory summary (collect_stats)
├── validate.py      ← #49: collecting-mode directory lint (validate_snapshots)
└── __init__.py      ← public surface (#19)
```

Tests in `tests/`; supporting docs and the committed worked-regression
HTML in `docs/`; the demo's regen script in `scripts/`.

## Integrated comparison flow

```mermaid
flowchart LR
    classDef shipped fill:#dcffe4,stroke:#22863a,color:#000

    AuthorPrompt["Author a prompt"]:::shipped --> Capture["Capture canonical response<br/>(model + text + embedding)"]:::shipped
    Capture --> SnapYAML["snapshot.yml<br/>(prompt + shape + canonical)<br/>(#1)"]:::shipped

    NewResp["New response<br/>(after model change)"]:::shipped --> Diff["Diff layer<br/>(#2, #10)<br/>· structured slot enforcement<br/>· embedding cosine<br/>· per-snapshot tolerance"]:::shipped
    SnapYAML --> Diff
    Diff --> Report["HTML diff report<br/>(#3)"]:::shipped
    Report --> Reviewer["Reviewer reads<br/>regression"]:::shipped

    Diff -- "exit 1 if drift > threshold" --> CLI["prompt-snap CLI<br/>(#5)"]:::shipped
    CLI --> CI["CI status"]:::shipped
```

## Layer 1 — Snapshot schema (#1)

`Snapshot` / `Prompt` / `ResponseShape` / `CanonicalResponse`
dataclasses with strict YAML load/save semantics (D-002 — stdlib
`dataclasses` plus a manual validation pass, deliberately not
pydantic; the schema is small enough that a runtime dep buys
nothing and complicates the optional-extras story). The canonical
response embedding is stored inline in the snapshot YAML as a
list of floats (D-003 — one file is the whole snapshot, no
sidecar `.npy` blob to forget to commit). Round-trip identity
guaranteed by `tests/test_io.py`. The schema captures everything the
diff layer needs at runtime:

- **`prompt`** — model id, user/system messages, sampling params.
  Input side of the regression: if any of these change, drift is
  *expected*, not a bug.
- **`response_shape`** — what a future response must continue to
  satisfy. Split into `semantic_categories` (soft, scored by
  similarity) and `structured_slots` (hard, enforced by typed
  extraction).
- **`canonical`** — the reference response (text + inline embedding +
  embedding model name).
- **`tolerance`** — optional per-snapshot override (#10).
  Defaults to the global threshold. It is the required cosine floor
  (`cosine >= tolerance` passes), so it is lowered (e.g. `0.75`, the
  shipped kite example) for snapshots intentionally allowed to drift,
  and raised toward `1.0` for stricter cases; at `1.0` only a response
  that embeds identically to the canonical passes.

See [`docs/schema.md`](schema.md) for the field-by-field spec.

## Layer 2 — Diff (#2, #10)

`diff.py` consumes a Snapshot + a new response and returns
`{score, slot_deltas, verdict}`. Two axes, ANDed for the final
verdict (D-004 — both channels must pass; a slot mismatch fails
the verdict even when cosine looks fine, and a soft-similarity
drop fails it even when slots happen to align):

- **Structured slot diff** — typed extraction against
  `structured_slots`. A slot mismatch is *hard*: any slot diff fails
  the verdict regardless of similarity.
- **Semantic similarity** — embedding cosine between the canonical
  text and the new response. The `Embedder` is a single-method
  Protocol (D-005 — `embed(text) -> list[float]`, parallel to the
  portfolio-wide one-seam-one-method pattern). The diff refuses
  to compare when `canonical.embedding_model` doesn't match the
  current embedder's model name (D-006 — silent model mismatch
  produces meaningless cosine scores; better to fail loud with the
  two names quoted than to ship a green verdict on apples-vs-oranges
  vectors). Default global threshold 0.85; per-snapshot tolerance
  override (#10) lets you tighten or relax per case.

The diff is pure-function: no IO, no global state. Tests in
`tests/test_diff.py` and `tests/test_tolerance.py`.

`DiffResult` / `SlotDelta` / `SemanticCategoryScore` each carry an
explicit `.to_dict()` (#51) with a field-by-field contract — no
`dataclasses.asdict` reliance — so a future internal-only field on
any of them can't silently leak into the `prompt-snap diff --json`
or `prompt-snap run --json` output that CI annotators and ad-hoc
scripts bind to. Same observability-parity shape shipped in
`llm-cost-optimizer`, `rag-production-kit`, `python-async-llm-pipelines`,
and `vector-search-at-scale`.

`Snapshot.to_dict()` is also explicit-field (#51): preserves the
existing None-drop tidy-up for `notes` / `tolerance` (kept absent
in YAML when unused) while pinning the eight-field surface that
committed `snapshots/*.yaml` consumers depend on. Nested sections
(`prompt`, `response_shape`, `canonical`) delegate to their own
`to_dict` so the nested shapes are pinned by the nested classes'
contracts.

## Layer 3 — HTML report (#3)

`html_report.py` renders a `DiffResult` into a single self-contained
HTML file: one inline stylesheet, no images, no CDN, no JS
(D-007 — one file an operator can drop into a PR comment, email,
or static-site bucket; no asset pipeline to maintain). The
committed worked regression at `docs/regression_demo.html` (#4)
demonstrates a synthetic-but-realistic drift surfacing through the
toolchain (D-008 — responses are synthetic and the demo HTML
labels them as such; an operator swaps the two strings in
`scripts/render_regression_demo.py` for a real captured
before/after when a real model upgrade lands, no other change
required).

`tests/test_html_report.py` covers the renderer. The committed HTML
itself is locked to the renderer output by
`tests/test_regression_demo_snapshot.py` (#12) — so a future tweak to
the renderer can't silently desync the committed file from what the
script would produce.

## Layer 4 — CLI (#5)

`cli.py` is the single argparse entry point binding the schema, diff,
and renderer:

```
prompt-snap run    --snapshots DIRECTORY --candidates FILE   # exit non-zero on regression
prompt-snap update --snapshot FILE --canonical TEXT --force  # re-baseline (or --canonical-stdin)
prompt-snap diff   --snapshot FILE --candidate TEXT          # one-off diff (or --candidate-stdin)
prompt-snap stats  DIRECTORY                                 # population-level summary (#47)
prompt-snap validate DIRECTORY                               # collecting-mode lint (#49)
```

`update --force` is the accidental-rebaseline guard: `update` without
`--force` exits 2 with "refusing to update without --force (prevents
accidental re-baselining of a failing snapshot)" and writes nothing.
`prompt-snap run`'s glob expansion was tightened by #22 so the
committed example snapshots are findable from any working directory;
locked by the matching test in `tests/test_cli.py`.

## Cross-cutting surfaces

- **Public surface lock (#19).** `tests/test_public_surface.py`
  pins `prompt_regression.__version__` and asserts every name in
  `__init__.py`'s `__all__` resolves.
- **README defaults snapshot (#17).**
  `tests/test_readme_defaults_snapshot.py` locks the README's quoted
  defaults / identifier claims to the source.
- **HTML demo snapshot (#12).**
  `tests/test_regression_demo_snapshot.py` locks the committed
  `docs/regression_demo.html` to the renderer output.
- **Every README `run` table is pinned to measured output (#169).** The
  README shows `run`'s output twice — once in the feature narrative and
  once opening the CLI-tour fence — and neither was pinned. One had
  already drifted: its header read `total=2 failed=1 skipped=0` where the
  tool prints `... unmatched=0`.

  Two prose claims each covered a smaller scope than they read as. The
  sentence "Every verdict, cosine and count in the block above is the
  tool's actual output, pinned by
  `tests/test_readme_cli_tour_examples.py`" was true only after that
  module's slice boundary, which began at `"# Ad-hoc diff"` — *after* the
  `run` demonstration opening the same fence. And
  `test_the_pass_cosine_is_the_same_number_the_run_table_reports` ran
  `diff`, never `run`, and ended with `assert "0.806" in
  README.read_text()` — the substring anywhere in a 400-line file, which
  four separate mentions satisfy. Measured: rewriting **both** run tables
  to `0.900` while leaving the `diff` examples alone left all 683 tests
  green, across exactly the edit that test's docstring said could not
  happen silently.

  `tests/test_readme_run_tables.py` closes it by **discovering** every run
  block in the README from the header signature the tool prints, rather
  than listing them — a hand list is what produced two blocks and one
  lock. It compares the header's *field set* as well as its values,
  because the original drift was a missing field and a cosine-only
  comparison would not have seen it. The tour slice now starts at the
  fence, so the sentence about it is true, and the cross-block test takes
  its number from the tour's own table instead of from the file at large.
- **README session-framing pivot (#14).** Drove the previous round
  of README rewrites; the snapshot tests above are the lock against
  reverting.
- **CLI glob fix (#22).** Tightened `prompt-snap run`'s default
  glob so committed example snapshots are findable from any
  working directory; locked by `tests/test_cli.py`.
- **Stats (#47).** `prompt_regression.stats.collect_stats(directory)`
  walks a snapshots dir (same globs `run` uses) and returns a
  `StatsReport` with per-`prompt.model` / per-`canonical.embedding_model`
  / per-`schema_version` / per-`structured_slots`-count histograms plus
  a `ToleranceDistribution` summary (count_default + count_explicit +
  count_strictest + min/median/max). Exposed as `prompt-snap stats`;
  locked by `tests/test_stats.py`.
- **Validator (#49).** `prompt_regression.validate.validate_snapshots(directory)`
  walks the same globs in *collecting* mode and surfaces every
  malformed file as a `ValidationFinding` (codes `parse |
  schema_version | schema | duplicate_id | canonical_slots |
  unreadable | empty`). `canonical_slots` (#276) is a file that loads
  but whose canonical fails its own `structured_slots`, the state
  `update` and `save_snapshot` refuse to write. `unreadable` (#133) is
  a file that matched a snapshot glob and could not be read; it can
  also name a subdirectory that could not be listed (#353), in which
  case the finding's path is the directory and the snapshot files
  under it were not validated.
  Unlike `stats`, which refuses the whole directory at exit 2 on the
  first file that fails to load (#115), the validator collects every
  per-file error `prompt-snap run` would abort on, so an operator
  can fix all of them before the next run. Exposed as `prompt-snap
  validate`; exit codes 0/1/2 (clean / findings / missing-dir); JSON
  contract via `ValidationReport.to_dict`. Pairs with `stats` (audit
  the healthy population) and `run` (consume it). Locked by
  `tests/test_validate.py`.

- **The schema-version rule is shared by both seams (#165).**
  `load_snapshot` required `str(schema_version) == SCHEMA_VERSION` and
  raised with the dedicated `code="schema_version"`; `save_snapshot`
  required nothing, because `Snapshot.__post_init__` runs
  `_require_str(self.schema_version)` and stops — the field was
  checked for being *a string* and never for being *the supported
  version*. So the canonical writer emitted files its own loader
  refuses: `'2'`, `'1.5'` and `'01'` all round-tripped out and failed
  on the way back in. `'01'` is the one worth naming, because the
  comparison is on `str(version)` deliberately (an unquoted YAML
  `schema_version: 1` parses as the int `1`, and rejecting a
  hand-authored snapshot with "is 1 … supports '1'" reads as
  nonsense) — `'01'` is a string that survives that leniency and still
  fails. `_require_supported_schema_version` is now the one
  definition, called by both, with the leniency inside it rather than
  at the caller: the comparison is the obvious half and the `str()` is
  the half someone re-deriving would omit. Locked by
  `tests/test_snapshot_version_write_path.py`, which also pins the
  representability and non-finite axes as *measured clean* so they are
  not re-hunted.

- **Stream write totality (#160, #163).** Every write this package
  makes to a standard stream goes through one of two funnels in
  `prompt_regression/io.py` — `_eprint` for stderr, `_print` for
  stdout — which share one retry, so they cannot answer differently
  for the same string. Any diagnostic or report interpolates operator
  input (a `--out` destination, a snapshots directory, a snapshot id
  read off the filesystem), and `sys.argv` / `os.listdir` decode with
  `surrogateescape`, so any of them can hold a lone surrogate with no
  UTF-8 encoding. The retry escapes through the stream's *own*
  encoding with `backslashreplace`, not `ascii()`, so an ordinary
  non-ASCII message stays readable and only the run that genuinely
  cannot be encoded degrades.

  #160 covered stderr, which CPython already gives
  `errors="backslashreplace"` — so that half only ever fired under a
  strict-handler stream like `pytest`'s `capsys`. `sys.stdout` is
  `strict` in an ordinary environment, so #163's half fires on a real
  process: in `cli._update_command` the failure path was funnelled and the
  success path printed the same `snapshot_path` bare, meaning a
  successful update wrote the file and then died announcing it.

  The lock is on a population a scan can check: no file outside
  `io.py` may write to a standard stream. It is an **AST** scan
  covering three spellings — `print(..., file=sys.stderr)`,
  `sys.stdout.write(...)`, and a bare `print(...)`. The third is the
  one that matters: stdout is `print`'s default, so the most ordinary
  way to write to it names no stream, and a rule phrased over
  `sys.stdout` misses it entirely. `tests/test_stderr_totality.py`
  holds the lock; `tests/test_stdout_totality.py` holds the stdout
  behaviour.

  **Two boundaries, both stated rather than inferable.** `argparse`
  writes its own `error: unrecognized arguments: ...` before any code
  here runs — stdlib, out of reach, pinned as
  `test_argparse_is_a_known_gap`. And `--json` is safe by
  construction, not by this fix: `json.dumps` defaults to
  `ensure_ascii=True`, so an unencodable id is written as the ASCII
  escape `\udcff` and round-trips exactly. A later switch to
  `ensure_ascii=False` would change that, and a test says so.

## Type checking (D-009)

A non-strict `mypy` gate runs over `prompt_regression` in the CI lint
job and again as `tests/test_mypy_clean.py`, both invoking a **bare**
`mypy` so they read exactly the `[tool.mypy]` block in
`pyproject.toml` — the test, the CI step and a developer's local run
therefore cannot drift to different scopes.

The rationale differs from two of the three sibling repos that already
have one. `llm-eval-harness` (D-016) and `llm-cost-optimizer` (D-014)
justify theirs by shipping a `py.typed` marker, so their annotations
are a downstream contract. This package ships no marker; the case here
is **latent green** rot, and #146 is the evidence rather than the
hypothesis — six errors sat on a green `main` until someone ran `mypy`
by hand while working an unrelated issue.

Four of those six were `Library stubs not installed for "yaml"`, which
is a *dependency* gap and not a code defect: the import is real and
resolvable, only its types were missing. `types-PyYAML` in the `dev`
extra is the honest fix, so no blanket `ignore_missing_imports` and no
per-module override are needed — either would have silenced a genuine
typo just as effectively. The other two were annotation slips in
`diff.py` (a name rebound across a branch chain, and a dict whose mixed
`type` / `tuple[type, ...]` values widened to `object` and made an
`isinstance` call uncheckable). Neither masked a defect — but a real
one was found in the same file while checking, and is tracked as #147.

Scoped to the package, matching all three siblings. `mypy
prompt_regression scripts tests` reports 17 further errors across 12
files; note that `mypy` *starts* here, unlike
`chunking-strategies-lab`, where a module-name collision stopped it
before checking anything — so widening the scope is real separate work
rather than blocked work.

## What's deliberately not in the suite

- **Replacing `llm-eval-harness`.** That repo does dataset-style
  scoring; this one does snapshot-style testing. The boundary is
  documented in the README's "What this is" section.
- **A web UI.** Per handoff §2, "CLI + CI is enough." Single-file
  HTML reports are the user surface.
- **Online embedding for the diff.** The embedding model is named in
  `canonical.embedding_model` and applied locally; the diff itself
  doesn't make network calls.

## Unmatched candidates are an input error (D-010)

`prompt-snap run` derives its exit code from `failed`, so a candidate
row whose key matched no snapshot used to be dropped silently and the
run exited 0 having verified nothing. Measured on the shipped
`examples/`, changing only the two keys:

| candidates file | summary | exit |
|---|---|---|
| correct (control) | `total=2 failed=1 skipped=0` | 1 |
| zero rows | `error: no candidate rows loaded` | 2 |
| 2 rows, neither key matches | `total=2 failed=0 skipped=2` | **0** |
| 2 rows, one key matches | `total=2 failed=0 skipped=1` | **0** |

`_load_candidates` already refused the zero-row file — a run with
nothing to check is meaningless — and the all-orphan file reaches the
same state by a quieter road. An unmatched key is now reported by name
(`unmatched=N` in the summary, `unmatched_candidates` in `--format
json`) and exits 2, the repo's code for an operator input error.

`--allow-unmatched-candidates` covers the one legitimate case: a single
candidates file shared across several snapshot directories. It turns
off the failure, not the report.

A second rule covers the run that compared nothing (#153). A run in
which every snapshot was skipped exits 2 with "error: no snapshot was
compared against a candidate (total=2 skipped=2); the run checked
nothing" (the counts are those of the shipped `examples/`), and the
flag above does not turn it off. D-010 first left this rule out as
redundant: an all-orphan candidates file was the only way to skip every
snapshot, and the orphan rule already refused it. That stopped being
true with the flag, which arrived in the same change and lets an
all-orphan file past the orphan rule. A partial candidates file is
unaffected: it has zero orphans and `skipped < total`, a legitimate
workflow that stays green.

## The candidate key space is ids UNION relative paths (#171, D-011)

#167 (below) made the *id* namespace collision-free. `run`'s lookup reads
**two** namespaces, though — the snapshot's path relative to the snapshots
dir first, then its `Snapshot.id` — and `Snapshot.id` is validated only as
a non-empty string. So an id may be spelled exactly like another file's
relative path, one candidate row is consumed by two different snapshots,
and `FirstSeenIds` cannot see it because the two *ids* are distinct.

`a.yml` has id `refund-v1`; `b.yml` has id `"a.yml"`; one candidate keyed
`"a.yml"`:

| snapshot dir | `b.yml` verdict | cosine | exit |
|---|---|---|---|
| distinct ids (control) | `skipped` | — | 0 |
| id shadows a path, `b` differs | `fail` | **0.0** | 1 |
| id shadows a path, `b` is a copy | `pass` | **1.0** | **0** |

The same shape as #167's table, and the third row is the same harm: the
silently-clean report #150/D-010 says `run` must not produce. D-010's own
mechanism is defeated identically — `consumed.add(rel)` marks the key used,
so `unmatched_candidates` comes back empty. `validate` called that directory
`ok: True`.

So the rule is stated over the key space `run` reads, and `FirstSeenIds` is
seeded with every file's relative path.

**Which file is the shadow, and why it differs between the two cases.** For
an id/id collision, walk order decides: both claims are ids, and order is
the only tie-break there is. For an id shadowing a *path*, it must not. A
relative path is a file's identity — unique by construction, not changeable
without moving the file — while an id is operator-chosen metadata. The
id-carrier is the offender whether it sorts before or after the file whose
path it shadows; both directions occur and are symmetric.

**A file claiming a key twice is not a collision.** A snapshot whose own id
equals its own relative path claims one key, and the lookup consumes it
once. That is the over-broad neighbour, and it has an arm.

**One finding code, not two.** `duplicate_id` is broadened rather than
joined by a new code: `FINDING_CODES` is stable and JSON-routable, and
#133's precedent is that a new code exists when an operator routing on it
needs to fix a different *kind* of problem. Here the fix is the same in
both cases — rename a `Snapshot.id`. The code list is unchanged; its
documented meaning widens, and the reason string says which collision it
was.

## A duplicate snapshot id is an error in `run`, not only in `validate` (#167)

`validate` has reported `duplicate_id` since #49, and its module
docstring named the cost of the gap in its own words: *"the run path
silently key-collides on identical `Snapshot.id` across files"*. `run`
is the path CI executes and had no equivalent, while `Snapshot`'s
docstring said the id *"should be unique within a repo's snapshot
directory"* — an operator obligation with no check where it matters.

Measured end to end through the CLI, two snapshot files and **one**
candidate keyed by the shared id:

| snapshot dir | `b.yml` verdict | cosine | exit |
|---|---|---|---|
| distinct ids (control) | `skipped` | — | 0 |
| same id, different prompt | `fail` | **0.0** | 1 |
| same id, a renamed copy | `pass` | **1.0** | **0** |

The control is the crux. With **distinct** ids and a missing candidate
the second file is correctly `skipped` with "no candidate supplied";
with a **duplicate** id it is *evaluated*, so the collision converts an
honest "you did not test this" into a verdict computed against another
snapshot's candidate. The third row is the one worth the change — a
`pass` at cosine 1.0 and exit 0 for a snapshot that received no
candidate of its own. That is precisely the silently-clean report D-010
above established `run` must not produce, and the collision defeats
D-010's own mechanism, because `consumed.add(snap.id)` marks the key
*used* and the orphan detector sees nothing wrong.

The rule now lives once, in `validate.FirstSeenIds`, driven per file by
both `validate_snapshots` and the `run` loop. An accumulator rather
than a pass over the whole list, because both callers walk the
directory in sorted order and act on each file as they reach it — so
the *first-seen* file is whichever came first in that walk, and the two
sides agree on which file is the shadow by construction rather than by
two mirrored edits. A test asserts they emit the byte-identical
sentence.

No new verdict value ships. `ErrorEntry` already existed for a snapshot
that errored "before a `DiffResult` could be produced ... rather than a
synthetic `DiffResult` that would fabricate numbers", is counted in
`failed` so the run exits non-zero, and carries into the HTML artifact
so the report cannot read "all pass" (#71). Deliberately **not**
enforced in `Snapshot.__post_init__`: uniqueness is a property of the
directory, not of a snapshot, and the dataclass cannot see its
siblings.

## A stated ordering stays visible when rendered (#175, D-012)

`diff_response` decides the cosine channel at full float precision --
`cosine_pass = cosine_score >= effective_threshold` -- and then explains
the decision in prose. Rendering both sides of that explanation at a
fixed three places made the explanation contradict itself at a near
miss: a run with a cosine of `0.8499996` against a threshold of `0.85`
published `cosine 0.850 below threshold 0.850`. The verdict was right in
every such case, which is why the whole suite stayed green over it -- the
defect was never in the gate, only in how the gate was reported.

`render_comparison` renders a pair so the ordering the surrounding
sentence asserts stays readable: three places when three places suffice,
widening only while the two render identically, and always returning
both sides at the same precision. The rule is on the rendered strings
rather than on a width, because a wider fixed width relocates the
collision instead of removing it -- `.6f` still collides at
`0.8499999995`. Two distinct subnormal-scale values cannot be separated
by any fixed number of places, so the helper falls back to `repr`, which
round-trips a float by definition.

Both sides at the same precision is the harder half. Widening only the
value looks correct while the *cosine* is the side carrying the long
decimal expansion, which is what happens whenever the threshold is a
round configured number. In the other orientation -- a threshold derived
by arithmetic -- that neighbour renders `cosine 0.8500000000 below
threshold 0.850`, which read as written states the reverse of the
verdict.

Four surfaces render the pair and all four go through the helper: the
fail note, the warn note, the per-snapshot tolerance note, and the HTML
report's meta line beside the verdict badge. The tolerance note is the
clearest of them, because it is emitted under `snapshot.tolerance !=
threshold` -- the inequality is established one line above the
rendering, so at three places the report could describe an override that
changes nothing.

The CLI's `cosine: ... (threshold ...)` line was deliberately outside
this rule until #177. **That exclusion is withdrawn (D-013), because both
halves of its stated reason were false.**

It rested on the two sides being at different precisions, so that trailing
zeros would keep them from ever reading as the same number. That holds only
while the threshold's `repr` has fewer than four decimals -- `f"{x:.4f}"`
against `str(x)` collides at `0.8501`, `0.1234` and `0.9999`, and
`--threshold` is `type=float` on both `run` and `diff`. The argument had
quietly assumed a *round configured* threshold, which the default is.

It also rested on the sentence asserting no ordering. True of the sentence;
false of the output, because `_format_diff_text` puts `verdict:` on the line
directly above, and the gate is `>=`, so a cosine equal to the threshold
passes. `verdict: fail` above `cosine:  0.8501 (threshold 0.8501)` is a
contradiction between two adjacent published facts.

The exclusion was held by a test, which is the right instinct -- but by a
single call at `0.85`, under a docstring claiming a universal, asserting only
that the two strings *differ*. That is the wrong unit: at the default
threshold `'0.8500'` and `'0.85'` differ as strings and read as the same
value. The replacement is a seven-threshold table asserting the pair agrees
with the verdict, plus a structural same-precision arm; measured against the
old line, the two are exactly complementary and neither covers the table
alone.

`render_comparison` now takes a **required** `places`, because this line
publishes four places where the notes publish three, and a helper with a
hardcoded width silently republished the README tour's `cosine:  0.8058` as
`0.806`.

## Where to look next

- **Layer code** — `prompt_regression/<module>.py` per the directory
  diagram above.
- **Per-layer tests** — `tests/test_<layer>.py`.
- **Demo regen** — `scripts/render_regression_demo.py`,
  `docs/regression_demo.html`,
  `tests/test_render_regression_demo.py`,
  `tests/test_regression_demo_snapshot.py`.
## A value beside its own verdict (#179, D-014)

D-012 and D-013 cover a value and the *threshold* it was compared against, both
in one string. Their population arms require a threshold to be in the string,
and the `run` command publishes a cosine beside its `verdict` with the threshold
nowhere in the output — so neither arm could reach either surface below.

**The JSON row contradicted its own verdict field.** `_row_for` published
`round(cosine, 4)` beside an unrounded `threshold`, while the verdict is decided
at full precision. At the shipped default, a true cosine of `0.84999` emitted
`{"cosine": 0.85, "threshold": 0.85, "verdict": "fail"}`, and a consumer
re-deriving `cosine >= threshold` from that row gets `pass`. The fix is to stop
rounding rather than to render better: a machine surface needs values that are
comparable as published. It was also invisible to every existing arm by
construction — those walk f-strings, and this was a `round()` in a dict literal.

**The text table showed one number with two verdicts in adjacent rows.** At
three places against the shipped threshold, three rows read `0.850` with `fail`,
`pass`, `pass` — in a single table, not across two runs. And the gate is `>=`,
so `0.850` beside `fail` claims both "at or above the threshold" and "did not
reach it".

`render_classified` widens a rendering until it falls in the same band as the
true value — below the boundary, on it, or above it — per row against that row's
own threshold, because per-snapshot tolerances make two rows legitimately
showing one cosine with different verdicts correct. Three levels rather than
two: a "would the verdict flip" check is satisfied by a below-threshold value
rendering *at* the threshold, which is the string a passing row produces.

The column width derives from the widest cell, and the header and dashed rule
derive from the same number. The old width is kept as a **floor**, so an
ordinary table stays byte-identical to the four README blocks that pin it.

## A configured operand reads back as itself (#181, D-015)

The third question to ask of a rendered pair, after "is the ordering visible"
(D-012) and "does the value agree with the verdict beside it" (D-014): **is
either number one the operator actually set?**

`render_comparison`'s loop stops as soon as the two rendered strings differ.
That makes the ordering readable and says nothing about the round trip. Every
threshold this package compares against is configured — `--threshold` and
`--warn-band` are `type=float` with no width constraint, and a per-snapshot
`tolerance` comes from YAML — so a run gated at `0.85004` published
`threshold 0.8500` on the CLI line, `0.850` in the HTML meta line and `0.8500`
in the notes. A reader who copies that number back into the flag gets a
different gate.

Not the collision #175/#177 closed. That one is two *equal* renderings of two
different numbers; this is two *unequal* renderings, each of a number nobody
configured. The ordering reads correctly and the policy is misstated, so no
assertion that the two are distinct can fire. Invisible while a threshold is
round, which `DEFAULT_THRESHOLD` is — which is how five call sites carried it.

`exact_value` and `exact_other` mark an operand as configured; the pair then
widens until the ordering is readable **and** every marked operand reads back as
itself, still at one shared precision. Widening only the marked side is the
pre-#175 mixed-precision shape.

**Both flags exist because `diff.py`'s tolerance note has two configured
operands.** `llm-eval-harness`' D-029 ships `exact_other` alone and states there
is "deliberately no `exact_value`" because "`value` is the measured side at all
six call sites" — true there, false here. The tolerance note compares
`snapshot.tolerance` against `threshold`, and at `0.8500001` / `0.9000001` it
published "per-snapshot tolerance 0.850 overrides run threshold 0.900": both
numbers wrong, in the one sentence that says which of an operator's two values
won. Neither helper should be harmonised to the other without reading this.

The population arm is keyed **per argument position** — six marked operands
across five call sites — and a third arm walks `cli.py`'s `type=float` arguments
so the closed set of configured names cannot go stale silently.

`render_configured`, the standalone half of the sibling decision, is deliberately
**not** ported: measured, this package has no population for it. Exactly one
fixed-width interpolation survives, and it is a bare measured cosine with no
threshold and no status beside it.

- **Design decisions** — `MEMORY/core_decisions_human.md` for prose,
  `MEMORY/core_decisions_ai.md` for the structured log.

## A text shorter than one n-gram is its own gram (#195, D-016)

`HashEmbedder` builds bigrams, and a one-word text has none. It used to fall
through to a shared sentinel vector, so every one-word text embedded
identically: `negative` passed against a `positive` snapshot at cosine 1.0000,
and every single-token semantic-category label scored the same. A text with
fewer tokens than `ngram` now uses its whole token sequence as its one gram.
Longer texts are bit-identical, so no stored embedding of one changes, and the
`model_name` stays as it was. A bump would make D-006 refuse every existing
snapshot to fix only the ones that were already wrong.
