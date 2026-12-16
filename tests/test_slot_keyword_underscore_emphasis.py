"""A description keyword in underscore emphasis is found (#343).

`_keyword_pattern` bounded a keyword with "no word character on either side",
and `\\w` takes `_`. So `plan_` and `days_` were refused, and a keyword wrapped
in underscore emphasis was never found. Measured on main 355db4a:

    "You are on the _Pro plan_."                 string slot missing (`*Pro plan*` read)
    "Order 4417: ... the window is _14.5 days_." integer slot 4417, status ok
                                                 (`**14.5 days**` read 14.5, type_mismatch)

#337 gave numbers and yes/no words the rule that a run of one to three
underscores at a word edge is emphasis; this gives the keyword the same rule.
An underscore between two letters or digits still joins a word, so `plan_b`,
`my_plan` and `plan_name` are not the keyword `plan`.

Rows marked "control" read the same on main; the rest were red there.
"""

from __future__ import annotations

import random
import re

import pytest

from prompt_regression.diff import (
    _UNSPACED,
    HashEmbedder,
    _keyword_pattern,
    canonical_slot_failures,
    diff_slots,
    extract_slots,
)

# The slot is named `tier` so that the only keyword is the description's.
STR_SPEC = {"tier": {"type": "string", "description": "plan"}}
INT_SPEC = {"refund_days": {"type": "integer", "description": "days"}}
NUM_SPEC = {"refund_days": {"type": "number", "description": "days"}}


def _string(text: str, spec: dict[str, dict[str, str]] = STR_SPEC) -> tuple[str, object]:
    delta = diff_slots(spec, text)[0]
    return delta.status, delta.actual_value


def _find(kw: str, text: str) -> tuple[int, int] | None:
    found = re.search(_keyword_pattern(kw), text, re.IGNORECASE)
    return found.span() if found else None


# ---- string slot ----------------------------------------------------------

# (text, the sentence the slot reads). Each was `missing` on main.
STRING_NOW_READ = [
    ("You are on the _Pro plan_.", "You are on the _Pro plan_."),
    ("You are on the __Pro plan__.", "You are on the __Pro plan__."),
    ("You are on the ___Pro plan___.", "You are on the ___Pro plan___."),
    ("You are on the _plan_ called Pro.", "You are on the _plan_ called Pro."),
    ("You are on the _plan called Pro_.", "You are on the _plan called Pro_."),
    ("Pro is your _plan_", "Pro is your _plan_"),
    ("_Plan_: Pro", "_Plan_: Pro"),
    ("_Pro plan_, billed monthly.", "_Pro plan_, billed monthly."),
    ("Both _plans_ qualify.", "Both _plans_ qualify."),
    ("Hello. You are on the _Pro plan_! Thanks.", "You are on the _Pro plan_!"),
    ("(_Pro plan_)", "(_Pro plan_)"),
    ("*_Pro plan_*", "*_Pro plan_*"),
]


@pytest.mark.parametrize(("text", "sentence"), STRING_NOW_READ)
def test_a_keyword_in_underscore_emphasis_is_found(text: str, sentence: str) -> None:
    assert _string(text) == ("ok", sentence)
    assert canonical_slot_failures(STR_SPEC, text) == []


@pytest.mark.parametrize(("text", "sentence"), STRING_NOW_READ)
def test_the_underscore_form_reads_like_the_asterisk_form(text: str, sentence: str) -> None:
    status, value = _string(text.replace("_", "*"))
    assert (status, value) == ("ok", sentence.replace("_", "*"))
    assert _string(text) == (status, sentence)


def test_the_issues_two_slot_example() -> None:
    specs = {
        "refund_days": {"type": "integer", "description": "days"},
        "plan_name": {"type": "string", "description": "plan"},
    }
    text = "You are on the _Pro plan_. The refund window is _14 days_ from purchase."
    assert extract_slots(text, specs) == {
        "refund_days": 14,
        "plan_name": "You are on the _Pro plan_.",
    }


def test_a_snake_case_slot_name_in_emphasis_is_found() -> None:
    spec = {"plan_name": {"type": "string", "description": ""}}
    assert _string("The _plan_name_ field is Pro.", spec) == (
        "ok",
        "The _plan_name_ field is Pro.",
    )


# ---- number slot: the hint word ---------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Order 4417: you are on the Pro plan and the refund window is _14.5 days_.", 14.5),
        ("Order 4417: you are on the Pro plan and the refund window is __14.5 days__.", 14.5),
        ("Order 4417: the refund window, in _days_, is 14.5.", 14.5),
        ("Order 4417: the refund window is 14.5 _days_.", 14.5),
    ],
)
def test_an_emphasised_hint_word_ranks_the_number_beside_it(text: str, value: float) -> None:
    delta = diff_slots(INT_SPEC, text)[0]
    assert (delta.status, delta.actual_value) == ("type_mismatch", value)
    starred = diff_slots(INT_SPEC, text.replace("_", "*"))[0]
    assert (starred.status, starred.actual_value) == ("type_mismatch", value)
    assert diff_slots(NUM_SPEC, text)[0].actual_value == value


def test_an_emphasised_hint_word_ranks_an_integer() -> None:
    text = "Order 4417: the refund window is _14 days_ from purchase."
    delta = diff_slots(INT_SPEC, text)[0]
    assert (delta.status, delta.actual_value) == ("ok", 14)


# ---- controls: an underscore inside a word still joins it -------------------

STILL_ONE_WORD = [
    "Set plan_b now.",
    "Set my_plan now.",
    "The plan_name field is empty.",
    "The _plan_name_ field is empty.",
    "Use the_plan_ here.",
    "Use _plan_b_ here.",
    "Use _plan_s here.",
    "Use plan__b here.",
    "Use plan___b here.",
    "Use a___plan here.",
    "Use plan_2 here.",
    "Use 2_plan here.",
    "Fill in: plan____",
    "Fill in: ____plan",
    "Fill in: _____plan_____",
    "プラン_plan",
    "plan_プラン",
    "The planet is not covered.",
    "An explanation follows.",
]


@pytest.mark.parametrize("text", STILL_ONE_WORD)
def test_control_a_joined_or_blank_filled_keyword_is_still_missing(text: str) -> None:
    assert _string(text) == ("missing", None)


@pytest.mark.parametrize(
    ("text", "kw", "span"),
    [
        ("the Pro plan.", "plan", (8, 12)),
        ("the Pro plans.", "plan", (8, 13)),
        ("您的plan是Pro", "plan", (2, 6)),
        ("_プラン_はProです。", "プラン", (1, 4)),
        ("the plan_name field", "plan_name", (4, 13)),
    ],
)
def test_control_keywords_without_emphasis_match_as_before(
    text: str, kw: str, span: tuple[int, int]
) -> None:
    assert _find(kw, text) == span


def test_the_match_starts_at_the_keyword_not_at_the_underscore() -> None:
    # `_extract_number` ranks numbers by distance to this position.
    assert _find("days", "is _14.5 days_.") == (9, 13)
    assert _find("plan", "the __plans__ here") == (6, 11)


# ---- controls: the three open slot-matching decisions are not touched -------


def test_control_generic_description_words_still_count_303() -> None:
    spec = {
        "plan_name": {
            "type": "string",
            "description": "Human-readable plan name the answer applies to.",
        }
    }
    assert _string("Sorry, I can't answer that.", spec) == ("ok", "Sorry, I can't answer that.")


def test_control_one_quoted_span_still_fills_every_string_slot_313() -> None:
    specs = {
        "plan_name": {"type": "string", "description": "plan"},
        "eligibility_caveat": {"type": "string", "description": "caveat"},
    }
    assert extract_slots('The "Pro" tier.', specs) == {
        "plan_name": "Pro",
        "eligibility_caveat": "Pro",
    }


def test_control_the_first_description_word_found_still_ranks_314() -> None:
    spec = {
        "refund_days": {
            "type": "integer",
            "description": "Number of days from purchase during which a refund can be requested.",
        }
    }
    text = "Quote your order number 4417 and you can get a refund within 14.5 days."
    delta = diff_slots(spec, text)[0]
    assert (delta.status, delta.actual_value) == ("ok", 4417)


# ---- differential: nothing moves without an underscore ----------------------

# The pattern as it was on main 355db4a.
_OLD_SPACED_WORD = f"[^\\W{_UNSPACED}]"
_UNSPACED_CHAR = re.compile(f"[{_UNSPACED}]")


def _old_keyword_pattern(kw: str) -> str:
    head = "" if _UNSPACED_CHAR.match(kw[0]) else f"(?<!{_OLD_SPACED_WORD})"
    if _UNSPACED_CHAR.match(kw[-1]):
        return head + re.escape(kw)
    return head + re.escape(kw) + f"s?(?!{_OLD_SPACED_WORD})"


_TOKENS = ["plan", "plans", "Plan", "days", "name", "プラン", "套餐", "x", "s", "é", "14"]
_TOKENS += [" ", " ", ".", ",", "-", "*", "**", "(", ")", "\n", "'"]
_KEYWORDS = ["plan", "days", "name", "プラン", "套餐", "planプラン", "プランplan"]


def _corpus(seed: int, count: int, extra: list[str]) -> list[str]:
    rng = random.Random(seed)
    tokens = _TOKENS + extra
    return ["".join(rng.choice(tokens) for _ in range(rng.randint(1, 10))) for _ in range(count)]


def test_control_text_without_an_underscore_matches_exactly_as_before() -> None:
    for text in _corpus(343, 20_000, []):
        for kw in _KEYWORDS:
            old = re.search(_old_keyword_pattern(kw), text, re.IGNORECASE)
            assert _find(kw, text) == (old.span() if old else None), (kw, text)


def test_with_underscores_a_match_is_only_ever_gained_and_only_through_emphasis() -> None:
    gained = 0
    for text in _corpus(344, 20_000, ["_", "_", "__", "___", "____"]):
        for kw in _KEYWORDS:
            old = re.search(_old_keyword_pattern(kw), text, re.IGNORECASE)
            new = _find(kw, text)
            if old is not None:
                # The old match is still a match; an earlier one may now exist.
                assert new is not None, (kw, text)
                assert new[0] <= old.start(), (kw, text)
            if new is not None and (old is None or new != old.span()):
                gained += 1
                # A gained match has an underscore on at least one side...
                before, after = text[: new[0]], text[new[1] :]
                assert before.endswith("_") or after.startswith("_"), (kw, text)
                # ...in a run of at most three, with no letter or digit beyond it.
                lead = len(before) - len(before.rstrip("_"))
                trail = len(after) - len(after.lstrip("_"))
                assert lead <= 3, (kw, text)
                assert trail <= 3, (kw, text)
                # `\Z`, not `$`: the text before the match may end in a newline.
                assert not re.search(r"[^\W_]_+\Z", before), (kw, text)
                assert not re.match(r"_+[^\W_]", after), (kw, text)
    assert gained > 100  # the corpus does exercise the new rule


# ---- the pattern stays linear, with no clock --------------------------------


@pytest.mark.parametrize("kw", ["plan", "a+b*", "x{2,}", "(plan)+", "プラン", "planプラン", "_"])
def test_the_pattern_has_no_unbounded_repeat(kw: str) -> None:
    # Every quantifier in the pattern is `s?` or a `{m,n}` with n <= 3, and none
    # is nested, so the work at each start position is bounded by a constant
    # and a search is linear in the text. `re.escape` escapes the keyword's own
    # metacharacters; drop every escaped character before looking.
    bare = re.sub(r"\\.", "", _keyword_pattern(kw), flags=re.DOTALL)
    assert "*" not in bare
    assert "+" not in bare
    for bounds in re.findall(r"\{([^}]*)\}", bare):
        low, _, high = bounds.partition(",")
        assert low.isdigit(), bounds
        assert high.isdigit(), bounds
        assert int(high) <= 3, bounds
    assert not re.search(r"[)\]}?][?{]", bare.replace("(?", "(")), bare


@pytest.mark.parametrize("size", [5_000, 10_000, 20_000])
def test_repeated_near_misses_give_the_same_answer_at_every_size(size: int) -> None:
    # The same verdict at n, 2n and 4n repeats, and the one real keyword after
    # the run is found at the position arithmetic says it is.
    for unit in ("_plan_b ", "plan_", "_plan", "___plan___x", "____plan ", "plan____"):
        run = unit * size
        if unit in ("plan_", "_plan"):
            # The first (or last) copy has a word edge on its open side.
            run = "x" + run + "x"
        assert _find("plan", run) is None, unit
        assert _find("plan", run + " _plan_.") == (len(run) + 2, len(run) + 6), unit
    blank = "_" * size
    assert _find("plan", blank + "plan" + blank) is None
    assert _string("Use " + "my_plan " * size + "here.") == ("missing", None)


# ---- HashEmbedder docstring -------------------------------------------------


def test_the_hash_embedder_docstring_names_the_model_name_it_reports() -> None:
    doc = HashEmbedder.__doc__ or ""
    assert HashEmbedder().model_name == "hash-embedder-128d-ngram2"
    assert f"`{HashEmbedder().model_name}`" in doc
    assert "hash-embedder-128d-v1" not in doc
