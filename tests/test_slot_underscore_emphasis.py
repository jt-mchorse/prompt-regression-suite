"""Underscore emphasis no longer hides a number or a yes/no word (#333).

`\\w` takes `_`, and three patterns in `prompt_regression/diff.py` still used
it at a value's edges after #325 fixed the negation cue: both guards of
`_NUMBER_RE`, and the `\\b` pair around `_BOOL_TRUE_RE` and `_BOOL_FALSE_RE`.
Measured on main 6b3045e:

    "The window is _14_ days."                  number slot missing (`**14**` read 14)
    "Order 4417: the window is _14_ days."      number slot 4417
    "_Yes_"                                     boolean slot missing (`**Yes**` read True)
    "Is a refund allowed? _No_."                boolean slot True
    "Allowed: _false_"                          boolean slot True

A run of one to three underscores at a word edge is now emphasis. An
underscore between two letters or digits is still part of an identifier, so
`window_14`, `1_000`, `refund_allowed` and `allow_no_reply` read as before.

Every row goes through `diff_slots`, the entry point a real diff uses.
"""

from __future__ import annotations

import random
import re

import pytest

from prompt_regression.diff import (
    _BOOL_FALSE_RE,
    _BOOL_TRUE_RE,
    _NUMBER_RE,
    canonical_slot_failures,
    diff_slots,
)

NUM_SPEC = {"refund_days": {"type": "number", "description": "Number of days"}}
INT_SPEC = {"refund_days": {"type": "integer", "description": "Number of days"}}
BOOL_SPEC = {"refund_allowed": {"type": "boolean", "description": "Whether a refund is allowed"}}


def _number(text: str) -> object:
    return diff_slots(NUM_SPEC, text)[0].actual_value


def _boolean(text: str) -> object:
    return diff_slots(BOOL_SPEC, text)[0].actual_value


# ---- number slot ----------------------------------------------------------

# Read `missing` on main, or (the second row) a different number.
NUMBER_NOW_READ = [
    ("The window is _14_ days.", 14.0),
    ("Order 4417: the window is _14_ days.", 14.0),
    ("The window is __14__ days.", 14.0),
    ("The window is ___14___ days.", 14.0),
    ("_14_ days is the window.", 14.0),
    ("The window in days: _14_", 14.0),
    ("The window is _14_.", 14.0),
    ("The window is _14_, in days.", 14.0),
    ("The window is (_14_) days.", 14.0),
    ("_14_-day window", 14.0),
    # the emphasis spans more than the number, so only one side touches it
    ("The window is _14 days_.", 14.0),
    ("_The window is 14_ days.", 14.0),
    # every token shape the grammar reads
    ("The window is _-14_ days.", -14.0),
    ("The window is _14.5_ days.", 14.5),
    ("The window is _1,000_ days.", 1000.0),
    ("The window is _.5_ days.", 0.5),
    # two emphasised numbers: the one nearer the hint word, as without emphasis
    ("The window is _14_ to _30_ days.", 30.0),
]


@pytest.mark.parametrize(("text", "expected"), NUMBER_NOW_READ)
def test_a_number_inside_underscore_emphasis_is_read(text: str, expected: float) -> None:
    assert _number(text) == expected


@pytest.mark.parametrize(("text", "expected"), NUMBER_NOW_READ)
def test_underscore_emphasis_reads_what_asterisk_emphasis_reads(text: str, expected: float) -> None:
    # Control: green on main too. `*` was never a word character.
    assert _number(text.replace("_", "*")) == expected


def test_an_integer_slot_reads_the_same_token() -> None:
    delta = diff_slots(INT_SPEC, "The window is _14_ days.")[0]
    assert (delta.actual_value, delta.status) == (14, "ok")
    # #211's loud failure survives the emphasis: a fraction in an integer slot.
    delta = diff_slots(INT_SPEC, "The window is _14.5_ days.")[0]
    assert (delta.actual_value, delta.status) == (14.5, "type_mismatch")


# An underscore between two letters or digits is part of an identifier.
# Controls: every row reads the same on main.
NUMBER_UNCHANGED = [
    ("window_14 days", None),
    ("snake_case_14_days", None),
    ("refund_days_14: yes", None),
    ("1_000 days", None),
    ("14_000 days", None),
    ("14_days", None),
    ("days_14", None),
    ("v2_14 days", None),
    ("x_14_ days", None),
    ("_14_x days", None),
    ("_14_days_", None),
    ("_x_14 days", None),
    ("é_14 days", None),
    ("_14_é days", None),
    ("refund_days: 14", 14.0),
    ("id_7 then 14 days", 14.0),
    ("__init__ takes 14 days", 14.0),
    ("_private 14 days", 14.0),
    ("_The window is 14 days._", 14.0),
    ("The window is 14 days.", 14.0),
    # four or more underscores are a fill-in blank, not emphasis
    ("The window is ____14____ days.", None),
    ("The window is a____14 days.", None),
    # the emphasis does not hide what the start guard refuses: a `.` or a dash
    ("window-_14_ days", None),
    ("window–_14_ days", None),
    ("3._5_ days", 3.0),
    ("_2_^10 days", 10.0),
]


@pytest.mark.parametrize(("text", "expected"), NUMBER_UNCHANGED)
def test_an_identifier_or_a_guarded_number_reads_as_before(text: str, expected: object) -> None:
    assert _number(text) == expected


# ---- boolean slot ---------------------------------------------------------

# Read True on main: the emphasised negative was invisible, the plain positive was not.
BOOLEAN_INVERTED = [
    "Is a refund allowed? _No_.",
    "Your request to be allowed a refund is _denied_.",
    "Allowed: _false_",
    "Allowed? __No__.",
    "Allowed? ___No___.",
    "The feature you want enabled is _disabled_.",
    "Your request to be permitted a refund was _refused_.",
]

# Read `missing` on main.
BOOLEAN_NOW_READ = [
    ("_Yes_", True),
    ("__Yes__", True),
    ("___Yes___", True),
    ("_Yes_, a refund is possible.", True),
    ("The answer is _yes_.", True),
    ("A refund is _allowed_.", True),
    ("A refund is _permitted_ here.", True),
    ("The feature is _enabled_.", True),
    ("Correct: _true_", True),
    ("The answer: _no_", False),
    ("(_no_)", False),
    ("The feature is _disabled_.", False),
    ("The request was _refused_.", False),
    ("The request was _denied_.", False),
    ("The claim is _false_.", False),
    # the emphasis spans the sentence, so only one side touches the word
    ("_Yes, you can get one._", True),
    ("_No, you cannot get one._", False),
    # beside an identifier that holds a term: the identifier is still not read
    ("The setting refund_allowed is _false_.", False),
]


@pytest.mark.parametrize("text", BOOLEAN_INVERTED)
def test_an_emphasised_negative_beside_a_plain_positive_is_false(text: str) -> None:
    assert _boolean(text) is False


@pytest.mark.parametrize(("text", "expected"), BOOLEAN_NOW_READ)
def test_a_yes_no_word_inside_underscore_emphasis_is_read(text: str, expected: bool) -> None:
    assert _boolean(text) is expected


@pytest.mark.parametrize(
    "text", BOOLEAN_INVERTED + [text for text, _expected in BOOLEAN_NOW_READ if "_ " not in text]
)
def test_underscore_emphasis_reads_the_boolean_asterisk_emphasis_reads(text: str) -> None:
    # Control: the `*` form is green on main too. Rows with an identifier in
    # them (`refund_allowed`) are left out: swapping its `_` would split it.
    assert _boolean(text) is _boolean(text.replace("_", "*"))


@pytest.mark.parametrize(
    "term", ["yes", "true", "allowed", "permitted", "enabled", "no", "false", "refused", "denied"]
)
def test_every_term_is_read_inside_emphasis(term: str) -> None:
    assert _boolean(f"_{term}_") is _boolean(term)
    assert _boolean(term) is not None


# Controls: every row reads the same on main.
BOOLEAN_UNCHANGED = [
    ("refund_allowed", None),
    ("refund_allowed: true", True),
    ("refund_allowed: false", False),
    ("allow_no_reply", None),
    ("allow_no_reply: true", True),
    ("is_enabled", None),
    ("enabled_flag", None),
    ("yes_no", None),
    ("_yes_no_", None),
    ("no_reply", None),
    ("true_value", None),
    ("is_true", None),
    ("x_no_ y", None),
    ("_no_x", None),
    ("é_yes", None),
    ("yes_é", None),
    ("status: is_allowed", None),
    ("status: not_allowed", False),
    ("It is _not_ allowed.", False),
    ("It is _not allowed_.", False),
    ("Yes, a refund is allowed.", True),
    ("No.", False),
    ("nothing here", None),
    # four or more underscores are a fill-in blank, not emphasis
    ("____yes____", None),
    ("a____yes", None),
]


@pytest.mark.parametrize(("text", "expected"), BOOLEAN_UNCHANGED)
def test_an_identifier_holding_a_term_reads_as_before(text: str, expected: object) -> None:
    assert _boolean(text) is expected


# ---- the two entry points the issue measured ------------------------------

BOTH = {**INT_SPEC, **BOOL_SPEC}


def test_an_underscore_emphasised_answer_passes_its_own_slots() -> None:
    # `diff` failed this candidate with both slots missing, and
    # `update --canonical` refused it as failing the snapshot's own slots.
    text = "_Yes_, you can get a refund within _14_ days of purchase."
    assert [(d.name, d.actual_value, d.status) for d in diff_slots(BOTH, text)] == [
        ("refund_days", 14, "ok"),
        ("refund_allowed", True, "ok"),
    ]
    assert canonical_slot_failures(BOTH, text) == []


def test_the_asterisk_form_of_that_answer_already_passed() -> None:
    # Control: green on main.
    text = "**Yes**, a refund is allowed within **14** days of purchase."
    assert canonical_slot_failures(BOTH, text) == []


# ---- nothing without an underscore moves -----------------------------------

_OLD_TRUE = re.compile(r"\b(yes|true|allowed|permitted|enabled)\b", re.IGNORECASE)
_OLD_FALSE = re.compile(r"\b(no|false|not\s+allowed|refused|disabled|denied)\b", re.IGNORECASE)
_PIECES = [
    *(
        [
            "yes",
            "no",
            "true",
            "false",
            "allowed",
            "not",
            "refused",
            "disabled",
            "denied",
            "enabled",
            "permitted",
        ]
    ),
    *(["14", "5", "1,000", ".5", "3.5", "e", "x", "10", "a", "é"]),
    *(" ", "  ", "\n", ".", ",", "-", "–", "*", "**", "(", ")", "'", '"', "%", "^", "+", ":"),
]


def _corpus(seed: int, count: int, pieces: list[str]) -> list[str]:
    rng = random.Random(seed)
    return ["".join(rng.choice(pieces) for _ in range(rng.randint(1, 8))) for _ in range(count)]


def test_without_an_underscore_the_boolean_patterns_match_what_word_boundaries_matched() -> None:
    # Control: green on main, where the patterns ARE the `\b` ones.
    for text in _corpus(333, 20_000, _PIECES):
        for new, old in ((_BOOL_TRUE_RE, _OLD_TRUE), (_BOOL_FALSE_RE, _OLD_FALSE)):
            assert [m.span(1) for m in new.finditer(text)] == [
                m.span(1) for m in old.finditer(text)
            ], text


def test_an_underscore_only_ever_reads_as_emphasis_or_as_a_letter() -> None:
    # With underscores in the mix, each number the new pattern finds is one
    # the pattern finds when every underscore is a space (emphasis read as
    # nothing), at the same position. An underscore never makes a new token.
    for text in _corpus(334, 20_000, [*_PIECES, "_", "_", "__", "___", "____"]):
        spaced = {(m.span(), m.group(0)) for m in _NUMBER_RE.finditer(text.replace("_", " "))}
        for match in _NUMBER_RE.finditer(text):
            assert (match.span(), match.group(0)) in spaced, text


def test_a_long_underscore_run_is_matched_in_linear_time() -> None:
    import time

    text = ("_" * 5000 + "14" + "_" * 5000 + " yes_" * 2000) * 2
    start = time.perf_counter()
    diff_slots(BOTH, text)
    # Measured at about 2 ms; the bound only has to catch a quadratic blow-up.
    assert time.perf_counter() - start < 5.0
