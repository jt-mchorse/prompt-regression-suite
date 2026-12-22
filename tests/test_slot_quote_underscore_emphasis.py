"""A single-quoted value inside underscore emphasis is a quoted value (#348).

Every guard on the single-quote arm of `_QUOTED_RE` was written with `\\w`,
and `\\w` takes `_`. So `_'Pro'_` was refused at both apostrophes and a string
slot was `missing` where `*'Pro'*` and `_"Pro"_` read `Pro`. A run of one to
three underscores beside either apostrophe is now looked through, and whatever
is beyond the run is judged as it was.
"""

from __future__ import annotations

import pytest

from prompt_regression.diff import diff_response, extract_slots
from prompt_regression.schema import CanonicalResponse, Prompt, ResponseShape, Snapshot

# No word of the description or the name appears in any text below, so the
# keyword fallback never answers and the slot is read from a quoted span only.
_SPEC = {"tier": {"type": "string", "description": "Subscription level"}}


def _read(text: str) -> object:
    return extract_slots(text, _SPEC).get("tier")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("You are currently on _'Pro'_.", "Pro"),
        ("You are currently on __'Pro'__.", "Pro"),
        ("You are currently on ___'Pro'___.", "Pro"),
        ("_'Pro'_", "Pro"),
        ("(_'Pro'_)", "Pro"),
        ("Plan: _'Team Plus'_, billed yearly.", "Team Plus"),
        ("You are on _'Pro'_ and not on _'Free'_.", "Pro"),
        ("You are on *_'Pro'_*.", "Pro"),
        ("You are on **_'Pro'_**.", "Pro"),
        ("Size _'S'_ or _'M'_.", "S"),
        ("The value is _'snake_case'_.", "snake_case"),
        ("The method is _'__init__'_.", "__init__"),
        # The emphasis wraps a phrase and the quote sits at one end of it.
        ("_You are currently on 'Pro'_.", "Pro"),
        ("__You are currently on 'Pro'__.", "Pro"),
        ("_'Pro' is what you are on_.", "Pro"),
        ("__'Pro' is what you are on__.", "Pro"),
    ],
)
def test_a_quoted_value_in_underscore_emphasis_is_read(text: str, expected: str) -> None:
    assert _read(text) == expected


@pytest.mark.parametrize("mark", ["_", "__", "___"])
def test_the_underscore_form_reads_what_the_asterisk_form_reads(mark: str) -> None:
    star = "*" * len(mark)
    assert _read(f"You are currently on {star}'Pro'{star}.") == "Pro"  # control: main reads it
    assert _read(f"You are currently on {mark}'Pro'{mark}.") == "Pro"


@pytest.mark.parametrize(
    "text",
    [
        "You are currently on 'Pro'.",
        "You are currently on *'Pro'*.",
        "You are currently on **'Pro'**.",
        'You are currently on _"Pro"_.',
        'You are currently on __"Pro"__.',
        "my_var='Pro'",
        "my_var = 'Pro'",
        "It's the 'Pro' one.",
    ],
)
def test_control_spellings_main_already_read(text: str) -> None:
    assert _read(text) == "Pro"


@pytest.mark.parametrize(
    "text",
    [
        # beyond the run: a letter or digit before the opener
        "You are on x_'Pro'_.",
        "You are on x__'Pro'__.",
        "You are on x___'Pro'___.",
        "You are on 9_'Pro'_.",
        "You are on plan_'Pro'.",
        # beyond the run: an attaching mark before the opener
        "You are on it._'Pro'_.",
        "You are on (it)_'Pro'_.",
        "You are on (it)__'Pro'__.",
        # beyond the run: a letter or digit after the closer
        "You are on _'Pro'_s.",
        "You are on _'Pro'_x.",
        "You are on 'Pro'_s.",
        "You are on 'Pro'__init.",
        "You are on 'Pro'___9.",
        # four or more underscores are a blank, not emphasis
        "You are on ____'Pro'____.",
        "You are on ____'Pro'.",
        "You are on 'Pro'____.",
        "You are on _____'Pro'_____.",
    ],
)
def test_control_beyond_the_run_is_judged_as_before(text: str) -> None:
    assert _read(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "I don't know.",
        "I don't know and I can't say.",
        "We store users' data.",
        "The users' data and the admins' data.",
        "It's snake_case's fault.",
        "snake_case's value isn't set and that's fine.",
        "'tis the season for customers' data.",
        "_x_'s value is the users' choice.",
        "_x_'s and _y_'s values.",
        "rock 'n' roll",
        "rock 'n' roll and the fans' choice",
        "__init__'s job isn't done.",
        "__init__'s and __repr__'s jobs.",
        "_Acme_'s offer and the users' data",
        "__Acme__'s offer and the users' data",
        "self._name's value is the users' data",
        "_private's value and the users' data",
        "user_name's value and the users' data",
        "the customers_' records and the users' data",
    ],
)
def test_control_word_internal_apostrophes_are_still_not_quotes(text: str) -> None:
    assert _read(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "_don't_ touch the users' data",
        "_It's_ fine and the users' data is safe",
        "the _users'_ data and the _admins'_ data",
        "the __users'__ data and the __admins'__ data",
        "the _customers'_ records aren't the _users'_ records",
        "_y'all_ keep the users' data",
    ],
)
def test_control_an_emphasised_contraction_or_possessive_opens_nothing(text: str) -> None:
    assert _read(text) is None


@pytest.mark.parametrize(
    "text",
    [
        # An elision or a tail in emphasis must not open where the bare one
        # does not (#297, #301): the closing run is not part of the word.
        "_'til_ the customers' tickets",
        "__'til__ the customers' tickets",
        "_'tis_ the season for customers' data",
        "_'em_ and the users' data",
        "_'Cause_ of the users' data",
        "rock _'n'_ roll and the fans' choice",
        "__'n'__ roll and the fans' choice",
        "the _'90s_ and our customers' records",
        "_'s_ is a suffix, and so is the users' one",
        "_'ll_ is a suffix, and so is the users' one",
        "Acme _'s_ offer and the users' data",
    ],
)
def test_control_an_emphasised_elision_or_tail_does_not_open(text: str) -> None:
    assert _read(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A quoted word that merely starts like an elision or a tail is a value.
        ("You are on _'til_then'_.", "til_then"),
        ("You are on _'Standard'_.", "Standard"),
        ("You are on _'s_class'_.", "s_class"),
        ("You are on _'T'_.", "T"),
    ],
)
def test_a_value_that_starts_like_an_elision_is_still_read(text: str, expected: str) -> None:
    assert _read(text) == expected


class _Same:
    """Every text embeds to one vector, so only the slots decide the verdict."""

    model_name = "same-vector"

    def embed(self, text: str) -> list[float]:
        return [1.0, 0.0]


def _snapshot() -> Snapshot:
    return Snapshot(
        id="tier",
        prompt=Prompt(model="claude-haiku-4-5", user="Which one am I on?"),
        response_shape=ResponseShape(semantic_categories=[], structured_slots=_SPEC),
        canonical=CanonicalResponse(
            text="You are currently on 'Pro'.",
            embedding=[1.0, 0.0],
            embedding_model="same-vector",
        ),
        created_at="2026-01-01T00:00:00Z",
    )


@pytest.mark.parametrize(
    "candidate",
    [
        "You are currently on _'Pro'_.",
        "You are currently on __'Pro'__.",
    ],
)
def test_the_diff_passes_the_underscore_spelling(candidate: str) -> None:
    star = diff_response(snapshot := _snapshot(), "You are currently on *'Pro'*.", embedder=_Same())
    assert star.verdict == "pass"  # control: main passes it
    assert diff_response(snapshot, candidate, embedder=_Same()).verdict == "pass"


def test_control_the_diff_still_fails_an_answer_with_no_value() -> None:
    result = diff_response(_snapshot(), "I don't know and I can't say.", embedder=_Same())
    assert result.verdict == "fail"
