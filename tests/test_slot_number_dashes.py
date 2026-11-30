"""Every dash refuses a number start the way `-` does (#321).

`_NUMBER_RE` refuses to start a number straight after `-`, so `14-5 days`
reads 14. Only `-` was in that lookbehind. Measured on `main` 122664a, integer
slot, description "days", for each of the 25 other Pd codepoints `d` of
Unicode 15.0 (all 25 rows were identical):

    '14{d}5 days'            5     (`-`: 14)
    'Allow 14{d}21 days.'    21    (`-`: 14)
    'window{d}14 days'       14    (`-`: missing)
    'days: {d}{d}5'          5     (`-`: missing)
    'It is {d}5 days'        5     (`-`: -5)

So a range read a different end depending on which dash was typed. Every Pd
dash is now refused before a digit. None of them is a sign: `-5` is still -5,
and a number glued to any other dash does not start (`missing`).

What a range should read as (first value, `missing`, nearest the hint) is not
decided here; the tests only pin that every dash agrees with `-`.

Text is built from code points, so no look-alike dash lives in this file.
"""

from __future__ import annotations

import sys
import unicodedata

import pytest

from prompt_regression.diff import diff_slots, extract_slots

# Every Pd codepoint but `-`, as of Unicode 16. Written out here rather than
# imported from diff.py, so a member dropped from the source fails below.
DASH_CODEPOINTS = (
    0x058A, 0x05BE, 0x1400, 0x1806,
    0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015,
    0x2E17, 0x2E1A, 0x2E3A, 0x2E3B, 0x2E40, 0x2E5D,
    0x301C, 0x3030, 0x30A0,
    0xFE31, 0xFE32, 0xFE58, 0xFE63, 0xFF0D,
    0x10D6E, 0x10EAD,
)  # fmt: skip
DASHES = [chr(cp) for cp in DASH_CODEPOINTS]
DASH_IDS = [f"U+{cp:04X}" for cp in DASH_CODEPOINTS]
EN_DASH = chr(0x2013)
EM_DASH = chr(0x2014)
NB_HYPHEN = chr(0x2011)
MINUS_SIGN = chr(0x2212)  # category Sm, not a dash

INT_DAYS = {"d": {"type": "integer", "description": "days"}}
NUM_DAYS = {"d": {"type": "number", "description": "days"}}


def _read(text: str) -> tuple[object, object]:
    """(integer slot value, number slot value); `None` when the slot is missing."""
    return extract_slots(text, INT_DAYS).get("d"), extract_slots(text, NUM_DAYS).get("d")


def test_the_dash_list_covers_every_pd_codepoint_this_interpreter_knows() -> None:
    # Enumerate the category rather than trust the list. The list may hold a
    # codepoint a newer Unicode added (unassigned here, category Cn); it may
    # not miss one this interpreter calls a dash.
    known = {chr(cp) for cp in range(sys.maxunicode + 1) if unicodedata.category(chr(cp)) == "Pd"}
    assert known - {"-"} <= set(DASHES)
    assert {unicodedata.category(d) for d in DASHES} <= {"Pd", "Cn"}
    assert len(set(DASHES)) == len(DASHES) == 26


@pytest.mark.parametrize("dash", DASHES, ids=DASH_IDS)
def test_a_range_reads_its_first_value_with_any_dash(dash: str) -> None:
    assert _read("14-5 days") == (14, 14.0)  # control: what `-` does
    assert _read(f"14{dash}5 days") == (14, 14.0)
    assert _read(f"Allow 14{dash}21 days.") == (14, 14.0)


@pytest.mark.parametrize("dash", DASHES, ids=DASH_IDS)
def test_a_number_glued_to_a_dash_does_not_start(dash: str) -> None:
    # `window-14`, `--5` and `W-2` are missing with `-`; so with any dash.
    for text in (f"window{dash}14 days", f"days: {dash}{dash}5", f"Form W{dash}2 applies."):
        assert _read(text) == (None, None), text
        [delta] = diff_slots(INT_DAYS, text)
        assert delta.status == "missing"
        assert delta.is_failure


@pytest.mark.parametrize("dash", DASHES, ids=DASH_IDS)
def test_a_dash_other_than_ascii_is_not_a_sign(dash: str) -> None:
    # Was 5: the dash was dropped and the sign with it, status `ok`. Reading
    # it as -5 would decide that an en or em dash is a minus sign.
    assert _read(f"It is {dash}5 days") == (None, None)
    assert _read(f"{dash}5 days") == (None, None)


@pytest.mark.parametrize("dash", DASHES, ids=DASH_IDS)
def test_a_dash_not_glued_before_the_digit_changes_nothing(dash: str) -> None:  # control
    assert _read(f"window {dash} 14 days") == (14, 14.0)
    assert _read(f"14{dash}day window") == (14, 14.0)
    assert _read(f"14 days {dash}") == (14, 14.0)
    assert _read(f"Days{dash} 14") == (14, 14.0)


@pytest.mark.parametrize(
    ("text", "as_integer", "as_number"),
    [
        ("It is -5 days", -5, -5.0),
        ("-5 days", -5, -5.0),
        ("It is -2.5 days", -2.5, -2.5),
        ("It is -.5 days", -0.5, -0.5),
        ("(-30) days", -30, -30.0),
        ("14-5 days", 14, 14.0),
        ("A 14-day window.", 14, 14.0),
        ("window-14 days", None, None),
        ("days: --5", None, None),
        ("Form W-2 applies.", None, None),
    ],
)
def test_the_ascii_hyphen_reads_as_before(
    text: str, as_integer: int | float | None, as_number: float | None
) -> None:  # control
    got_int, got_num = _read(text)
    assert (got_int, got_num) == (as_integer, as_number)
    assert type(got_int) is type(as_integer)


def test_a_later_number_is_still_found_after_a_dashed_one() -> None:
    text = f"Form W{NB_HYPHEN}2 applies, with a 30 day window."
    assert extract_slots(text, {"d": {"type": "integer"}}) == {"d": 30}
    text = f"The window{EM_DASH}14 days{EM_DASH}can stretch to 30 days."
    assert extract_slots(text, INT_DAYS) == {"d": 30}


def test_a_negative_range_end_keeps_its_ascii_sign() -> None:
    # `-` straight after a dash is not a sign either, as in `--5`.
    assert _read(f"from 14{EN_DASH}-5 days") == (14, 14.0)
    assert _read(f"from -14{EN_DASH}5 days") == (-14, -14.0)


def test_the_minus_sign_is_not_a_dash_and_is_left_alone() -> None:  # control
    # U+2212 is category Sm. Out of scope for #321 and pinned as measured, so
    # a change to it is a deliberate one.
    assert unicodedata.category(MINUS_SIGN) == "Sm"
    assert _read(f"14{MINUS_SIGN}5 days") == (5, 5.0)
    assert _read(f"It is {MINUS_SIGN}5 days") == (5, 5.0)
