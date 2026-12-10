"""The exponent-sign, percent and multiplication-mark lists cover their class (#335).

Three hand-written lists in `_NUMBER_RE` missed members of their own class, so
one number read differently by spelling. Measured on `main` 40d5e78, number
slot, description "Number of days":

    '6.02 <U+00B7> 10^23 days'    6.02   (glued, or with U+22C5: missing)
    '6.02 <U+2022> 10^23 days'    6.02
    '6.02 <U+2715> 10^23 days'    6.02
    '5<U+066A>-10<U+066A> days'   -10    ('5%-10% days': 5)
    '1e<U+FE62>16 days'           16     ('1e<U+FF0B>16 days': missing)

Each list is now a population read from the Unicode database, and the scans
below derive it again from `unicodedata` on the running interpreter:

  - exponent sign: every character whose NFKC form is `+` (and U+2212, as before);
  - percent: every `Po` character whose name ends in `PERCENT SIGN` (NFKC does
    not reach U+066A, which has no decomposition);
  - multiplication mark before `10^`: the four marks the guard had, the three
    the issue names (U+00B7, U+2022, U+2715), and every character whose NFKC
    form is one of those seven.

Not decided here and pinned as they read today: closing quotation marks, the
Arabic-Indic per mille and per ten thousand signs, superscript and subscript
minus, and the multiplication operators outside those seven.

Text is built from code points, so no look-alike mark lives in this file.
"""

from __future__ import annotations

import sys
import unicodedata

import pytest

from prompt_regression.diff import diff_slots, extract_slots

# Written out here rather than imported from diff.py, so a member dropped from
# the source fails below.
PLUS_CODEPOINTS = (0x002B, 0xFF0B, 0xFE62, 0x207A, 0x208A, 0xFB29)
NEW_PLUS_CODEPOINTS = (0xFE62, 0x207A, 0x208A, 0xFB29)
PERCENT_CODEPOINTS = (0x0025, 0xFF05, 0xFE6A, 0x066A)
NEW_PERCENT_CODEPOINTS = (0x066A,)
TIMES_BASE_CODEPOINTS = (0x00D7, 0x002A, 0x22C5, 0x2219, 0x00B7, 0x2022, 0x2715)
TIMES_CODEPOINTS = (*TIMES_BASE_CODEPOINTS, 0xFF0A, 0xFE61, 0x0387)
NEW_TIMES_CODEPOINTS = (0x00B7, 0x2022, 0x2715, 0xFF0A, 0xFE61, 0x0387)
OLD_TIMES_CODEPOINTS = (0x00D7, 0x002A, 0x22C5, 0x2219)

MINUS_SIGN = chr(0x2212)
FULLWIDTH_PLUS = chr(0xFF0B)
MIDDLE_DOT = chr(0x00B7)
EN_DASH = chr(0x2013)

INT_DAYS = {"d": {"type": "integer", "description": "Number of days"}}
NUM_DAYS = {"d": {"type": "number", "description": "Number of days"}}


def _ids(codepoints: tuple[int, ...]) -> list[str]:
    return [f"U+{cp:04X}" for cp in codepoints]


def _chars(codepoints: tuple[int, ...]) -> list[str]:
    return [chr(cp) for cp in codepoints]


def _read(text: str) -> tuple[object, object]:
    """(integer slot value, number slot value); `None` when the slot is missing."""
    return extract_slots(text, INT_DAYS).get("d"), extract_slots(text, NUM_DAYS).get("d")


def _assert_missing(text: str) -> None:
    assert _read(text) == (None, None), ascii(text)
    for spec in (INT_DAYS, NUM_DAYS):
        (delta,) = diff_slots(spec, text)
        assert (delta.actual_value, delta.status) == (None, "missing"), ascii(text)


def _assert_reads(text: str, expected: int | float) -> None:
    as_int, as_number = _read(text)
    assert (as_int, type(as_int)) == (expected, type(expected)), ascii(text)
    assert (as_number, type(as_number)) == (float(expected), float), ascii(text)


def _every_codepoint() -> list[str]:
    return [chr(cp) for cp in range(sys.maxunicode + 1)]


def _symbols_and_punctuation() -> list[str]:
    """Every assigned S* and P* codepoint this interpreter knows."""
    return [c for c in _every_codepoint() if unicodedata.category(c)[0] in "SP"]


# --- the populations, derived again from the Unicode database ---------------


def test_the_plus_list_is_every_character_whose_nfkc_form_is_plus() -> None:
    derived = {c for c in _every_codepoint() if unicodedata.normalize("NFKC", c) == "+"}
    assert derived == set(_chars(PLUS_CODEPOINTS))
    for plus in sorted(derived):
        _assert_missing(f"1e{plus}16 days")


def test_the_percent_list_is_every_punctuation_mark_named_percent_sign() -> None:
    derived = {
        c
        for c in _every_codepoint()
        if unicodedata.name(c, "").endswith("PERCENT SIGN") and unicodedata.category(c) == "Po"
    }
    assert derived == set(_chars(PERCENT_CODEPOINTS))
    # NFKC alone finds three of the four: the Arabic sign has no decomposition.
    by_nfkc = {c for c in _every_codepoint() if unicodedata.normalize("NFKC", c) == "%"}
    assert derived - by_nfkc == {chr(0x066A)}
    for percent in sorted(derived):
        _assert_reads(f"5{percent}-10{percent} days", 5)


def test_the_times_list_is_every_character_whose_nfkc_form_is_one_of_the_seven_marks() -> None:
    base = set(_chars(TIMES_BASE_CODEPOINTS))
    derived = {c for c in _every_codepoint() if unicodedata.normalize("NFKC", c) in base}
    assert derived == set(_chars(TIMES_CODEPOINTS))
    for mark in sorted(derived):
        _assert_missing(f"6.02 {mark} 10^23 days")


def test_no_other_symbol_or_punctuation_mark_is_a_multiplication_mark() -> None:
    # Brute force of every S* and P* codepoint between a mantissa and `10^`.
    refused = {c for c in _symbols_and_punctuation() if _read(f"6.02 {c} 10^23 days")[1] is None}
    assert refused == set(_chars(TIMES_CODEPOINTS))


def test_no_other_symbol_or_punctuation_mark_is_an_exponent_sign() -> None:
    # A `.`, a `_` and every dash also stop the exponent from starting, under
    # the start guard that #321 and #333 describe; what is left is the sign list.
    population = _symbols_and_punctuation()
    refused = {c for c in population if _read(f"1e{c}16 days")[1] is None}
    dashes = {c for c in population if unicodedata.category(c) == "Pd"}
    assert refused - dashes - {".", "_"} == {*_chars(PLUS_CODEPOINTS), MINUS_SIGN}
    assert dashes <= refused


# --- exponent sign ----------------------------------------------------------


@pytest.mark.parametrize("plus", _chars(NEW_PLUS_CODEPOINTS), ids=_ids(NEW_PLUS_CODEPOINTS))
def test_an_exponent_signed_with_any_plus_is_missing(plus: str) -> None:
    assert _read("1e+16 days") == (None, None)  # control: what `+` does
    assert _read(f"1e{FULLWIDTH_PLUS}16 days") == (None, None)  # control: the fullwidth form
    for text in (
        f"1e{plus}16 days",  # read 16
        f"2.50E{plus}06 days",  # read 6
        f"1.e{plus}16 days",  # read 16
        f"10^{plus}3 days",  # read 3
        f"6.02 x 10^{plus}23 days",  # read 6.02
    ):
        _assert_missing(text)


@pytest.mark.parametrize("plus", _chars(PLUS_CODEPOINTS), ids=_ids(PLUS_CODEPOINTS))
def test_a_plus_that_does_not_follow_a_digit_and_e_reads_as_before(plus: str) -> None:  # control
    _assert_reads(f"{plus}14 days", 14)
    _assert_reads(f"e{plus}3 days", 3)
    _assert_reads(f"1e {plus}3 days", 3)
    _assert_reads(f"x^{plus}2 days", 2)
    _assert_reads(f"5 {plus} 14 days", 14)


# --- percent ----------------------------------------------------------------


@pytest.mark.parametrize(
    "percent", _chars(NEW_PERCENT_CODEPOINTS), ids=_ids(NEW_PERCENT_CODEPOINTS)
)
def test_a_range_closed_by_any_percent_sign_reads_its_first_end(percent: str) -> None:
    _assert_reads("5%-10% days", 5)  # control: what `%` does
    _assert_reads(f"5{percent}-10{percent} days", 5)  # read -10
    _assert_reads(f"5{percent}-.5 days", 5)  # read -0.5
    _assert_missing(f"{percent}-10 days")  # read -10; no first end, like `%-10 days`
    for spec in (INT_DAYS, NUM_DAYS):
        (delta,) = diff_slots(spec, f"5{percent}-10{percent} days")
        assert delta.status == "ok"


@pytest.mark.parametrize("percent", _chars(PERCENT_CODEPOINTS), ids=_ids(PERCENT_CODEPOINTS))
def test_a_percent_sign_not_glued_before_a_hyphen_reads_as_before(percent: str) -> None:  # control
    _assert_reads(f"5{percent} -10{percent} days", -10)
    _assert_reads(f"5{percent} - 10{percent} days", 10)
    _assert_reads(f"50{percent} days", 50)
    _assert_reads(f"5{percent}{EN_DASH}10{percent} days", 5)
    _assert_reads(f"14.5{percent} days", 14.5)


# --- multiplication mark ----------------------------------------------------


@pytest.mark.parametrize("mark", _chars(NEW_TIMES_CODEPOINTS), ids=_ids(NEW_TIMES_CODEPOINTS))
def test_a_mantissa_before_any_multiplication_mark_and_a_power_of_ten_is_missing(mark: str) -> None:
    times = chr(0x00D7)
    assert _read(f"6.02 {times} 10^23 days") == (None, None)  # control: the multiplication sign
    for text in (
        f"6.02 {mark} 10^23 days",  # read 6.02
        f"6.02  {mark}  10^23 days",
        f"6.02 {mark}10^23 days",
        f"6.02\t{mark}\t10^-23 days",
        f"1,000 {mark} 10^3 days",
        f"5 {mark} 10^3 days",
    ):
        _assert_missing(text)


@pytest.mark.parametrize("mark", _chars(OLD_TIMES_CODEPOINTS), ids=_ids(OLD_TIMES_CODEPOINTS))
def test_the_four_marks_the_guard_already_had_are_still_refused(mark: str) -> None:  # control
    for text in (f"6.02 {mark} 10^23 days", f"6.02{mark}10^23 days", f"6.02  {mark}  10^23 days"):
        _assert_missing(text)


def test_a_middle_dot_glued_between_digits_was_already_missing() -> None:  # control
    # U+00B7 is a `_NUM_SEP` mark (#319), so only its spaced form read 6.02.
    _assert_missing(f"6.02{MIDDLE_DOT}10^23 days")
    _assert_missing(f"14{MIDDLE_DOT}5 days")


@pytest.mark.parametrize("mark", _chars(TIMES_CODEPOINTS), ids=_ids(TIMES_CODEPOINTS))
def test_a_mark_that_is_not_before_ten_to_a_power_reads_as_before(mark: str) -> None:  # control
    _assert_reads(f"14 {mark} 5 days", 5)
    _assert_reads(f"14 {mark} 10 days", 10)
    _assert_reads(f"6.02 {mark} 100^2 days", 6.02)
    _assert_reads(f"1 {mark} 10^3 or 14 days", 14)
    _assert_reads(f"{mark} 14 days", 14)
    _assert_reads(f"14 days {mark} 10^3", 14)


# --- what this change does not decide, pinned as it reads today -------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # closing quotation marks: the issue names them as a judgement call
        (f"5{chr(0x00BB)}-10 days", -10),
        (f"5{chr(0x201D)}-10 days", -10),
        # the Arabic-Indic per mille and per ten thousand signs
        (f"5{chr(0x0609)}-10{chr(0x0609)} days", -10),
        (f"5{chr(0x060A)}-10{chr(0x060A)} days", -10),
        # superscript and subscript minus: NFKC gives U+2212, not `+`
        (f"1e{chr(0x207B)}16 days", 16),
        (f"1e{chr(0x208B)}16 days", 16),
        # marks that are not signs at all
        (f"1e{chr(0x00B1)}16 days", 16),  # plus-minus
        (f"1e{chr(0x2795)}16 days", 16),  # heavy plus sign
        # multiplication operators outside the seven marks
        (f"6.02 {chr(0x2716)} 10^23 days", 6.02),  # heavy multiplication X
        (f"6.02 {chr(0x2217)} 10^23 days", 6.02),  # asterisk operator
        (f"6.02 {chr(0x22C6)} 10^23 days", 6.02),  # star operator
        (f"6.02 {chr(0x2A2F)} 10^23 days", 6.02),  # vector or cross product
        (f"6.02 {chr(0x30FB)} 10^23 days", 6.02),  # katakana middle dot
        # the spellings #329 recorded as untouched
        ("2**10 days", 10),
        ("10^{23} days", 23),
        ("1/2 days", 2),
    ],
)
def test_spellings_left_undecided_read_what_they_read_before(
    text: str, expected: int | float
) -> None:  # control
    _assert_reads(text, expected)
