"""Architecture-doc lock: catch drift between `docs/architecture.md` and
the actual shipped surface of the repo.

Fourth Python sister of the architecture-doc lock pattern this session
(after `embedding-model-shootout` PR #20, `vector-search-at-scale` PR
#22, `llm-eval-harness` PR #30). Five invariants pinned:

1. Path-token reachability — every backtick-quoted token starting with
   one of `RESOLVABLE_PREFIXES` resolves on disk. Placeholders (`<...>`,
   `{...}`, `*`) are skipped.

2. Closed-feature-issue coverage — every issue in `KNOWN_SHIPPED_ISSUES`
   is referenced at least once.

3. Active-decision coverage — every non-superseded `D-NNN` in
   `MEMORY/core_decisions_ai.md` whose numeric id is
   `>= MIN_ACTIVE_DECISION_ID` is referenced at least once. The next
   `D-NNN` landing without a doc update fails this test loud.

4. Banned-phrase absence — phrases that characterized the pre-#24 drift
   are absent (case-insensitive).

5. Symbol-reference resolution (portfolio-ops #55) — every symbol the
   doc *names* (a `<submodule>.<symbol>` attribute ref or a multi-word
   CamelCase public type) resolves to a real attribute of the
   `prompt_regression` package, one of its submodules, or the Python
   `builtins`. Catches the drift class #55 catalogued portfolio-wide (a
   doc naming a nonexistent type such as llm-cost-optimizer's
   `BatchAPIBackend` stays CI-green). Propagates the
   embedding-model-shootout #71 / python-async #70 / llm-eval-harness
   #140 / chunking-strategies-lab #104 precedents.

Hard-pin tests lock `BANNED_PHRASES`, `KNOWN_SHIPPED_ISSUES`,
`RESOLVABLE_PREFIXES`, `MIN_ACTIVE_DECISION_ID`, `SYMBOL_SKIP_EXTENSIONS`,
and `_SUBPACKAGES` to their exact values so a future loose edit can't
silently weaken the guard.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC = REPO_ROOT / "docs" / "architecture.md"
DECISIONS = REPO_ROOT / "MEMORY" / "core_decisions_ai.md"

# D-001 is the scope baseline (handoff §2) and isn't tied to a shipped
# code surface; it doesn't need to be cited in architecture.md. Every
# active D-NNN with id >= MIN_ACTIVE_DECISION_ID does.
MIN_ACTIVE_DECISION_ID = 2

# Closed feature issues whose work the architecture doc should
# enumerate. Each represents a shipped surface with a code/artifact
# home in the repo.
#
# Intentionally excluded from the coverage check (locked elsewhere):
#   - #12  HTML demo snapshot — locked by
#          tests/test_regression_demo_snapshot.py
#   - #14  README session-framing pivot — locked by
#          tests/test_readme_defaults_snapshot.py
#   - #15  60-second capture (operator artifact)
#   - #17  README defaults snapshot — locked by
#          tests/test_readme_defaults_snapshot.py
#   - #19  Public surface lock — locked by tests/test_public_surface.py
#   - #22  CLI glob fix — locked by tests/test_cli.py
KNOWN_SHIPPED_ISSUES = (1, 2, 3, 4, 5, 10, 47, 49, 51)

# Drift shapes specific to issue #24's pre-fix state. Lowercase
# substring match. Pinned in a tuple so a future loose edit of the
# test can't silently drop one.
BANNED_PHRASES = (
    "this pr",
    "(unfiled)",
    "to-be-filed",
)

# Path-token prefixes that must resolve on disk if quoted in the doc.
RESOLVABLE_PREFIXES = (
    "prompt_regression/",
    "scripts/",
    "tests/",
    "docs/",
    ".github/",
)


# Symbol-resolution lock (portfolio-ops #55). The package + its subpackages
# whose attributes count as resolvable doc symbols. `prompt_regression` is a
# flat package (no subpackages today); `_SUBPACKAGES` is kept as an explicit,
# hard-pinned empty tuple so adding one later is a deliberate widening.
_PKG = "prompt_regression"
_PKG_DIR = REPO_ROOT / _PKG
_SUBPACKAGES: tuple[str, ...] = ()

# File-suffix tokens that look like a `<name>.<attr>` symbol reference but are
# really filenames (`cli.py`, `diff.py`). Excluded from the dotted-symbol
# resolution check so a filename isn't mistaken for a submodule attribute.
# Hard-pinned by `test_symbol_skip_extensions_hard_pin_set`.
SYMBOL_SKIP_EXTENSIONS = ("py", "sqlite", "json", "md", "txt", "yaml", "yml", "sh", "toml")


@pytest.fixture(scope="module")
def doc_text() -> str:
    return DOC.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def active_decisions() -> tuple[int, ...]:
    """Parse `MEMORY/core_decisions_ai.md` for non-superseded `D-NNN`
    entries whose numeric id is `>= MIN_ACTIVE_DECISION_ID`.
    """
    text = DECISIONS.read_text(encoding="utf-8")
    blocks = re.split(r"\n(?=- id:)", text)
    active: list[int] = []
    for block in blocks:
        id_match = re.search(r"- id:\s*D-(\d+)", block)
        if not id_match:
            continue
        sup_match = re.search(r"superseded_by:\s*(\S+)", block)
        is_active = (sup_match is None) or (sup_match.group(1).strip().lower() == "null")
        if is_active:
            n = int(id_match.group(1))
            if n >= MIN_ACTIVE_DECISION_ID:
                active.append(n)
    return tuple(sorted(active))


def _extract_backtick_paths(text: str) -> set[str]:
    """Collect every backtick-quoted token starting with a resolvable
    prefix. Placeholder shapes (`<...>`, `{...}`, `*`) are skipped.
    """
    found: set[str] = set()
    for match in re.finditer(r"`([^`\n]+)`", text):
        token = match.group(1).strip()
        for prefix in RESOLVABLE_PREFIXES:
            if token.startswith(prefix):
                while token and token[-1] in ".,;:":
                    token = token[:-1]
                token = re.sub(r"\(\)$", "", token)
                if "<" in token or "{" in token or "*" in token:
                    break
                if token:
                    found.add(token)
                break
    return found


def _resolves_on_disk(token: str) -> bool:
    return (REPO_ROOT / token).exists()


def _package_symbol_resolves(name: str) -> bool:
    """True if `name` is an attribute of the `prompt_regression` package, any of
    its `*.py` submodules, a listed subpackage, or the Python `builtins`.

    Submodule coverage is load-bearing: `ValidationFinding` lives in
    `prompt_regression.validate` and is not re-exported at package level, so a
    surface-only check would false-positive on it. Builtins are included so a
    doc that legitimately names `ValueError` / `KeyboardInterrupt` in its
    error-handling narrative resolves without a hand-maintained allow-list that
    rots.
    """
    import builtins
    import importlib

    if hasattr(builtins, name):
        return True
    pkg = importlib.import_module(_PKG)
    if hasattr(pkg, name):
        return True
    module_names = [f"{_PKG}.{p.stem}" for p in _PKG_DIR.glob("*.py") if p.stem != "__init__"]
    module_names += [f"{_PKG}.{sub}" for sub in _SUBPACKAGES]
    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
        if hasattr(module, name):
            return True
    return False


def _extract_symbol_refs(text: str) -> tuple[set[str], set[str]]:
    """Split backtick-quoted tokens into the two symbol-citation styles the doc
    uses, so the resolver only checks genuine symbol claims. Returns
    ``(dotted, camel)``.

    - ``dotted``: ``<submodule>.<symbol>`` where ``<submodule>`` is a real
      ``prompt_regression/*.py`` module stem and the token is not a filename
      (dropped via ``SYMBOL_SKIP_EXTENSIONS``). Package-qualified refs
      (``prompt_regression.stats``) and stdlib refs (``dataclasses.asdict``)
      are skipped: their prefix is not a submodule stem.
    - ``camel``: a *multi-word* CamelCase identifier (an internal
      lowercase->uppercase boundary, e.g. ``CanonicalResponse``,
      ``ToleranceDistribution``). Single-word capitalized tokens (``Prompt``,
      ``Snapshot``, ``Embedder``) are deliberately excluded: they collide with
      prose and would false-positive. Bare snake_case is not locked.
    """
    submodules = {p.stem for p in _PKG_DIR.glob("*.py") if p.stem != "__init__"}
    dotted: set[str] = set()
    camel: set[str] = set()
    for match in re.finditer(r"`([^`\n]+)`", text):
        token = match.group(1).strip()
        token = re.sub(r"\(\)$", "", token)
        while token and token[-1] in ".,;:":
            token = token[:-1]
        dotted_match = re.fullmatch(r"([a-z_]+)\.([A-Za-z_][A-Za-z0-9_]*)", token)
        if dotted_match:
            module, attr = dotted_match.group(1), dotted_match.group(2)
            if module in submodules and attr not in SYMBOL_SKIP_EXTENSIONS:
                dotted.add(token)
            continue
        if re.fullmatch(r"[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*", token) and re.search(
            r"[a-z][A-Z]", token
        ):
            camel.add(token)
    return dotted, camel


def test_doc_exists() -> None:
    assert DOC.exists(), f"missing {DOC}"


def test_decisions_file_exists() -> None:
    assert DECISIONS.exists(), f"missing {DECISIONS}"


def test_backtick_paths_resolve_on_disk(doc_text: str) -> None:
    tokens = _extract_backtick_paths(doc_text)
    unresolved = sorted(t for t in tokens if not _resolves_on_disk(t))
    assert not unresolved, (
        "docs/architecture.md quotes paths that don't exist on disk:\n"
        + "\n".join(f"  - `{t}`" for t in unresolved)
        + "\n(regenerate the doc to match the current layout, or fix the typo)"
    )


def test_doc_symbol_refs_resolve(doc_text: str) -> None:
    """Every symbol the doc names resolves to a real attribute (portfolio-ops #55).

    ``test_backtick_paths_resolve_on_disk`` validates slash-path tokens only; a
    *symbol* reference -- a ``<submodule>.<symbol>`` attribute or a multi-word
    CamelCase public type -- was unguarded. That is exactly the drift class #55
    catalogued (a doc naming a nonexistent ``BatchAPIBackend`` /
    ``compute_frontier`` stays CI-green). Inverse-verified by
    ``test_symbol_resolver_flags_injected_drift``.
    """
    import importlib

    dotted, camel = _extract_symbol_refs(doc_text)
    assert dotted or camel, (
        "expected at least one symbol reference (`<submodule>.<symbol>` or a "
        "multi-word CamelCase type) in docs/architecture.md -- the resolver "
        "would otherwise be vacuously green"
    )

    unresolved: list[str] = []
    for token in sorted(dotted):
        module_name, _, symbol = token.rpartition(".")
        try:
            module = importlib.import_module(f"{_PKG}.{module_name}")
        except ModuleNotFoundError:
            unresolved.append(f"{token} (module {_PKG}.{module_name} not importable)")
            continue
        if not hasattr(module, symbol):
            unresolved.append(token)
    for token in sorted(camel):
        if not _package_symbol_resolves(token):
            unresolved.append(f"{token} (not a prompt_regression symbol or a builtin)")

    assert not unresolved, (
        "docs/architecture.md names symbols that don't exist in the package:\n"
        + "\n".join(f"  - {u}" for u in unresolved)
        + "\n(fix the doc to match the shipped symbol, or update the rename that "
        "orphaned it)"
    )


def test_symbol_resolver_flags_injected_drift() -> None:
    """Inverse safety net: a nonexistent CamelCase type in doc text is flagged.

    Guards against a vacuously-green resolver -- if a refactor ever neutered
    extraction or resolution, this fails. Mirrors the #55 drift shape while a
    real symbol in the same string still resolves.
    """
    fake = "The `NonexistentDiffChannel` produces a `ToleranceDistribution`."
    dotted, camel = _extract_symbol_refs(fake)
    assert "NonexistentDiffChannel" in camel
    assert "ToleranceDistribution" in camel
    unresolved = sorted(t for t in camel if not _package_symbol_resolves(t))
    assert unresolved == ["NonexistentDiffChannel"]


def test_symbol_skip_extensions_hard_pin_set() -> None:
    assert SYMBOL_SKIP_EXTENSIONS == (
        "py",
        "sqlite",
        "json",
        "md",
        "txt",
        "yaml",
        "yml",
        "sh",
        "toml",
    )


def test_symbol_subpackages_hard_pin_set() -> None:
    assert _SUBPACKAGES == ()


def test_every_shipped_issue_referenced(doc_text: str) -> None:
    referenced = {int(m.group(1)) for m in re.finditer(r"#(\d+)\b", doc_text)}
    missing = sorted(set(KNOWN_SHIPPED_ISSUES) - referenced)
    assert not missing, (
        "docs/architecture.md doesn't reference these closed-feature-issues "
        "even once:\n"
        + "\n".join(f"  - #{n}" for n in missing)
        + "\n(every shipped surface should have its origin issue annotated "
        "in the doc; add a `(#NN)` to the relevant component bullet or diagram node)"
    )


def test_every_active_decision_referenced(doc_text: str, active_decisions: tuple[int, ...]) -> None:
    referenced = {int(m.group(1)) for m in re.finditer(r"\bD-0*(\d+)\b", doc_text)}
    missing = sorted(set(active_decisions) - referenced)
    assert not missing, (
        "docs/architecture.md doesn't reference these active "
        "(non-superseded) core decisions even once:\n"
        + "\n".join(f"  - D-{n:03d}" for n in missing)
        + "\n(every shipped layer / posture in MEMORY/core_decisions_ai.md "
        "should be annotated in the doc where the relevant code lives; "
        "add a `D-NNN` reference to the relevant bullet)"
    )


def test_no_banned_phrases(doc_text: str) -> None:
    lowered = doc_text.lower()
    hits = [p for p in BANNED_PHRASES if p in lowered]
    assert not hits, (
        "docs/architecture.md contains pre-#24 drift phrases:\n"
        + "\n".join(f"  - {p!r}" for p in hits)
        + "\n(these phrases described the pre-shipping state; the doc is "
        "now a steady-state reference, not a PR description)"
    )


def test_banned_phrases_hard_pin_set() -> None:
    assert BANNED_PHRASES == (
        "this pr",
        "(unfiled)",
        "to-be-filed",
    )


def test_known_shipped_issues_hard_pin_set() -> None:
    assert KNOWN_SHIPPED_ISSUES == (1, 2, 3, 4, 5, 10, 47, 49, 51)


def test_resolvable_prefixes_hard_pin_set() -> None:
    assert RESOLVABLE_PREFIXES == (
        "prompt_regression/",
        "scripts/",
        "tests/",
        "docs/",
        ".github/",
    )


def test_min_active_decision_id_hard_pin() -> None:
    assert MIN_ACTIVE_DECISION_ID == 2


# ---------------------------------------------------------------------------
# Directory-tree completeness lock (#123).
#
# The doc opens with a fenced `prompt_regression/` directory tree annotating
# each module. Its bare `foo.py` entries are neither backtick-quoted path tokens
# nor dotted `<module>.<symbol>` refs, so the resolvers above skip them, and
# nothing asserted the tree matches the package. That is how `stats.py` (#47)
# and `validate.py` (#49) shipped and stayed out of the tree even though the
# doc's prose describes both — so a "basename appears anywhere in the doc" check
# would pass. Parse the tree block itself and assert its `*.py` entries EQUAL
# the package module set (bidirectional: omission and stale-leftover both fail).


def _tree_py_modules(doc_text: str) -> set[str]:
    """Basenames of the `*.py` entries in the fenced directory tree that opens
    with the `prompt_regression/` header line (scan stops at the closing fence)."""
    modules: set[str] = set()
    in_tree = False
    for line in doc_text.splitlines():
        if line.strip() == f"{_PKG}/":
            in_tree = True
            continue
        if in_tree:
            if line.strip().startswith("```"):
                break
            m = re.search(r"([A-Za-z_][A-Za-z0-9_]*\.py)\b", line)
            if m:
                modules.add(m.group(1))
    return modules


def test_directory_tree_lists_every_package_module(doc_text: str) -> None:
    """The fenced `prompt_regression/` tree names exactly the package's `*.py`
    modules — no omission (the #47/#49 drift) and no stale leftover (#123)."""
    tree = _tree_py_modules(doc_text)
    assert tree, f"expected a `{_PKG}/` directory tree with *.py entries in the doc"
    disk = {p.name for p in _PKG_DIR.glob("*.py")}
    missing = sorted(disk - tree)
    extra = sorted(tree - disk)
    drift = [
        *(f"missing from tree: {m}" for m in missing),
        *(f"in tree but not on disk: {e}" for e in extra),
    ]
    assert not drift, (
        f"docs/architecture.md directory tree is out of sync with {_PKG}/:\n"
        + "\n".join(f"  {d}" for d in drift)
        + "\n(update the tree so it depicts the current package layout)"
    )


def test_directory_tree_parser_and_diff_catch_drift() -> None:
    """Inverse safety net: exercise the real parser + set-diff on synthetic
    trees so a vacuous parse can't let drift through."""
    good = f"{_PKG}/\n├── a.py   ← one\n└── b.py   ← two\n```"
    assert _tree_py_modules(good) == {"a.py", "b.py"}
    # A module on disk but absent from the tree is flagged as missing.
    assert sorted({"a.py", "b.py", "c.py"} - _tree_py_modules(good)) == ["c.py"]
    # A stale entry lingering in the tree after a file is deleted is flagged.
    stale = f"{_PKG}/\n├── a.py\n├── b.py\n└── gone.py\n```"
    assert sorted(_tree_py_modules(stale) - {"a.py", "b.py"}) == ["gone.py"]


# The Layer 4 synopsis gave `run` / `update` / `diff` positional arguments
# none of them take, and quoted an `update` refusal the CLI never printed
# (#259). Both are claims about the parser, so they are checked against it.
_SYNOPSIS_FILL = {"DIRECTORY": "examples/snapshots", "FILE": "x.yml", "TEXT": "x"}


def _cli_synopsis(doc_text: str) -> list[list[str]]:
    """Argv for each `prompt-snap ...` line in the Layer 4 fenced block, with
    the trailing `# ...` comment dropped and placeholders filled in."""
    section = doc_text.split("## Layer 4", 1)[1]
    block = section.split("```", 2)[1]
    lines = [ln.split("#", 1)[0].split() for ln in block.splitlines()]
    return [
        [_SYNOPSIS_FILL.get(tok, tok) for tok in ln[1:]]
        for ln in lines
        if ln and ln[0] == "prompt-snap"
    ]


def test_cli_synopsis_lines_parse(doc_text: str) -> None:
    from prompt_regression.cli import build_parser

    synopsis = _cli_synopsis(doc_text)
    assert {argv[0] for argv in synopsis} == {"run", "update", "diff", "stats", "validate"}
    bad = []
    for argv in synopsis:
        try:
            ns = build_parser().parse_args(argv)
        except SystemExit:
            bad.append(" ".join(argv))
            continue
        assert ns.command == argv[0]
    assert not bad, f"docs/architecture.md synopsis lines the CLI rejects: {bad}"


def test_cli_synopsis_quotes_the_real_update_refusal(
    doc_text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import shutil

    from prompt_regression.cli import main

    match = re.search(r'without\s+`--force` exits 2 with\s+"([^"]+)"', doc_text)
    assert match is not None, "expected the quoted `update` refusal in docs/architecture.md"
    quoted = " ".join(match.group(1).split())
    snap = tmp_path / "s.yml"
    shutil.copy(REPO_ROOT / "examples" / "snapshots" / "refund_window_v1.yml", snap)
    before = snap.read_bytes()
    assert main(["update", "--snapshot", str(snap), "--canonical", "x"]) == 2
    assert quoted in capsys.readouterr().err
    assert snap.read_bytes() == before


# ---------------------------------------------------------------------------
# Statements checked by running the tool (#354).
#
# Three sentences in this doc contradicted the CLI and nothing above noticed,
# because none of them is a path, a symbol or a synopsis line: "there is
# deliberately no separate `skipped == total` rule" (there has been one since
# #153), tolerance "bumped to `1.0` for snapshots intentionally allowed to
# drift" (1.0 is the strictest setting), and "inline SVG" (the report has
# none). Each lock below reads the sentence out of the doc, runs the command it
# describes, and compares the two.

README = REPO_ROOT / "README.md"
EXAMPLES = REPO_ROOT / "examples"
KITE = EXAMPLES / "snapshots" / "creative_kite_v1.yml"

_NOTHING_COMPARED = re.compile(r'every snapshot was skipped exits (\d+) with "([^"]+)"')
_DENIES_THE_RULE = re.compile(r"\bno\W+separate\W+skipped == total\W+rule")
_DRIFT_VALUE = re.compile(r"`([0-9.]+)`[^`.]*?for snapshots intentionally allowed to drift")
_STRICT_VALUE = re.compile(r"`([0-9.]+)` for (?:stricter cases|the ones you want strict)")
_THRESHOLD_SUBCOMMANDS = re.compile(r"`--threshold` is `type=float` on both `(\w+)` and `(\w+)`")
_URL = re.compile(r"https?://\S+")


def _flat(text: str) -> str:
    """Collapse whitespace so a sentence can be matched across line wraps."""
    return " ".join(text.split())


def _run_all_orphans(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *flags: str
) -> tuple[int, str]:
    from prompt_regression.cli import main

    orphans = tmp_path / "orphans.jsonl"
    orphans.write_text('{"snapshot": "nope.yml", "candidate": "x"}\n', encoding="utf-8")
    argv = ["run", "--snapshots", str(EXAMPLES / "snapshots"), "--candidates", str(orphans)]
    code = main([*argv, *flags])
    return code, capsys.readouterr().err


def test_doc_states_the_nothing_compared_rule_the_cli_enforces(
    doc_text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The doc quotes the exit code and message of the `skipped == total` rule
    (#153), and the run it describes produces both. The orphan rule is switched
    off with the flag so this rule is the only one that can answer."""
    flat = _flat(doc_text)
    match = _NOTHING_COMPARED.search(flat)
    assert match is not None, (
        "expected docs/architecture.md to state what `prompt-snap run` does when "
        'every snapshot was skipped: `every snapshot was skipped exits N with "..."`'
    )
    code, err = _run_all_orphans(tmp_path, capsys, "--allow-unmatched-candidates")
    assert code == int(match.group(1))
    assert match.group(2) in err
    assert "skipped=2" in match.group(2)


def test_doc_does_not_deny_a_rule_the_cli_enforces(
    doc_text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ "There is deliberately no separate `skipped == total` rule" may only come
    back if the rule goes away."""
    code, err = _run_all_orphans(tmp_path, capsys, "--allow-unmatched-candidates")
    rule_fires = code == 2 and "the run checked nothing" in err
    denied = _DENIES_THE_RULE.search(_flat(doc_text).replace("*", "")) is not None
    assert not (rule_fires and denied), (
        "docs/architecture.md says there is no separate `skipped == total` rule, "
        f"but an all-orphan run under --allow-unmatched-candidates exits {code}: {err!r}"
    )


def test_nothing_compared_rule_controls(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Controls for the two neighbours the doc paragraph names: without the flag
    the orphan rule answers first, and a partial candidates file stays green."""
    from prompt_regression.cli import main

    code, err = _run_all_orphans(tmp_path, capsys)
    assert code == 2
    assert "matched no snapshot" in err
    assert "the run checked nothing" not in err

    rows = (EXAMPLES / "candidates.jsonl").read_text(encoding="utf-8").splitlines()
    partial = tmp_path / "partial.jsonl"
    partial.write_text(next(r for r in rows if KITE.name in r) + "\n", encoding="utf-8")
    argv = ["run", "--snapshots", str(EXAMPLES / "snapshots"), "--candidates", str(partial)]
    assert main(argv) == 0
    assert "skipped=1" in capsys.readouterr().out


def _kite_paraphrase() -> str:
    import json

    for line in (EXAMPLES / "candidates.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("snapshot") == KITE.name:
            return str(row["candidate"])
    raise AssertionError(f"no candidate row for {KITE.name} in examples/candidates.jsonl")


def _kite_exit_at(tolerance: str, tmp_path: Path) -> int:
    """Exit code of `prompt-snap diff` for the shipped kite paraphrase against the
    shipped kite snapshot with only its `tolerance` changed (0 pass, 1 fail)."""
    from prompt_regression.cli import main

    text = KITE.read_text(encoding="utf-8")
    assert len(re.findall(r"(?m)^tolerance: .*$", text)) == 1
    snap = tmp_path / f"kite_{tolerance}.yml"
    snap.write_text(re.sub(r"(?m)^tolerance: .*$", f"tolerance: {tolerance}", text), "utf-8")
    return main(["diff", "--snapshot", str(snap), "--candidate", _kite_paraphrase()])


@pytest.mark.parametrize("path", [DOC, README], ids=["architecture", "readme"])
def test_tolerance_direction_matches_the_cli(
    path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The value a doc gives for a snapshot "intentionally allowed to drift" must
    let the shipped kite paraphrase pass, and the value it gives for a strict one
    must fail it. The doc had the two the wrong way round."""
    from prompt_regression.diff import DEFAULT_THRESHOLD

    flat = _flat(path.read_text(encoding="utf-8"))
    drift = _DRIFT_VALUE.search(flat)
    strict = _STRICT_VALUE.search(flat)
    assert drift is not None, f"{path.name}: expected a tolerance value for drifting snapshots"
    assert _kite_exit_at(drift.group(1), tmp_path) == 0, (
        f"{path.name} gives tolerance {drift.group(1)} for a snapshot allowed to drift, "
        "and the shipped kite paraphrase fails at it"
    )
    assert strict is not None, f"{path.name}: expected a tolerance value for strict snapshots"
    assert float(drift.group(1)) < DEFAULT_THRESHOLD < float(strict.group(1))
    assert _kite_exit_at(strict.group(1), tmp_path) == 1, (
        f"{path.name} gives tolerance {strict.group(1)} for a strict snapshot, "
        "and the shipped kite paraphrase passes at it"
    )
    capsys.readouterr()


def test_tolerance_direction_control_on_the_shipped_snapshot(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Control: the arm above is about the direction, not the fixture. The same
    paraphrase passes at the shipped tolerance and fails at 1.0."""
    shipped = re.search(r"(?m)^tolerance: (.*)$", KITE.read_text(encoding="utf-8"))
    assert shipped is not None
    assert _kite_exit_at(shipped.group(1), tmp_path) == 0
    assert _kite_exit_at("1.0", tmp_path) == 1
    capsys.readouterr()


def _rendered_reports(tmp_path: Path) -> dict[str, str]:
    """A report rendered now by `run --format html` on the shipped examples, and
    the committed demo report."""
    from prompt_regression.cli import main

    out = tmp_path / "report.html"
    argv = ["run", "--snapshots", str(EXAMPLES / "snapshots")]
    argv += ["--candidates", str(EXAMPLES / "candidates.jsonl")]
    assert main([*argv, "--format", "html", "--out", str(out)]) == 1
    return {
        "run --format html": out.read_text(encoding="utf-8"),
        "docs/regression_demo.html": (REPO_ROOT / "docs" / "regression_demo.html").read_text(
            encoding="utf-8"
        ),
    }


@pytest.mark.parametrize("path", [DOC, README], ids=["architecture", "readme"])
def test_docs_claim_svg_only_if_the_report_contains_it(
    path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A doc that says SVG (outside a URL, so not the README's badge images) is
    describing the report, so a rendered report must contain an `<svg` element."""
    reports = _rendered_reports(tmp_path)
    capsys.readouterr()
    prose = _URL.sub("", path.read_text(encoding="utf-8")).lower()
    without = sorted(name for name, html in reports.items() if "<svg" not in html.lower())
    assert "svg" not in prose or not without, (
        f"{path.name} mentions SVG, and these reports contain no <svg element: {without}"
    )


def test_report_is_one_inline_stylesheet_and_nothing_fetched(
    doc_text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What the Layer 3 sentence says instead: one inline stylesheet, no images,
    no CDN, no JS."""
    assert "one inline stylesheet, no images, no CDN, no JS" in _flat(doc_text)
    for name, html in _rendered_reports(tmp_path).items():
        lowered = html.lower()
        assert lowered.count("<style") == 1, name
        for absent in ("<img", "<script", "<link", "http://", "https://"):
            assert absent not in lowered, f"{name} contains {absent!r}"
    capsys.readouterr()


def test_threshold_sentence_names_real_subcommands(doc_text: str) -> None:
    """The D-013 paragraph said `--threshold` is `type=float` on `check`; there
    is no `check` subcommand (#354)."""
    import argparse

    from prompt_regression.cli import build_parser

    match = _THRESHOLD_SUBCOMMANDS.search(_flat(doc_text))
    assert match is not None, "expected the `--threshold` is `type=float` sentence"
    subparsers = next(
        a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction)
    )
    for name in match.groups():
        assert name in subparsers.choices, f"docs/architecture.md names a `{name}` subcommand"
        threshold = [
            a for a in subparsers.choices[name]._actions if "--threshold" in a.option_strings
        ]
        assert [a.type for a in threshold] == [float], name
