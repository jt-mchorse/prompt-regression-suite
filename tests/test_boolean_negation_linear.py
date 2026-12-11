"""The negation search is linear on a run of cues joined by underscores (#338).

`_NEGATED_TRUE_RE.search("___no" * n)` took time quadratic in `n`: 3 s at
60,000 characters on `main` 40d5e78. Nothing in the pattern backtracks. A cue
with more of its underscore-joined run after it has one way forward: the
underscores are the gap and the atomic filler word reads the rest of the run.
That is one pass and one failure, but the search then begins again at the next
cue and reads the rest of the same run again, once for every cue in it.

The pattern is unchanged. `_search_negated_true` tries it at each place a cue
starts and skips a start that an earlier failure in the same run has already
ruled out. Two things are pinned here:

  - it returns what the old search returned. `OLD_PATTERN` is the pattern as
    it was on `main`, kept as a string, and every text of a generated corpus
    must give the same match span and groups from both;
  - the number of times the full pattern is tried is bounded by the number of
    runs in the text, not by the number of cues. That is a count, not a
    timing: no test here reads a clock.

Text is ASCII or built from escapes.
"""

from __future__ import annotations

import functools
import random
import re

import pytest

import prompt_regression.diff as diff
from prompt_regression.diff import extract_slots

# `_NEGATED_TRUE_RE.pattern` on main 40d5e78, compiled with re.IGNORECASE.
OLD_PATTERN = (
    r"(?<![^\W_])(?:not|never|cannot|no|[^\W_]+n['\u2019\u02bc]t)(?![^\W_])"
    r"(?:(?:[\s*_`\"\u201c\u201d\u00ab\u00bb\-\u2010\u2011]"
    r"|(?<!\w)['\u2018\u2019]|(?<=\w)['\u2018\u2019](?!\w))+"
    r"(?:(?>[^\W_]+(?:_+[^\W_]+)*)|\((?>[^\W_]+(?:_+[^\W_]+)*)\)|\[(?>[^\W_]+(?:_+[^\W_]+)*)\]))"
    r"{0,2}"
    r"(?:[\s*_`\"\u201c\u201d\u00ab\u00bb\-\u2010\u2011]"
    r"|(?<!\w)['\u2018\u2019]|(?<=\w)['\u2018\u2019](?!\w))+"
    r"(yes|true|allowed|permitted|enabled)(?![^\W_])"
)
OLD_RE = re.compile(OLD_PATTERN, re.IGNORECASE)
REAL_RE = diff._NEGATED_TRUE_RE  # the module's own compiled pattern, before any test wraps it
OLD_CUE_START_RE = re.compile(
    r"(?<![^\W_])(?=(?:not|never|cannot|no|[^\W_]+n['\u2019\u02bc]t)(?![^\W_]))", re.IGNORECASE
)
RUN_RE = re.compile(r"\w+")

BOOL_SPEC = {"b": {"type": "boolean", "description": "Whether a refund is allowed"}}

RSQ = "\u2019"
MODIFIER_APOSTROPHE = "\u02bc"

# Repeated, each of these is one long run (or many short ones) full of cues.
ADVERSARIAL_UNITS = [
    "___no",  # the issue's shape
    "no_",
    "x_no_",
    "not_",
    "never_cannot_",
    "no_no ",
    "no_a ",
    "no___ ",
    "no__(",
    "no_x.",
    "don't_",
    "don't_a_",
    f"isn{RSQ}t_no_",
    "no_a_no'",
    "a_no_b (c_no_d) ",
    "no_yes_x_",
    "no_allowed_",
    "no_allowedx_",
    "x_no_allowed",
    "no ",
    "no*",
    "no (a) ",
    "a_",
]
# What may follow the run: nothing, a term the run's end can or cannot reach.
ADVERSARIAL_TAILS = [
    "",
    " allowed",
    ". allowed",
    "_allowed",
    "_allowed_x",
    " be allowed",
    " (yet) allowed",
    " be very much allowed",
    " a_b_c allowed",
    "' allowed",
    "no",
    "_no allowed",
    "_ enabled.",
]
ADVERSARIAL_HEADS = ["", "not ", "It is ", "x_"]

ORDINARY = [
    "Refunds are not allowed.",
    "Refunds are allowed.",
    "Refunds are **not** allowed.",
    "Refunds are _not_ allowed.",
    "Refunds are not-allowed.",
    "Refunds aren't allowed.",
    f"Refunds aren{RSQ}t allowed.",
    f"Refunds aren{MODIFIER_APOSTROPHE}t allowed.",
    "Refunds are never allowed.",
    "Refunds cannot be enabled.",
    "This is not currently permitted.",
    "This is not (yet) permitted.",
    "This is not [yet] permitted.",
    "It is not broken (refunds are allowed).",
    "If not, refunds are allowed.",
    "Refunds are not, however, allowed.",
    "No. Refunds are allowed.",
    "No refunds are allowed.",
    "No, yes.",
    "status: not_allowed",
    "refund_not_allowed: true",
    "is_enabled = no_true",
    "not_yet_fully_enabled",
    "do_not_allow_refunds and allowed",
    "~~not~~ allowed",
    'not "allowed"',
    "not `allowed`",
    "\u201cnot\u201d allowed",
    "not \u00ababsolutely\u00bb allowed",
    "not\u2010allowed and not\u2011enabled",
    "NOT ALLOWED",
    "Not Really Allowed",
    "not one two three allowed",
    "not one two allowed",
    "nothing is allowed",
    "knot allowed",
    "no1 allowed",
    "cannot_ be _enabled_",
    "it isn't. it is allowed",
    "wouldn't've been allowed",
    "n't allowed",
    "\u00e9t\u00e9 not \u00e9t\u00e9 allowed",
    "\u8a31\u53ef not \u8a31\u53ef allowed",
    "not\u00a0allowed",
    "not\tquite\nallowed",
    "not\u3000allowed",
    "\u0131sn't allowed",
    "",
    "_",
    "no",
]

RANDOM_TOKENS = [
    "no", "not", "never", "cannot", "isn't", f"don{RSQ}t", f"can{MODIFIER_APOSTROPHE}t", "n't",
    "allowed", "yes", "true", "enabled", "permitted", "noallowed",
    "a", "be", "do", "x1", "t", "n", "0", "No", "ALLOWED", "\u00e9t\u00e9", "\u8a31\u53ef",
    "_", "__", "___", " ", "\t", "\n", "*", "`", '"', "'", RSQ, "\u2018", "-", "\u2010",
    "(", ")", "[", "]", ".", ",", "~",
]  # fmt: skip
# Mostly run-building tokens, so long runs holding several cues are common.
RUN_TOKENS = ["no", "not", "_", "__", "a", "allowed", "yes", "n't", "do", " ", ".", "never", "x"]


def _adversarial(unit: str) -> list[str]:
    return [
        head + unit * count + tail
        for count in (1, 2, 3, 7, 40, 150)
        for head in ADVERSARIAL_HEADS
        for tail in ADVERSARIAL_TAILS
    ]


def _random_texts(seed: int, tokens: list[str], longest: int, count: int) -> list[str]:
    rng = random.Random(seed)
    return [
        "".join(rng.choice(tokens) for _ in range(rng.randint(1, longest))) for _ in range(count)
    ]


@functools.lru_cache(maxsize=1)
def _corpus() -> tuple[str, ...]:
    texts = list(ORDINARY)
    for unit in ADVERSARIAL_UNITS:
        texts.extend(_adversarial(unit))
    texts.extend(_random_texts(338, RANDOM_TOKENS, 14, 4000))
    texts.extend(_random_texts(339, RUN_TOKENS, 30, 4000))
    return tuple(texts)


def _key(match: re.Match[str] | None) -> tuple[tuple[int, int], tuple[str | None, ...]] | None:
    return None if match is None else (match.span(), match.groups())


def _assert_same_match(text: str) -> None:
    assert _key(diff._search_negated_true(text)) == _key(OLD_RE.search(text)), ascii(text)


class _CountingPattern:
    """Stands in for a compiled pattern and counts how often it is tried.

    `match` is one attempt at one position. `search` on the full pattern is
    what `main` called; a regex search with nothing to find begins the pattern
    at every place a cue starts, so it is counted as one attempt for each.
    """

    def __init__(self, pattern: re.Pattern[str]) -> None:
        self._pattern = pattern
        self.attempts = 0
        self.found = 0

    def match(self, text: str, pos: int = 0) -> re.Match[str] | None:
        self.attempts += 1
        result = self._pattern.match(text, pos)
        self.found += result is not None
        return result

    def search(self, text: str) -> re.Match[str] | None:
        result = self._pattern.search(text)
        starts = [m.start() for m in OLD_CUE_START_RE.finditer(text)]
        self.attempts += sum(1 for s in starts if result is None or s <= result.start())
        return result


def _full_pattern_attempts(monkeypatch: pytest.MonkeyPatch, text: str) -> int:
    counter = _CountingPattern(REAL_RE)
    monkeypatch.setattr(diff, "_NEGATED_TRUE_RE", counter)
    extract_slots(text, BOOL_SPEC)
    return counter.attempts


# --- the pattern itself is the one that was there ---------------------------


def test_the_pattern_is_unchanged() -> None:  # control
    assert diff._NEGATED_TRUE_RE.pattern == OLD_PATTERN
    assert diff._NEGATED_TRUE_RE.flags == OLD_RE.flags


# --- the new search returns what the old search returned --------------------


@pytest.mark.parametrize("unit", ADVERSARIAL_UNITS, ids=[ascii(u) for u in ADVERSARIAL_UNITS])
def test_the_search_agrees_with_the_old_pattern_on_repeated_cues(unit: str) -> None:
    for text in _adversarial(unit):
        _assert_same_match(text)


@pytest.mark.parametrize("text", ORDINARY, ids=[ascii(t) for t in ORDINARY])
def test_the_search_agrees_with_the_old_pattern_on_ordinary_text(text: str) -> None:
    _assert_same_match(text)
    _assert_same_match(text.lower())


@pytest.mark.parametrize(
    ("seed", "tokens", "longest"),
    [
        (338, RANDOM_TOKENS, 14),
        (339, RUN_TOKENS, 30),
        (340, RANDOM_TOKENS, 40),
        (341, RUN_TOKENS, 8),
    ],
    ids=["mixed", "runs", "mixed-long", "runs-short"],
)
def test_the_search_agrees_with_the_old_pattern_on_generated_text(
    seed: int, tokens: list[str], longest: int
) -> None:
    for text in _random_texts(seed, tokens, longest, 5000):
        _assert_same_match(text)


def test_the_corpus_holds_matches_and_misses_and_reaches_the_skip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A corpus the skip never fires on, or that never matches, proves nothing.
    corpus = _corpus()
    matched = sum(1 for text in corpus if OLD_RE.search(text) is not None)
    assert 500 < matched < len(corpus) - 500
    glued = _CountingPattern(diff._CUE_GLUED_TERM_RE)
    monkeypatch.setattr(diff, "_CUE_GLUED_TERM_RE", glued)
    for text in corpus:
        diff._search_negated_true(text)
    skipped = glued.attempts - glued.found
    assert skipped > 500  # a later cue of a failed run was skipped
    assert glued.found > 50  # a later cue of a failed run matched a glued term


def test_the_boolean_reading_agrees_with_the_old_pattern_on_the_whole_corpus() -> None:  # control
    for text in _corpus():
        lowered = text.lower()
        if OLD_RE.search(lowered) or diff._BOOL_FALSE_RE.search(lowered):
            expected: bool | None = False
        elif diff._BOOL_TRUE_RE.search(lowered):
            expected = True
        else:
            expected = None
        assert diff._extract_boolean(lowered) is expected, ascii(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("___no" * 400, None),
        ("___no" * 400 + " allowed", False),
        ("___no" * 400 + ". Allowed", True),
        ("no_" * 400 + "allowed", False),
        ("x_no_" * 400 + " and so it is allowed", True),
        ("Refunds are not allowed.", False),
        ("Refunds are allowed.", True),
    ],
    ids=[
        "run",
        "run-then-term",
        "run-stop-term",
        "glued-term",
        "run-far-term",
        "plain-no",
        "plain",
    ],
)
def test_a_long_run_of_cues_reads_as_it_did(text: str, expected: bool | None) -> None:  # control
    assert extract_slots(text, BOOL_SPEC).get("b") is expected


# --- the scaling, as a count of attempts ------------------------------------


@pytest.mark.parametrize("unit", ["___no", "no_", "x_no_", "not_", "never_cannot_"])
@pytest.mark.parametrize("count", [3, 300, 3000])
def test_one_run_is_tried_at_most_twice_however_many_cues_it_holds(
    monkeypatch: pytest.MonkeyPatch, unit: str, count: int
) -> None:
    # On main the pattern was tried once per cue: `count` times, each reading
    # the rest of the run. Now: the first cue, and the cue that ends the run.
    text = unit * count
    assert len(RUN_RE.findall(text)) == 1
    assert len(OLD_CUE_START_RE.findall(text)) >= count
    assert _full_pattern_attempts(monkeypatch, text) <= 2


def test_the_attempts_are_bounded_by_the_runs_in_the_text_across_the_corpus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    over = []
    for text in _corpus():
        lowered = text.lower()
        attempts = _full_pattern_attempts(monkeypatch, lowered)
        if attempts > 2 * len(RUN_RE.findall(lowered)):
            over.append((ascii(text[:60]), attempts))
    assert over == []


def test_many_short_runs_are_each_still_tried(monkeypatch: pytest.MonkeyPatch) -> None:  # control
    # The skip is per run. Cues in separate runs are separate attempts, each
    # bounded by the two-filler window, as before.
    text = "no " * 300
    assert _full_pattern_attempts(monkeypatch, text) == 300
