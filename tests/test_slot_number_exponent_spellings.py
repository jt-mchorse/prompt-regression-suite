"""Three spellings that still read an exponent, a base or a negated range end (#329).

Measured on `main` 8572039, description "Number of days", identical for
integer and number slots unless shown:

    A. a mantissa with a bare trailing point (numpy's float repr)
       '1.e+16 days'              16    ok
       '1.e-05 days'              1     ok
       'Mean wait: 3.e+01 days'   1     ok
    B. a dash as the exponent sign, a wider gap, the letter x
       '10^{en dash}3 days'       10    ok
       '2^{en dash}10 days'       2     ok
       '6.02 {times}  10^23 days' 6.02  ok   (two spaces)
       '6.02 x 10^23 days'        6.02  ok
    C. an ASCII-hyphen range whose first end closes with a mark
       '5%-10% days'              -10   ok
       '5{degree}-10{degree} days' -10  ok
       '(5)-10 days'              -10   ok

A and B are now `missing`, like `1e+16 days` and `10^-3 days` (#324). C reads
5, like `14-5 days` and the en-dash form `5%{en dash}10% days` (#321).

What a range or `1.e+3` SHOULD read as is not decided here. Currency marks
(`5$-10$`), the ASCII `"` inch mark, `2**10`, `10^{23}`, superscripts, `1 000`
and `1/2` are pinned as they read today, not changed.

Text is built from code points where it is not ASCII.
"""

from __future__ import annotations

import pytest

from prompt_regression.diff import diff_response, diff_slots, extract_slots
from prompt_regression.schema import CanonicalResponse, Prompt, ResponseShape, Snapshot

TIMES = chr(0x00D7)  # multiplication sign
DOT_OPERATOR = chr(0x22C5)
BULLET_OPERATOR = chr(0x2219)
MINUS_SIGN = chr(0x2212)
HYPHEN = chr(0x2010)
EN_DASH = chr(0x2013)
EM_DASH = chr(0x2014)
FULLWIDTH_HYPHEN = chr(0xFF0D)
DEGREE = chr(0x00B0)
PRIME = chr(0x2032)
DOUBLE_PRIME = chr(0x2033)
PER_MILLE = chr(0x2030)
FULLWIDTH_PERCENT = chr(0xFF05)
FULLWIDTH_OPEN = chr(0xFF08)
FULLWIDTH_CLOSE = chr(0xFF09)
EURO = chr(0x20AC)
SUPERSCRIPT_THREE = chr(0x00B3)
NARROW_NBSP = chr(0x202F)

INT_DAYS = {"d": {"type": "integer", "description": "Number of days"}}
NUM_DAYS = {"d": {"type": "number", "description": "Number of days"}}


def _read(text: str) -> tuple[object, object]:
    """(integer slot value, number slot value); `None` when the slot is missing."""
    return extract_slots(text, INT_DAYS).get("d"), extract_slots(text, NUM_DAYS).get("d")


def _assert_missing(text: str) -> None:
    assert _read(text) == (None, None)
    for spec in (INT_DAYS, NUM_DAYS):
        (delta,) = diff_slots(spec, text)
        assert (delta.actual_value, delta.status) == (None, "missing")


def _assert_reads(text: str, expected: int | float) -> None:
    as_int, as_number = _read(text)
    assert (as_int, type(as_int)) == (expected, type(expected))
    assert (as_number, type(as_number)) == (float(expected), float)


# --- A: a mantissa with a bare trailing point -------------------------------

TRAILING_POINT_ROWS = [
    # the issue's rows
    "1.e+16 days",
    "1.e-05 days",
    "Mean wait: 3.e+01 days",
    # uppercase, unsigned, the other signs, a longer or grouped or negative mantissa
    "1.E+16 days",
    "1.e16 days",
    "1.E5 days",
    f"1.e{MINUS_SIGN}05 days",
    f"1.e{EN_DASH}05 days",
    "12.e+3 days",
    "-1.e+16 days",
    "1,000.e+3 days",
]


@pytest.mark.parametrize("text", TRAILING_POINT_ROWS)
def test_a_mantissa_with_a_bare_trailing_point_is_missing(text: str) -> None:
    _assert_missing(text)


@pytest.mark.parametrize(
    "text", ["1e+16 days", "1.0e+16 days", "1E+16 days", "1e16 days", "1e-5 days", "1.5e3 days"]
)
def test_the_exponent_forms_that_were_already_missing_still_are(text: str) -> None:  # control
    _assert_missing(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # a point that ends a sentence, with no digit after the `e`
        ("It took 14. e-mail us", 14),
        ("wait 14. Easy", 14),
        ("wait 14.e days", 14),
        ("section 1.E days", 1),
        ("Day 5. Days: 14", 5),
        ("14.5 days", 14.5),
        # a space inside the token: not an exponent form, read as before
        ("1. e+16 days", 16),
        ("1.e +16 days", 16),
        # a plain number beside the form is still found
        ("1.e+16 or 14 days", 14),
        ("14 days (1.e+1)", 14),
    ],
)
def test_a_point_that_is_not_before_an_exponent_reads_as_before(
    text: str, expected: int | float
) -> None:  # control
    _assert_reads(text, expected)


# --- B: the sign after `^`, the gap around the mark, the letter x -----------

POWER_ROWS = [
    # the issue's rows
    f"10^{EN_DASH}3 days",
    f"2^{EN_DASH}10 days",
    f"6.02 {TIMES}  10^23 days",
    "6.02 x 10^23 days",
    # other dashes as the sign
    f"10^{EM_DASH}3 days",
    f"10^{HYPHEN}3 days",
    f"10^{FULLWIDTH_HYPHEN}3 days",
    # other gaps and other marks
    f"6.02  {TIMES} 10^23 days",
    "6.02  *  10^23 days",
    f"6.02 {DOT_OPERATOR}  10^23 days",
    f"6.02  {BULLET_OPERATOR} 10^23 days",
    f"6.02   {TIMES}   10^23 days",
    # the letter, either case, any gap, any exponent sign
    "6.02 X 10^23 days",
    "6.02  x  10^23 days",
    "6.02 x10^23 days",
    "6.02 x 10^-23 days",
    "6.02 x 10^+23 days",
    f"6.02 x 10^{EN_DASH}23 days",
    f"6.02 x 10^{MINUS_SIGN}23 days",
    "1,000 x 10^3 days",
]


@pytest.mark.parametrize("text", POWER_ROWS)
def test_a_power_with_a_dash_sign_a_wide_gap_or_the_letter_x_is_missing(text: str) -> None:
    _assert_missing(text)


@pytest.mark.parametrize(
    "text",
    [
        f"10^{MINUS_SIGN}3 days",
        "10^-3 days",
        "10^+3 days",
        "2^10 days",
        "2^10^2 days",
        f"6.02 {TIMES} 10^23 days",
        f"6.02{TIMES}10^23 days",
        f"6.02\t{TIMES}\t10^23 days",
        f"5{DOT_OPERATOR}10^3 days",
        "6.02x10^23 days",
        "6.02x 10^23 days",
    ],
)
def test_the_power_forms_that_were_already_missing_still_are(text: str) -> None:  # control
    _assert_missing(text)


# The letter is a multiplication mark only between a number and `10^<digit>`.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 x 4 days", 4),
        ("2 X 4 days", 4),
        ("2 x 4", 2),
        ("14 x 10 days", 10),
        ("3x faster in 14 days", 14),
        ("6.02 x 100^2 days", 6.02),
        ("6.02 x 5^2 days", 6.02),
        # `10^` with no digit after it: the spellings #324 left alone
        ("6.02 x 10^{23} days", 23),
        ("6.02 x 10^ days", 10),
        ("4 x 10^x days", 10),
        # a plain number beside the form is still found
        ("1 x 10^3 or 14 days", 14),
        ("14 days x 10^3", 14),
        # multiplication that is not a power of ten
        (f"14 {TIMES} 5 days", 5),
        ("14 * 5 days", 5),
        (f"14  {TIMES}  5 days", 5),
    ],
)
def test_an_x_that_is_not_times_ten_to_a_power_reads_as_before(
    text: str, expected: int | float
) -> None:  # control
    _assert_reads(text, expected)


def test_an_x_glued_to_its_number_is_still_a_word() -> None:  # control
    assert _read("3x faster") == (None, None)


# --- C: `-` after a mark that closes the first end of a range ---------------

RANGE_ROWS = [
    # the issue's rows
    "5%-10% days",
    f"5{DEGREE}-10{DEGREE} days",
    "(5)-10 days",
    # the rest of the set
    f"5{PRIME}-10{DOUBLE_PRIME} days",
    f"5{DOUBLE_PRIME}-10{DOUBLE_PRIME} days",
    "[5]-10 days",
    "{5}-10 days",
    f"5{PER_MILLE}-10{PER_MILLE} days",
    f"5{FULLWIDTH_PERCENT}-10{FULLWIDTH_PERCENT} days",
    f"{FULLWIDTH_OPEN}5{FULLWIDTH_CLOSE}-10 days",
    "5%-.5 days",
]


@pytest.mark.parametrize("text", RANGE_ROWS)
def test_a_range_whose_first_end_closes_with_a_mark_reads_that_end(text: str) -> None:
    assert _read("14-5 days") == (14, 14.0)  # control: a range of bare numbers
    assert _read(f"5%{EN_DASH}10% days") == (5, 5.0)  # control: the en-dash form
    _assert_reads(text, 5)
    for spec in (INT_DAYS, NUM_DAYS):
        (delta,) = diff_slots(spec, text)
        assert delta.status == "ok"


@pytest.mark.parametrize("text", ["%-10 days", ")-10 days", "f(x)-5 days"])
def test_a_number_glued_to_a_hyphen_after_a_mark_does_not_start(text: str) -> None:
    # Was -10 / -5. With no first end to read these are `missing`, like `window-14`.
    _assert_missing(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # `-` is still a sign after a space, an opening bracket or an operator
        ("It is -5 days", -5),
        ("-5 days", -5),
        ("(-10) days", -10),
        ("(a) -5 days", -5),
        ("5% -10% days", -10),
        ("x=-5 days", -5),
        ("$-5 days", -5),
        ('"-5" days', -5),
        ("5*-10 days", -10),
        ("5/-10 days", -10),
        # marks outside the set, pinned as measured
        (f"5{EURO}-10{EURO} days", -10),
        ("5$-10$ days", -10),
        ('5"-10" days', -10),
        # nothing glued after the hyphen
        ("5% - 10% days", 10),
        ("50%-off for 14 days", 14),
        ("5%--10% days", 5),
        ("5'-10\" days", 5),
        # percent and dash rows that read the same before
        ("50% days", 50),
        ("14.5% days", 14.5),
        (f"14{EN_DASH}21 days", 14),
        (f"14{EM_DASH}21 days", 14),
        (f"-5{EN_DASH}-3 days", -5),
        ("1,000 days", 1000),
        ("1,000,000 days", 1000000),
        ("1,234,567.89 days", 1234567.89),
    ],
)
def test_a_hyphen_that_is_a_sign_or_not_glued_reads_as_before(
    text: str, expected: int | float
) -> None:  # control
    _assert_reads(text, expected)


# --- spellings this change does not touch, pinned as they read today --------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2**10 days", 10),
        ("10^{23} days", 23),
        ("1 000 days", 0),
        ("1/2 days", 2),
        ("x^2 days", 2),
    ],
)
def test_spellings_recorded_as_untouched_read_what_they_read_before(
    text: str, expected: int
) -> None:  # control
    _assert_reads(text, expected)


@pytest.mark.parametrize("text", [f"10{SUPERSCRIPT_THREE} days", f"1{NARROW_NBSP}000 days"])
def test_spellings_recorded_as_untouched_that_were_missing_still_are(text: str) -> None:  # control
    _assert_missing(text)


# --- end to end --------------------------------------------------------------


class _Same:
    """Every text embeds to one vector, so only the slots decide the verdict."""

    model_name = "same-vector"

    def embed(self, text: str) -> list[float]:
        return [1.0, 0.0]


@pytest.mark.parametrize(
    ("number", "verdict"),
    [
        ("1.e+01", "fail"),  # read 1
        (f"10^{EN_DASH}3", "fail"),  # read 10
        ("1.4 x 10^1", "fail"),  # read 1.4
        ("14", "pass"),  # control
        # A slot fails the diff when it is missing, not when its value moved,
        # so part C (a wrong value, still present) cannot change a verdict.
        ("14%-30%", "pass"),  # control
    ],
)
def test_the_diff_verdict_follows_the_slot(number: str, verdict: str) -> None:
    slots = {"refund_days": {"type": "number", "description": "days in the refund window"}}
    snapshot = Snapshot(
        id="refund",
        prompt=Prompt(model="claude-haiku-4-5", user="What's the refund window?"),
        response_shape=ResponseShape(semantic_categories=[], structured_slots=slots),
        canonical=CanonicalResponse(
            text="The Pro plan has a 14 day refund window.",
            embedding=[1.0, 0.0],
            embedding_model="same-vector",
        ),
        created_at="2026-01-01T00:00:00Z",
    )
    result = diff_response(
        snapshot, f"The Pro plan has a {number} day refund window.", embedder=_Same()
    )
    assert result.verdict == verdict
