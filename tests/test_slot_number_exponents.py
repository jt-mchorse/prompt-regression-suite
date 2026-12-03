"""An exponent is not the slot's value (#324).

`_NUMBER_RE` refused the mantissa of `1e+16` (it is glued to `e`) but not the
digits after `e+`, and it refused nothing around `^`. Measured on `main`
6c46ab5, description "days", identical for integer and number slots:

    '1e+3 days'          3     ok
    '2.50e+06 days'      6     ok
    '1e+16 days'         16    ok
    '6.02x10^23 days'    23    ok   (with a multiplication sign)
    '2^10 days'          10    ok
    '10^-3 days'         -3    ok
    '1e-05 days'         missing
    '1e3 days'           missing

`1e+16` and `2.5e+06` are what Python's `repr` and `%e` print. Every one of
these is now `missing`, like `1e-05`. The base and the mantissa are refused
too, so the slot does not move from the exponent to another fragment
(`2^10 days` -> 2, `6.02x10^23 days` -> 6.02).

Whether `1e+3` should read as 1000 is not decided here. `2**10`, `10^{23}` and
superscript exponents are pinned as they read today, not changed.

Text is built from code points where it is not ASCII.
"""

from __future__ import annotations

import pytest

from prompt_regression.diff import diff_response, diff_slots, extract_slots
from prompt_regression.schema import CanonicalResponse, Prompt, ResponseShape, Snapshot

TIMES = chr(0x00D7)  # multiplication sign
DOT_OPERATOR = chr(0x22C5)
FULLWIDTH_PLUS = chr(0xFF0B)
MINUS_SIGN = chr(0x2212)
SUPERSCRIPT_PLUS = chr(0x207A)
SUPERSCRIPT_THREE = chr(0x00B3)

INT_DAYS = {"d": {"type": "integer", "description": "days"}}
NUM_DAYS = {"d": {"type": "number", "description": "days"}}


def _read(text: str) -> tuple[object, object]:
    """(integer slot value, number slot value); `None` when the slot is missing."""
    return extract_slots(text, INT_DAYS).get("d"), extract_slots(text, NUM_DAYS).get("d")


# Each of these read its exponent (or, for the last group, would read its base
# or mantissa once the exponent is refused) with status `ok` before #324.
EXPONENT_ROWS = [
    # the issue's rows
    "1e+3 days",
    "2.50e+06 days",
    "1e+16 days",
    f"6.02{TIMES}10^23 days",
    "2^10 days",
    # uppercase E, a decimal mantissa, the other signs
    "1E+3 days",
    "1.5E+16 days",
    "1.5e+3 days",
    f"1e{FULLWIDTH_PLUS}3 days",
    f"1e{MINUS_SIGN}05 days",
    # an exponent that is itself a decimal, a group, or signed twice
    "1.5e+3.5 days",
    "1e+1,000 days",
    "1e+-3 days",
    # caret powers, signed and fractional
    "10^3 days",
    "10^-3 days",
    "10^+3 days",
    f"10^{FULLWIDTH_PLUS}3 days",
    f"10^{MINUS_SIGN}3 days",
    "10^3.5 days",
    "10^.5 days",
    "2^-10 days",
    "-2^10 days",
    "1,000^2 days",
    # a mantissa times a power of ten
    f"6.02 {TIMES} 10^23 days",
    "6.02*10^23 days",
    "6.02x10^23 days",
    f"6.02{DOT_OPERATOR}10^23 days",
    f"1.5{TIMES}10^3 days",
]


@pytest.mark.parametrize("text", EXPONENT_ROWS)
def test_an_exponent_form_is_missing_in_both_slot_types(text: str) -> None:
    assert _read(text) == (None, None)
    for spec in (INT_DAYS, NUM_DAYS):
        (delta,) = diff_slots(spec, text)
        assert (delta.actual_value, delta.status) == (None, "missing")


# Already `missing` before #324; they must stay that way.
@pytest.mark.parametrize("text", ["1e-05 days", "1e3 days", "1.5e3 days", "1e-3 days", "1e+ days"])
def test_forms_that_were_already_missing_still_are(text: str) -> None:
    assert _read(text) == (None, None)


# Only a digit before the `e` or the `^` makes an exponent. Everything here
# read the same value before the change.
UNCHANGED_ROWS = [
    ("+14 days", 14),
    (f"{FULLWIDTH_PLUS}14 days", 14),
    ("14+5 days", 5),
    ("14 + 5 days", 5),
    ("14 +5 days", 5),
    # no mantissa, or a space between the `e` and the sign
    ("e+3 days", 3),
    ("1e +3 days", 3),
    ("1e+ 3 days", 3),
    ("Type 2e + 14 days", 14),
    # a caret after a letter or a space
    ("x^2 days", 2),
    ("x^2 + 3 days", 3),
    ("e^2 days", 2),
    ("^10 days", 10),
    ("see ^10 days", 10),
    # a spaced caret
    ("10 ^ 3 days", 3),
    ("10^ 3 days", 3),
    ("10 ^3 days", 3),
    # a caret with no exponent after it
    ("14^ days", 14),
    # power spellings this change does not touch
    ("2**10 days", 10),
    ("10^{23} days", 23),
    ("10^(23) days", 23),
    (f"10{SUPERSCRIPT_PLUS}{SUPERSCRIPT_THREE} days", 10),
    # multiplication that is not a power of ten
    (f"14{TIMES}5 days", 5),
    ("14*5 days", 5),
]


@pytest.mark.parametrize(("text", "expected"), UNCHANGED_ROWS)
def test_rows_that_are_not_an_exponent_read_what_they_read_before(text: str, expected: int) -> None:
    as_int, as_number = _read(text)
    assert (as_int, type(as_int)) == (expected, int)
    assert (as_number, type(as_number)) == (float(expected), float)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2e+3 or 14 days", 14),
        ("2^10 or 14 days", 14),
        ("14 days or 2^10", 14),
        ("14 days (1.4e+1)", 14),
        (f"14 days, about 1.2{TIMES}10^6 seconds", 14),
    ],
)
def test_a_plain_number_beside_an_exponent_form_is_still_found(text: str, expected: int) -> None:
    assert _read(text) == (expected, float(expected))


class _Same:
    """Every text embeds to one vector, so only the slots decide the verdict."""

    model_name = "same-vector"

    def embed(self, text: str) -> list[float]:
        return [1.0, 0.0]


@pytest.mark.parametrize(
    ("number", "verdict"),
    [
        ("1.4e+01", "fail"),
        ("2^10", "fail"),
        ("10^-3", "fail"),
        ("14", "pass"),  # control
    ],
)
def test_an_exponent_form_fails_the_diff(number: str, verdict: str) -> None:
    slots = {"refund_days": {"type": "integer", "description": "days in the refund window"}}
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
