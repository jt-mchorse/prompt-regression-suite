"""A negation is still a negation when it is emphasised, quoted or hyphenated (#325).

`_NEGATED_TRUE_RE` required bare whitespace between the cue, the filler words
and the positive term, and used `\\b` (which treats `_` as a letter) at the
cue's edges. Measured on main 8aba0ff, a boolean slot read True from:

    "Refunds are **not** allowed."
    "Refunds are _not_ allowed."
    "Refunds are not-allowed."
    "Refunds **aren't** allowed."
    "Refunds are **never** allowed."

Every row goes through `diff_slots`, the entry point a real diff uses, with
the text in its original case.
"""

from __future__ import annotations

import pytest

from prompt_regression.diff import diff_slots

SPEC = {"refund_allowed": {"type": "boolean", "description": "x"}}

RSQ = "\u2019"  # right single quotation mark, the typographic apostrophe
LSQ = "\u2018"
LDQ = "\u201c"
RDQ = "\u201d"
EM_DASH = "\u2014"
EN_DASH = "\u2013"


def _value(text: str) -> object:
    return diff_slots(SPEC, text)[0].actual_value


# Read True on main.
INVERTED = [
    # markdown emphasis on the cue
    "Refunds are **not** allowed.",
    "Refunds are *not* allowed.",
    "Refunds are _not_ allowed.",
    "Refunds are __not__ allowed.",
    "Refunds are ***not*** allowed.",
    "Refunds are `not` allowed.",
    "Refunds are *never* allowed.",
    "Refunds are **never** allowed.",
    "Refunds **cannot** be enabled.",
    # emphasis on the term, or on both
    "Refunds are not **allowed**.",
    "Refunds are not *allowed*.",
    "Refunds are not `allowed`.",
    "Refunds are **not** currently **allowed**.",
    # hyphenated
    "Refunds are not-allowed.",
    "Refunds are not\u2010allowed.",
    "Refunds are not\u2011allowed.",
    "Refunds are not-yet-allowed.",
    "Refunds are never-allowed.",
    # quoted term
    'Refunds are not "allowed".',
    f"Refunds are not {LDQ}allowed{RDQ}.",
    "Refunds are not 'allowed'.",
    f"Refunds are not {LSQ}allowed{RSQ}.",
    # a bracketed filler word
    "Refunds are not (yet) allowed.",
    "Refunds are not [currently] allowed.",
    # contractions, straight and typographic apostrophe
    "Refunds **aren't** allowed.",
    f"Refunds **aren{RSQ}t** allowed.",
    "Refunds _aren't_ allowed.",
    f"Refunds *can{RSQ}t* be enabled.",
    "Refunds aren't **allowed**.",
    f"Refunds aren{RSQ}t-allowed.",
    # uppercase
    "Refunds are **NOT** allowed.",
    "Refunds are *NOT* allowed.",
    "Refunds are _NOT_ allowed.",
    "Refunds are NOT-ALLOWED.",
]

# Read as missing (None) on main: `\b` found neither a cue nor a term beside `_`.
MISSING_ON_MAIN = [
    "Refunds are not _allowed_.",
    "Refunds are _not allowed_.",
    "status: not_allowed",
]


@pytest.mark.parametrize("text", INVERTED + MISSING_ON_MAIN)
def test_an_emphasised_or_punctuated_negation_is_false(text: str) -> None:
    assert _value(text) is False


@pytest.mark.parametrize("term", ["yes", "true", "allowed", "permitted", "enabled"])
def test_every_positive_term_is_covered(term: str) -> None:
    assert _value(f"That is **not** {term}.") is False
    assert _value(f"That is not-{term}.") is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Spellings that were already right.
        ("Refunds are allowed.", True),
        ("Refunds are not allowed.", False),
        ("Refunds are **not allowed**.", False),
        ("Refunds aren't allowed.", False),
        (f"Refunds aren{RSQ}t allowed.", False),
        ("Refunds are never allowed.", False),
        ("Refunds are no longer allowed.", False),
        ("Refunds are **no longer** allowed.", False),
        ("Refunds are NOT allowed.", False),
        ("Refunds AREN'T allowed.", False),
        ("Refunds are denied.", False),
        ("We will look into it.", None),
        # Emphasis with no negation is not a negation.
        ("Refunds are **allowed**.", True),
        ("Refunds are *enabled* and not limited.", True),
        # The window is still two filler words.
        ("refunds are not the subject of this policy, however processing is allowed", True),
        ("It is not a b c allowed.", True),
        # A mark that can end a clause is not crossed: the second clause is a
        # separate statement, and it says the refund is allowed.
        ("If not, refunds are allowed.", True),
        ("It is not. Refunds are allowed.", True),
        ("Is it not? Refunds are allowed.", True),
        ("Surely not! Refunds are allowed.", True),
        ("It is not; refunds are allowed.", True),
        ("It is not: refunds are allowed.", True),
        (f"It is not {EM_DASH} refunds are allowed.", True),
        (f"It is not{EM_DASH}refunds are allowed.", True),
        (f"It is not {EN_DASH} refunds are allowed.", True),
        # ...which leaves this one reading True; see the comment on `_GAP`.
        ("Refunds are not, however, allowed.", True),
        # A bracket is not crossed, only a whole bracketed filler word.
        ("It is not (refunds are allowed).", True),
        # A struck-out "not" is not a negation.
        ("Refunds are ~~not~~ allowed.", True),
        # A possessive apostrophe is inside a word, not a quote around one.
        ("That is not John's allowed list.", True),
        # One underscore-joined identifier is one filler word, never split.
        ("That is not is_allowed.", None),
        # Left out on purpose (#325): U+2018 as an apostrophe, no apostrophe.
        (f"Refunds aren{LSQ}t allowed.", True),
        ("Refunds arent allowed.", True),
        # The term alone inside `_..._` did not move in #325 and read missing;
        # #333 made a word-edge underscore emphasis for the positive pattern too.
        ("Refunds are _allowed_.", True),
    ],
)
def test_neighbouring_spellings_do_not_move(text: str, expected: object) -> None:
    assert _value(text) is expected


def test_a_long_run_of_gap_marks_or_joined_words_has_one_reading() -> None:
    """Neither run reaches a term, so the answer is the positive word alone."""
    assert _value("not " + "_" * 500 + " x. Refunds are allowed.") is True
    assert _value("not " + "a_" * 500 + "b. Refunds are allowed.") is True
