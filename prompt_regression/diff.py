"""Snapshot diff layer.

`diff_response(snapshot, candidate, *, embedder, threshold)` compares a new
response against a stored snapshot along two channels:

- **Cosine similarity** between the candidate's embedding and the snapshot's
  stored canonical embedding.
- **Structured-slot extraction**: every slot the snapshot's
  `response_shape.structured_slots` declares must be present and type-correct
  in the candidate.

The verdict is the AND of both channels. Cosine alone (which "passed" but the
slot extraction failed) is not enough; the snapshot's structural assertions
are hard requirements.

The embedder is a pluggable Protocol with the same single-method shape used
across the portfolio (rag-production-kit, llm-eval-harness, llm-cost-optimizer).
"""

from __future__ import annotations

import hashlib
import math
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Protocol

from prompt_regression.schema import Snapshot

DEFAULT_THRESHOLD = 0.85
DEFAULT_WARN_BAND = 0.05  # warn if cosine in [threshold - warn_band, threshold)

#: Decimal places the comparison surfaces have always used, and still use
#: whenever three is enough to tell the two numbers apart.
COMPARISON_PLACES = 3
#: Ceiling on widening. A double needs at most 17 significant digits to
#: round-trip, so 17 decimal places separates any two distinct doubles whose
#: magnitudes are near 1 -- which `threshold`'s ``(0, 1]`` contract and
#: `cosine`'s ``[-1, 1]`` range make the operating region. It is a ceiling and
#: not a guarantee: two subnormal-scale values (``1e-300`` vs ``2e-300``) render
#: identically at *any* fixed number of places, which is what the `repr`
#: fallback below is for.
COMPARISON_MAX_PLACES = 17


def render_comparison(
    value: float,
    other: float,
    *,
    places: int,
    exact_value: bool = False,
    exact_other: bool = False,
) -> tuple[str, str]:
    """Render two numbers so an ordering stated between them stays visible.

    `diff_response` decides pass/fail at full float precision and then explains
    the decision in prose. Rendering both sides of that explanation at a fixed
    three places made the explanation contradict itself at a near miss (#175)::

        cosine=0.8499996  threshold=0.85  verdict=fail
        -> "cosine 0.850 below threshold 0.850"

    A *near-threshold* failure is the ordinary shape of a marginal regression,
    and it is exactly when an operator reads the note most carefully. So the
    width is chosen by asking whether the two values actually render
    differently, and widening while they do not.

    **A wider fixed width is not the same fix.** Moving to ``.6f`` makes the
    collision need a tighter margin (``0.8499999995``) without removing it, and
    a rule expressed as a hand-picked width has no way to say what it is for.
    Deciding on the rendered strings cannot drift from what the reader sees,
    because it *is* what the reader sees. Same shape as the wall-clock cell in
    `chunking-strategies-lab` D-016, where a magnitude threshold missed the one
    value half-to-even rounding sends the other way.

    Equal inputs return the narrow rendering unwidened: there is nothing to
    distinguish, and widening would imply a difference that is not there. The
    callers never rely on that -- the fail and warn notes are reached only when
    ``cosine_score < effective_threshold`` strictly, and the tolerance note is
    guarded by ``!=`` -- but the function is total, so it says what it does.

    Returns both renderings rather than one, because a caller that widened only
    its own side would print two numbers at different precisions and invite the
    reader to compare them as written.

    **`places` is required, and #177 is the evidence for it.** It was a
    hardcoded `COMPARISON_PLACES` until the first caller with a different width
    arrived: `cli.py`'s `cosine:` line publishes four places, and routing it
    through a three-place helper silently republished the README CLI tour's
    pinned `cosine:  0.8058 (threshold 0.75)` as `0.806 (threshold 0.750)` —
    narrowing a documented number to fix an unrelated defect. That is the
    regression `llm-eval-harness#252` shipped, caught here only because
    `test_readme_cli_tour_examples` pins the line byte-for-byte. The four
    original callers pass `COMPARISON_PLACES` explicitly; nothing about this
    helper should have an opinion on which width a surface publishes.

    **`exact_value` / `exact_other` mark an operand as a *configured parameter*
    (#181, D-015).** The loop above stops the instant the two strings differ,
    which makes the ordering readable and says nothing about whether either
    number survives the trip. Every threshold this package compares against is
    something an operator typed -- ``--threshold`` and ``--warn-band`` are
    ``type=float`` with no width constraint, and a per-snapshot ``tolerance``
    comes from YAML -- so at four places a run gated at ``0.85004`` published
    ``threshold 0.8500`` on every surface. A reader who copies that number back
    into ``--threshold`` gets a different gate. Marking an operand widens the
    pair until that operand reads back as itself, **still at one shared width**:
    widening only the configured side is the pre-#175 shape, which renders the
    ordering backwards.

    **Both flags exist because `diff.py`'s tolerance note has two configured
    operands**, and that is what separates this helper from its sibling.
    ``llm-eval-harness``' D-029 ships ``exact_other`` alone and its docstring
    says there is "deliberately no ``exact_value``" because "``value`` is the
    measured side at all six call sites". True there; false here. The
    per-snapshot tolerance note compares ``snapshot.tolerance`` against
    ``threshold`` -- neither measured -- and at
    ``tolerance=0.8500001, threshold=0.9000001`` it published "per-snapshot
    tolerance 0.850 overrides run threshold 0.900", in which *both* numbers are
    ones nobody set. The asymmetry over there is a property of that repo's call
    sites, not of the class; neither helper should be harmonised to the other
    without reading this paragraph.

    Not the collision #175/#177 fixed. That one is two *equal* renderings of two
    different numbers; this is two *unequal* renderings, each of a number nobody
    configured. Invisible while a threshold is round, which
    :data:`DEFAULT_THRESHOLD` is -- which is how five call sites carried it.
    """
    for width in range(places, max(places, COMPARISON_MAX_PLACES) + 1):
        rendered = (f"{value:.{width}f}", f"{other:.{width}f}")
        # Round-tripping is monotone in width: a wider rendering is at least as
        # close to the value, and the intervals that round to a given double
        # nest. So skipping a width cannot skip past a narrower acceptable one.
        if exact_value and float(rendered[0]) != value:
            continue
        if exact_other and float(rendered[1]) != other:
            continue
        if value == other or rendered[0] != rendered[1]:
            return rendered
    # Two distinct doubles too small for any fixed-point rendering to separate.
    # `repr` round-trips a float by definition, so it always distinguishes them
    # and reproduces a configured value exactly. This is the one exit that does
    # not guarantee a shared precision, which was already true before #181.
    return (repr(value), repr(other))


# ----------------------------------------------------------------------
# Embedder Protocol + dep-free reference
# ----------------------------------------------------------------------


class Embedder(Protocol):
    """Single-method seam for swapping embedder backends."""

    @property
    def model_name(self) -> str: ...
    def embed(self, text: str) -> list[float]: ...


HASH_EMBEDDING_DIM = 128


class HashEmbedder:
    """Deterministic hash-based embedder. Dep-free, hermetic.

    Its `model_name` (`hash-embedder-128d-ngram2` for the default `ngram=2`) is
    the embedding-model name a snapshot stores, so test fixtures don't trip the
    embedder-model-mismatch refusal (D-006).

    Bag-of-token-n-grams projected into 128 dims via SHA-256 hashing of each
    n-gram; L2-normalized. Production callers BYO via the Protocol — Cohere /
    Voyage / OpenAI / sentence-transformers all conform with a one-line wrapper.
    """

    def __init__(self, *, ngram: int = 2) -> None:
        # Extends sign-only `ngram < 1` to the portfolio positive-int contract
        # (`rag-production-kit#43`, `embedding-model-shootout#36`). Sign-only
        # accepted `True` (silently bound; `model_name` became
        # `"hash-embedder-128d-ngramTrue"` which then tripped the D-006
        # embedder-model-mismatch refusal at diff time, masking the construction
        # bug) and `1.5` / `math.nan` (silently bound; `range(len - ngram + 1)`
        # raised `TypeError` / `ValueError` deep in `embed()`).
        if not isinstance(ngram, int) or isinstance(ngram, bool) or ngram <= 0:
            raise ValueError(f"ngram must be a positive integer; got {ngram!r}")
        self.ngram = ngram

    @property
    def model_name(self) -> str:
        return f"hash-embedder-128d-ngram{self.ngram}"

    def embed(self, text: str) -> list[float]:
        if not isinstance(text, str):
            raise TypeError("text must be a str")
        tokens = [t for t in text.lower().split() if t]
        ngrams: list[str]
        if self.ngram == 1:
            ngrams = list(tokens)
        elif 0 < len(tokens) < self.ngram:
            # Too short for one full n-gram: the whole token sequence is its one
            # gram (#195, D-016). It used to produce NO grams and fall through to
            # the `e0` sentinel below, so every one-word text embedded to the same
            # vector -- `"negative"` passed against a `"positive"` snapshot at
            # cosine 1.0000, and every single-token category label scored the
            # same. A text with >= `ngram` tokens is untouched, so every stored
            # snapshot embedding of such a text is still reproduced bit for bit.
            ngrams = [" ".join(tokens)]
        else:
            ngrams = [
                " ".join(tokens[i : i + self.ngram]) for i in range(len(tokens) - self.ngram + 1)
            ]
        vec = [0.0] * HASH_EMBEDDING_DIM
        if not ngrams:
            vec[0] = 1.0
            return vec
        for ng in ngrams:
            h = hashlib.sha256(ng.encode("utf-8")).digest()
            slot = int.from_bytes(h[:4], "big") % HASH_EMBEDDING_DIM
            vec[slot] += 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity. Returns 0.0 if either vector is zero."""
    if len(a) != len(b):
        raise ValueError(f"vector length mismatch: {len(a)} vs {len(b)}")
    # A vector whose sum of squares is subnormal is rescaled first (#277). That
    # sum keeps only a few significant bits, so its norm is off by up to ~30%
    # and the clamp below hid the error: a candidate drifted from 14-day to
    # 30-day (true cosine 0.8182), embedded at scale 9.0157e-162, scored 1.0 and
    # PASSED. #272 refuses such a vector on the stored side at load; the
    # candidate comes from a BYO embedder at diff time, and cosine is
    # scale-invariant per vector, so dividing by the max-abs component gives
    # the exact score. A true zero vector has nothing to divide by and still
    # returns 0.0 below.
    a = _rescale_if_underflowed(a)
    b = _rescale_if_underflowed(b)
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    # Identical vectors are exactly 1.0, and nothing leaves [-1, 1] (#197). In
    # floats `dot / (sqrt(dot) * sqrt(dot))` is 0.9999999999999999 or
    # 1.0000000000000002 for about half of un-normalized vectors, so an identical
    # response FAILED `tolerance: 1.0` -- documented as passing only an
    # identical response -- with a note that read like real drift.
    #
    # Non-finite arithmetic (an overflowing embedder) is returned as NaN so the
    # callers' finiteness guards still raise: `min(1.0, nan)` is 1.0 in Python,
    # so a clamp applied first would launder NaN into a perfect score.
    #
    # The test is on the norm PRODUCT, not on the quotient (#267). When only one
    # sum of squares overflows, `dot / (finite * inf)` is a finite 0.0, not NaN:
    # a stored vector scaled by 1e160 scored 0.0000 against its own text and
    # failed at exit 1 with a note that read like real drift. Two finite norms
    # whose product overflows take the same road, so both cases land here.
    denom = na * nb
    if not math.isfinite(denom):
        return math.nan
    value = dot / denom
    if not math.isfinite(value):
        return value
    if list(a) == list(b):
        return 1.0
    return max(-1.0, min(1.0, value))


def _rescale_if_underflowed(vec: list[float]) -> list[float]:
    """Return ``vec`` divided by its max-abs component when its sum of squares is subnormal.

    Covers a sum that underflows to 0.0 too (every component near 1e-170): the
    vector is nonzero, so its direction is still defined (#277). Any other
    vector, a true zero vector included, is returned unchanged.
    """
    if sum(x * x for x in vec) >= sys.float_info.min:
        return vec
    peak = max((abs(x) for x in vec), default=0.0)
    if peak == 0.0 or not math.isfinite(peak):
        return vec
    return [x / peak for x in vec]


def _first_non_finite(vec: list[float]) -> tuple[int, float] | None:
    """Return ``(index, value)`` of the first non-finite component, or ``None``.

    Shared by every `cosine()` caller that consumes a BYO-`Embedder` vector so
    a `NaN`/`±Inf` component is rejected before it reaches `cosine()` (which
    only guards a zero norm) and silently yields a `nan` score (#67, #69).
    """
    return next(((i, v) for i, v in enumerate(vec) if not math.isfinite(v)), None)


def _finite_or_raise(score: float, *, model_name: str, where: str) -> float:
    """Guard the *output* of `cosine()`, symmetric to `_first_non_finite`'s input guard.

    `_first_non_finite` rejects non-finite input *components*, but an all-finite
    vector of out-of-range magnitude still overflows ``sum(x * x)`` to ``+inf``,
    so `cosine()` returns ``inf / inf = nan`` (e.g. two identical ``1e200``
    vectors score ``nan`` instead of ``1.0``). That ``nan`` slips the input guard
    and leaks into ``cosine_score`` / the HTML/JSON/PR-comment output as a
    misleading ``fail`` (``nan >= threshold`` is ``False``). Raise the same
    catchable `NonFiniteEmbeddingError` the input guard raises so the `run` batch
    records the row as ``error`` and continues — completing the guard the
    `NonFiniteEmbeddingError` docstring already promises (#67/#69 covered the
    non-finite-input path; this covers the finite-input overflow path).
    """
    if math.isfinite(score):
        return score
    raise NonFiniteEmbeddingError(
        f"cosine similarity came out non-finite ({score!r}) {where}: an all-finite "
        f"but out-of-range embedding from {model_name!r} overflowed the norm "
        "(sum of squares → ±inf). The embedder returned a non-normalized/corrupt "
        "vector; fix the embedder or re-run."
    )


# ----------------------------------------------------------------------
# Slot extraction (structural channel)
# ----------------------------------------------------------------------


#: Slot type -> the Python type(s) `isinstance` should accept for it.
#:
#: Annotated rather than inferred. The values mix a bare `type` with a
#: `tuple[type, type]`, so mypy widened the value type to `object` and
#: `isinstance(actual, expected_python)` below became uncheckable (#146).
#: `_ClassInfo` is what `isinstance` accepts, and this spells it out.
SLOT_TYPE_PYTHON: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}

# The slot types `extract_slots` actually has an extractor for. Schema-valid
# types outside this set (`array`/`object`/`null`, per `schema._ALLOWED_SLOT_TYPES`)
# are never extracted, so `diff_slots` must report them as `type_unknown` ("the
# tool did not try") — NOT `missing` ("the model failed to produce it"), which
# would misattribute a tool limitation as a model regression on every diff (#77).
_EXTRACTABLE_SLOT_TYPES = frozenset({"integer", "number", "string", "boolean"})


@dataclass(frozen=True)
class SlotDelta:
    """One slot's verdict in the structural channel."""

    name: str
    expected_type: str
    actual_value: Any
    status: str  # "ok" | "missing" | "type_mismatch" | "type_unknown"

    @property
    def is_failure(self) -> bool:
        # `type_unknown` means "the tool has no extractor for this schema-valid
        # slot type" (array/object/null) — "the tool did not try", NOT a model
        # regression (#77, see _EXTRACTABLE_SLOT_TYPES above). Counting it here
        # would force verdict=fail on every diff for such a slot, re-introducing
        # the exact misattribution #77 set out to fix. Only `missing` and
        # `type_mismatch` are real failures.
        return self.status not in ("ok", "type_unknown")

    def to_dict(self) -> dict[str, Any]:
        # Four-field contract (#51) — replaces `asdict(d)` in cli.py's
        # `_serialize_diff` so a future internal-only field on SlotDelta
        # can't silently leak into the `prompt-snap diff --json` shape.
        return {
            "name": self.name,
            "expected_type": self.expected_type,
            "actual_value": self.actual_value,
            "status": self.status,
        }


# `-?` is only a sign when the `-` is not glued to a preceding word char or
# hyphen. The old `-?\b\d+` matched the hyphen in a hyphenated token (`W-2`,
# `ABC-7`) as a unary minus — because the boundary between `-` and a digit is
# always a `\b` — and extracted a spurious negative, which then passed the
# `isinstance(int)` check and could mask a number-loss regression as `ok`. The
# `(?<![\w-])` lookbehind keeps genuine negatives (`-30`, `-2.5`) and the
# `14-day` → `14` case working while rejecting hyphenated identifiers. See #79.
# The `\.\d+` alternative catches a leading-decimal number (`.5`, `.05`, `-.5`),
# common for rates/probabilities/discounts. The old `-?\d+\.?\d*` required at
# least one digit *before* the point, so on `.05` the leading `.` failed to
# start a match but `\d+` then matched `05` — extracting `5.0` and dropping the
# fraction, silently masking a number-loss regression. The bare-`.`-only case
# (no trailing digit) is excluded, and `_INTEGER_RE` is unchanged (integers have
# no leading decimal). Preserves the #79 hyphen guards (`14-day`→14, `W-2`→none).
#
# One token pattern for BOTH slot types since #211, with thousands groups first.
# `_INTEGER_RE` was `-?\d+\b`, and `\d+\b` matches each HALF of an ordinary
# decimal: `Refunds take 3.5 days.` extracted 5 (the half nearest "days") with
# status `ok` -- the hard slot check passed on a value the response never
# stated. And neither pattern knew `1,000`: both extracted 0 from `,000`. An
# integer slot now sees the whole token; `_coerce_match` keeps an integral one
# as an int and a fractional one as the float it is, which `diff_slots` reports
# as `type_mismatch` -- a loud failure instead of a wrong `ok`. A `.` before a
# digit run is excluded by the lookbehind so `5` is never re-read out of `3.5`.
#
# The END of the token is guarded too (#217). It was `\b`, and a number glued
# to a unit fails `\b` at its true end, so the regex backtracked to a prefix
# that passes it: `2.5mg` matched `2.` (the `.` before `5` is a boundary) and
# `1,000kg` matched `1` (before the comma) -- status `ok` on a value the
# response never stated, while `30mg` already extracted nothing. The lookahead
# refuses to stop inside a token: not before a word char, a `.digit`, or a
# `,ddd` group. Against `\b` it only ever DROPS a match, never adds or changes
# one, so a glued number is `missing` (loud), the same as `30mg`. `\d+\.?\d*`
# became `\d+(?:\.\d+)?` with it: `\b` never let a token end on a bare `.`
# before a space, and this lookahead would, so `5.` at a sentence end would
# reach `_coerce_match`'s float route and lose a 17+ digit integer.
#
# A comma between digits is the same hazard (#315). Only a `,ddd` group was
# refused at the end, and nothing refused a start after `digit,`, so a comma
# decimal (de/fr/es/pt/ru/it) matched as two numbers: `14,5 days` stopped
# after `14` and then read `5` on its own, nearest "days", status `ok`; and
# `1,0000` read `0000`. Any digit-comma-digit run that is not a valid `,ddd`
# grouping is now one token with no match in it -- `missing`, as for #217.
# Reading `14,5` as 14.5 would be a locale decision; this does not make it.
#
# `,` was one member of a class (#319). Every other mark that writes a decimal
# point or a digit group between digits still read a fragment, status `ok`:
# `14٫5` -> 5, `14'5` -> 5, `14·5` -> 5, `Fr. 1'250.50` -> 1, `1 000` (U+202F) -> 0.
# `_NUM_SEP` is every mark that, between two digits, makes ONE number, and
# both guards refuse the whole class. A run the grammar cannot read is then
# `missing`, as for `14,5`; reading `1 000` as 1000 would be the same locale
# decision. What reads as TWO numbers stays out and still reads the nearer
# one: ASCII space (`3 5` can be a list) and every other space that is not a
# digit-group mark, quotation marks, `/`
# (`1/2`, `10/30`), `:` (`14:30`), primes (`5′10″`, feet and inches), `;`,
# the Arabic, ideographic and katakana list commas (`،` `、` `・`), and the
# Greek question mark U+0387 even though NFC folds it to U+00B7. `.` is not
# here because the grammar reads it and the first lookbehind already refuses
# a start after it. tests/test_slot_number_separators.py scans every Pd, Po,
# Zs, Pi and Pf codepoint and pins the set that is left.
#
# A dash before a digit is refused as a START whichever dash it is (#321). Only
# `-` was in the first lookbehind, so a range read a different end by the dash
# typed: `14-5 days` -> 14, but `14–5 days` (en dash) -> 5, and so for the
# other 24 dashes. `_DASH` is every Unicode Pd codepoint but `-`, enumerated
# from `unicodedata` (Unicode 16; tests/test_slot_number_dashes.py scans the
# category and fails on one that is missing). A range now reads its first
# value with any of them. None of them is a SIGN: only `-` is consumed by
# `-?`, so a number straight after another dash does not start at all
# (`–5` after a space read 5, sign lost, and is now `missing`), the same
# as `window-14` and `--5`. A dash followed by a space is untouched. What a
# range SHOULD read as is not decided here, nor is U+2212 MINUS SIGN (Sm).
#
# An exponent is not the value (#324). `1e-05` and `1e3` already read
# `missing`: the mantissa is glued to `e`, and the digits after it follow a
# word character or a `-`. But `+` and `^` are in neither start guard, so the
# signed-positive form Python's `repr` and `%e` print read its exponent, status
# `ok`: `1e+16 days` -> 16, `2.50e+06 days` -> 6, and likewise `2^10 days`
# -> 10, `10^-3 days` -> -3. A start is now refused after `<digit>e<sign>` and
# after `<digit>^` with or without a sign, where a sign is `_EXP_SIGN`: `+`,
# its fullwidth form, and U+2212 (`1e−05` read 5; ASCII `-` was already
# refused). Refusing the exponent alone would hand the slot the BASE instead
# (`2^10 days` -> 2), so the end guard refuses a number before `^<exponent>`
# and a mantissa before `×10^` / `*10^`: `6.02×10^23 days` is `missing`, not
# 23 and not 6.02. Only a digit before the `e` or the `^` triggers any of it:
# `+14 days` still reads 14, as do `e+3`, `1e +3`, `x^2 days` -> 2 and
# `^10 days` -> 10, whose `^` follows a letter or a space. Reading `1e+3` as
# 1000 is a separate decision and is not made here; `2**10`, `10^{23}` and
# superscript exponents are untouched.
#
# Three spellings still got past those guards (#329), each read with status `ok`:
#   - numpy prints a float with a bare trailing point, and the start guard
#     wanted a digit straight before the `e`: `1.e+16 days` -> 16, and
#     `1.e-05 days` -> 1 (the mantissa; `.e` is not `.digit`). A start is now
#     refused after `<digit>.e<sign>` and an end before `.e<digit>`, signed or
#     not. `14. Easy` and `14.e days` have no digit there and still read 14.
#   - #321 made every dash refuse the START of an exponent, but the end guard
#     on the base knew only `-` and `_EXP_SIGN`, so `10^–3 days` (en dash)
#     read 10. And the mantissa guard allowed one space each side of the
#     multiplication mark and no letter: `6.02 ×  10^23 days` and
#     `6.02 x 10^23 days` read 6.02. The sign after `^` is now any dash too,
#     the gap is any whitespace, and `x`/`X` is a multiplication mark in
#     exactly one place: between a number and `10^<digit>` (signed or not).
#     `2 x 4 days`, `14 x 10 days` and `3x faster` are not that and are unchanged.
#   - `-` was a sign after anything but a word character, a `.` or a dash, so
#     a range whose first end closes with a mark read its second end negated:
#     `5%-10% days` -> -10 while `5%–10% days` and `14-5 days` read the first
#     end. `-` is not a sign straight after `_NOT_SIGN_AFTER`: a percent or
#     per-mille sign, a degree sign, a prime, or a closing bracket. The number
#     after it then does not start, as in `14-5`, so these read 5. `(-10)`,
#     `x=-5` and `5% -10%` (a space) still read the negative. Currency marks
#     and the ASCII `"` inch mark are not in the set.
#
# Each of those three lists was written by hand and missed members of its own
# class (#335), so one number read differently by spelling, status `ok`:
# `1e<U+FE62>16 days` (small plus) -> 16 where the fullwidth plus was missing;
# `5<U+066A>-10<U+066A> days` (Arabic percent) -> -10 where `5%-10%` read 5;
# and `6.02 <U+00B7> 10^23 days` (a spaced middle dot), and the same with
# U+2022 (bullet) or U+2715 (multiplication X), -> 6.02 where the U+22C5 dot
# operator was missing. The lists are now populations read
# from the Unicode database, and tests/test_slot_number_mark_classes.py scans
# every codepoint and fails on a member that is absent:
#   - `_EXP_SIGN`: every character whose NFKC form is `+`, plus U+2212.
#   - the percent signs in `_NOT_SIGN_AFTER`: every `Po` character whose name
#     ends in `PERCENT SIGN`. NFKC cannot find U+066A; it has no decomposition.
#   - `_TIMES`: the four marks the guard already had, the three #335 names
#     (U+00B7, U+2022, U+2715), and every character whose NFKC form is one of
#     those seven. U+00B7 glued between digits was already refused as a
#     `_NUM_SEP` mark; it is the spaced form that this adds.
# Not decided, and reading as before: closing quotation marks (U+00BB: -10),
# the Arabic-Indic per mille and per ten thousand signs, superscript and
# subscript minus, and multiplication operators outside those seven (U+2716,
# U+2217, U+2A2F).
#
# An underscore at a word edge is markdown emphasis, not part of the number
# (#333). `\w` takes `_`, so both guards refused `_14_`: `The window is _14_
# days.` read `missing` while `**14**` read 14, and with a second number in the
# text (`Order 4417: ...`) the slot read that one instead, status `ok`. A run
# of one to three underscores (`_x_`, `__x__`, `___x___`) is now looked
# through on both sides, and whatever is beyond it is judged as before: a
# letter, a digit, a `.` or a dash still refuses the start, a letter or digit
# still refuses the end. So `window_14`, `14_days`, `1_000`, `v2_14` and
# `window-_14_` read exactly as they did, and four or more underscores (a
# fill-in blank) are not emphasis. Only the first start guard and the first
# end alternative look through the run; the separator and exponent guards
# see the characters as written.
_ALNUM = r"[^\W_]"  # a letter or digit: `\w` without `_`
_EMPHASIS = r"_{0,3}"  # the underscore run of markdown emphasis, either side of a word
_EXP_SIGN = (
    "+\uff0b\ufe62\u207a\u208a\ufb29"  # every character whose NFKC form is `+`
    "\u2212"  # minus sign
)
_NOT_SIGN_AFTER = (
    "%\uff05\ufe6a\u066a"  # every Po character named `... PERCENT SIGN`
    "\u2030\u2031"  # per mille, per ten thousand
    "\u00b0\u2032\u2033\u2034\u2057"  # degree; prime, double, triple, quadruple
    ")\\]}\uff09\uff3d\uff5d"  # closing brackets, ASCII and fullwidth
)
_DASH = (
    "\u058a\u05be\u1400\u1806"  # Armenian hyphen, maqaf, Canadian syllabics, Mongolian
    "\u2010\u2011\u2012\u2013\u2014\u2015"  # hyphen, non-breaking, figure, en, em, bar
    "\u2e17\u2e1a\u2e3a\u2e3b\u2e40\u2e5d"  # oblique and double hyphens, 2- and 3-em
    "\u301c\u3030\u30a0"  # wave dash, wavy dash, katakana-hiragana double hyphen
    "\ufe31\ufe32\ufe58\ufe63\uff0d"  # vertical em and en, small em, small and fullwidth `-`
    "\U00010d6e\U00010ead"  # Garay hyphen (Unicode 16), Yezidi hyphenation mark
)
_NUM_SEP = (
    ","  # decimal comma (#317), and the group mark the grammar reads as `,ddd`
    "\uff0c\ufe50\ufe10"  # fullwidth, small and vertical comma: NFKC `,`
    "\uff0e\ufe52\u2024"  # fullwidth and small full stop, one dot leader: NFKC `.`
    "'\uff07\u2019"  # apostrophe (fullwidth too) and U+2019: Swiss group, 1'250
    "\u066b\u066c"  # Arabic decimal and thousands separators: only ever numeric
    "\u00b7"  # middle dot: the British raised decimal point, 14·5
    "\u00a0\u202f"  # no-break and narrow no-break space: fr/ru/pl group marks
    "\u2009\u2007"  # thin space (SI group mark) and figure space (made for digits)
)
# A multiplication mark between a mantissa and `10^`: the seven marks below and
# every character whose NFKC form is one of them.
_TIMES = (
    "\u00d7\u2715"  # multiplication sign, multiplication X
    "*\uff0a\ufe61"  # asterisk: ASCII, fullwidth, small
    "\u22c5\u2219\u2022"  # dot operator, bullet operator, bullet
    "\u00b7\u0387"  # middle dot, and Greek ano teleia, which NFKC folds to it
)
# What a number may not start straight after: a letter, a digit, a `.` or a dash.
_NO_START = rf"(?:{_ALNUM}|[.{_DASH}-])"
_NUMBER_RE = re.compile(
    rf"(?<!{_NO_START})(?<!{_NO_START}_)(?<!{_NO_START}__)(?<!{_NO_START}___)(?<!____)"
    rf"(?<!\d[{_NUM_SEP}])"
    rf"(?<!\d[eE][{_EXP_SIGN}])(?<!\d\.[eE][{_EXP_SIGN}])(?<!\d\^)(?<!\d\^[{_EXP_SIGN}])"
    rf"(?:(?<![{_NOT_SIGN_AFTER}])-)?"
    r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    rf"(?!_{{0,3}}{_ALNUM}|____|\.\d|[{_NUM_SEP}]\d|\.[eE][{_EXP_SIGN}{_DASH}-]?\d|\^[{_EXP_SIGN}{_DASH}-]?\.?\d"
    rf"|\s*[{_TIMES}]\s*10\^|\s*[xX]\s*10\^[{_EXP_SIGN}{_DASH}-]?\d)"
)
_INTEGER_RE = _NUMBER_RE
# A single-quoted span opens after a non-word character and closes before one
# (#235). Any two apostrophes made a pair, and contractions and possessives are
# apostrophes: `I don't know ... I can't say` extracted `t know ... I can` as
# the slot's value, so a slot the answer never stated passed, and
# `It's the 'Pro' plan.` read `s the ` instead of `Pro`.
# A double quote straight after a digit is an inch or second mark, not an
# opening quote (#290). #235 left this arm alone, so `Our 12" and 16" pizzas`
# extracted ` and 16` and a slot the answer never stated passed. Only the
# opening side is guarded: a closing `"` after a digit is a real quoted value
# far more often than not (`the "Plan 2" tier`), and with no inch mark able to
# open a span, two of them can no longer pair up.
# #235's guards only see an apostrophe INSIDE a word (#297). A word-initial
# elision opens like a quote and a plural possessive closes like one, so
# `the '90s our customers' records` extracted `90s our customers` and
# `'til the customers' tickets` extracted `til the customers`. An opener
# straight before a digit (`'90s`, `'24`) or a whole elided word (`'til`,
# `'em`, `'cause`, `'n'`, `'tis`, `'twas`) is refused instead. The closer is
# left alone: a real quoted value can end in `s` (`'Teams'`), and with the
# elision unable to open, the possessive has nothing to pair with. A vulgar
# fraction is a number too, so `3½" and 5¼"` is the #290 inch-mark case.
# #297's word list was written from memory, and the apostrophe shape it
# refused still got through two other ways (#301). `Corp.'s`, `(Jane)'s` and
# `U.S.'s` are a possessive glued to punctuation, which `(?<!\w)` admits, and
# `'bout`, `'round`, `'cos` were not on the list. Three rules now refuse an
# opener. The first needs no list: an apostrophe straight after a sentence
# terminator, a closing bracket or a closing curly quote is attached to the
# token before it, and a real quote opens after a space, an opening bracket,
# a colon or a dash. `"` and markdown `*_` close and open, so they are not on
# it (`**'Pro'**`). The second is a contraction or possessive tail (`'s`,
# `'ll`, `'re`...) before a non-word character, which covers `"Acme"'s` and
# `**Acme**'s`. A quoted single letter (`'S'`, `'M'`) is still a value. The
# elision catalogue is the backstop for an opener after a space.
# Every guard on this arm was written with `\w`, and `\w` takes `_` (#348). So
# `_'Pro'_` and `__'Pro'__` were refused at both ends and the slot was missing
# where `*'Pro'*` and `_"Pro"_` read `Pro`. A run of one to three underscores
# beside either apostrophe is now looked through, the rule `_NUMBER_RE` states
# above `_EMPHASIS`, and whatever is beyond the run is judged as before: a
# letter, a digit or an attaching mark still refuses the opener, a letter or
# digit still refuses the closer. So `snake_case's`, `_x_'s`, `__init__'s` and
# `'Pro'_s` read exactly as they did, and four or more underscores (a fill-in
# blank) are not emphasis. An opener that is only admitted through a run gets
# the elision and tail checks on the same boundary, or `_'til_ the customers'
# records` would open where `'til the customers' records` does not; an opener
# with no underscore before it is checked exactly as it was. The lookbehinds
# are fixed-width, one per run length; there is no unbounded repeat.
_ATTACHING = ".!?…。！？｡)\\]}”’»›」』）】〕〗〙〛〉》］｝"
_TAILS = "s|d|ll|re|ve|m|t"
_ELISIONS = "til|em|cause|n|tis|twas|bout|round|cos|cuz|kay|neath|gainst|tween|cept|ere"
_QUOTE_START = (
    "".join(f"(?<!{_ALNUM}{'_' * k})(?<![{_ATTACHING}]{'_' * k})" for k in range(4)) + "(?<!____)"
)
_QUOTE_END = f"(?!{_ALNUM}|_{{1,3}}{_ALNUM}|____)"
_QUOTED_RE = re.compile(
    r"(?<![\d¼-¾⅐-⅞])\"([^\"]+)\""
    rf"|{_QUOTE_START}'(?!\d|(?i:{_ELISIONS})(?!\w)|(?i:{_TAILS})(?![\w'])"
    rf"|(?<=_')(?:(?i:{_ELISIONS})|(?i:{_TAILS})(?!')){_QUOTE_END})"
    rf"([^']+)'{_QUOTE_END}"
)


def extract_slots(text: str, slot_specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pull structured slot values out of `text`.

    Heuristic-based, intentionally simple. The diff layer's job is to *catch
    regressions* — silently passing because the extractor missed a slot is
    much worse than failing because the heuristic was strict. Extraction
    rules per slot type:

    - `integer` / `number`: scan the text for the first numeric token. The
      slot's `description` field is consulted as a hint ("days", "minutes",
      "dollars") to disambiguate when multiple numbers are present, by
      preferring numbers near the hint word.
    - `string`: prefer a quoted string; fall back to the slot's `description`
      keyword being mentioned in the text.
    - `boolean`: look for "yes"/"no"/"true"/"false" keywords.
    - other types: not extracted; reported as `type_unknown` so callers can
      see we didn't try.
    """
    out: dict[str, Any] = {}
    if not slot_specs:
        return out
    lowered = text.lower()
    # One binding across three branches, so its type is the union of the three
    # extractors' returns. Left to inference it took the *first* branch's type
    # and every later branch read as an error (#146). Each branch writes into
    # `out[name]` immediately and none reads another branch's binding, so the
    # union is real and there is nothing to restructure — only to state.
    value: int | float | str | bool | None
    for name, spec in slot_specs.items():
        slot_type = spec.get("type")
        # NOT lowered (#215): the hint search already matches case-insensitively, and
        # `"İ".lower()` is `i` + U+0307, which `re.IGNORECASE` never matches
        # against `İ` -- a hint word spelled exactly as in the text was lost.
        hint = spec.get("description") or ""
        if slot_type in ("integer", "number"):
            value = _extract_number(text, hint, want_int=(slot_type == "integer"))
            if value is not None:
                out[name] = value
        elif slot_type == "string":
            value = _extract_string(text, hint, name)
            if value is not None:
                out[name] = value
        elif slot_type == "boolean":
            value = _extract_boolean(lowered)
            if value is not None:
                out[name] = value
    return out


def _coerce_match(raw: str, *, want_int: bool) -> int | float | None:
    """Convert one regex match to a finite number, or ``None`` if it isn't one.

    A bare ``int(raw)`` / ``float(raw)`` is total for every number a model
    plausibly writes and fails on exactly one shape — a very long digit run —
    which is the shape a degenerate repetition loop produces. That is the
    pathology this tool exists to catch, so the extractor has to survive it
    (#131).

    Both coercions fail differently and neither failure was handled:

    - ``int`` raises ``ValueError`` past CPython's int↔str digit cap
      (``sys.get_int_max_str_digits()``, 4300 by default). Nothing in
      ``diff_slots`` or ``diff_response`` catches it, so it escaped as a raw
      traceback at exit 1 — the contract #99/#111/#113/#115/#117/#119/#126
      have been closing everywhere else.
    - ``float`` does *not* raise. ``float("9" * 400)`` is ``inf``, which then
      passed the ``isinstance(actual, float)`` check as ``status: "ok"`` and
      egressed into ``--format json`` as a bare ``Infinity`` token. That is
      not valid JSON, so ``jq`` / ``JSON.parse`` / a Go or Rust decoder
      rejects the whole document — the same non-finite-at-egress class as
      rag-production-kit#137.

    The finiteness rule was written as ``if not want_int and not
    math.isfinite(value)``, i.e. scoped to one branch of this function, and the
    paragraph above framed the hazard as a ``float`` problem. Both were wrong,
    and in the same direction: the *integer* branch had no magnitude bound at
    all, so the docstring's own example split (#147)::

        digits            want_int=True        want_int=False
             3           int(3 digits)                 999.0
            20          int(20 digits)                 1e+20
           309         int(309 digits)                  None
           400         int(400 digits)                  None   <- the example above
          4299        int(4299 digits)                  None
          4301                    None                  None   <- CPython digit cap

    The integer route reaches the *same destination by a quieter road*. It
    produces **valid** JSON, so there is no decoder rejection to notice —
    ``JSON.parse`` of a 400-digit integer literal returns ``Infinity``, and
    ``jq`` and most Go/Rust ``float64`` decoders do the same, with no error.
    The float route at least stopped the pipeline.

    Reachability is this docstring's own argument: a very long digit run "is
    the shape a degenerate repetition loop produces", and such a loop hits
    ``_INTEGER_RE`` exactly as readily as ``_NUMBER_RE``.

    So the rule is now stated once, for both branches: the value must be
    representable as a finite IEEE-754 double, which is what the float branch
    always enforced. Note ``float()`` fails *differently* on the two inputs —
    ``float("9" * 309)`` is ``inf`` while ``float(int("9" * 309))`` raises
    ``OverflowError`` — so both arms are needed. The boundary is exact::

        308 digits -> float -> 1e+308          finite; both branches accept
        309 digits -> inf / OverflowError      both branches reject

    Precision loss *below* that threshold (a 20-digit integer does not survive
    a ``float64`` round trip intact) is deliberately left alone: it is a
    different concern with a different threshold (``2**53``), and it needs an
    argument about what a slot value is for. A value that becomes ``Infinity``
    needs no such argument.

    Returning ``None`` lets the caller move on to the next match, and if none
    is representable ``diff_slots`` renders the slot as ``missing`` → a
    failing verdict, which is the right answer for a degenerate response and
    needs no new status in the ``--json`` contract.
    """
    raw = raw.replace(",", "")  # a thousands group (#211); the regex admits only `d{1,3}(,ddd)+`
    try:
        value: int | float
        if not want_int:
            value = float(raw)
        elif "." in raw:
            # A decimal in an integer slot (#211): integral (`3.0`) is the int,
            # fractional (`3.5`) stays a float so the slot reads `type_mismatch`.
            as_float = float(raw)
            value = int(as_float) if as_float.is_integer() else as_float
        else:
            value = int(raw)
    except (ValueError, OverflowError):
        return None
    if not _is_finite_double(value):
        return None
    return value


def _is_finite_double(value: int | float) -> bool:
    """True when ``value`` survives as a finite IEEE-754 double.

    One rule for both branches of ``_coerce_match`` (#147). ``math.isfinite``
    alone is not it: for a Python ``int`` it is *always* ``True``, however many
    digits the int has, which is precisely why conditioning the old guard on
    ``not want_int`` looked harmless and was not.

    ``float()`` is the conversion every downstream ``float64`` JSON decoder
    performs, so asking it directly is asking the question that matters — and
    it fails in two different ways depending on the input's Python type, hence
    both arms.
    """
    try:
        return math.isfinite(float(value))
    except OverflowError:
        # `float(huge_int)` raises where `float(huge_str)` returns `inf`.
        return False


def _first_representable(matches: Sequence[re.Match[str]], *, want_int: bool) -> int | float | None:
    for match in matches:
        value = _coerce_match(match.group(0), want_int=want_int)
        if value is not None:
            return value
    return None


def _extract_number(text: str, hint: str, *, want_int: bool) -> int | float | None:
    pattern = _INTEGER_RE if want_int else _NUMBER_RE
    matches = list(pattern.finditer(text))
    if not matches:
        return None
    if hint:
        # Prefer the number closest to the hint word -- found as a WORD (#306),
        # as `_extract_string` finds its keywords (#298). A substring search
        # found `days` inside `Sundays` and `Holidays`, and the number beside
        # that false hit won: a fractional refund window read as the `9` of
        # "open Sundays 9 to 5", so #211's `type_mismatch` became a pass.
        # Edge punctuation is stripped first, so `requested.` can match.
        #
        # The search runs on `text` itself, never a lowered copy, and indexes
        # `text` with the result (#213): `"İ".lower()` is two characters, so a
        # position found in `text.lower()` drifted right past every `İ`.
        hint_words = [w for w in (_EDGE_PUNCT.sub("", w) for w in hint.split()) if _is_keyword(w)]
        for hw in hint_words:
            found = re.search(_keyword_pattern(hw), text, re.IGNORECASE)
            if found:
                idx = found.start()
                # Nearest to `idx` first, then outward. `sorted` is stable, so
                # the head of this list is the same match `min(...)` picked
                # before — the ordering only matters when the nearest token
                # turns out to be unrepresentable, in which case a perfectly
                # good number elsewhere in the response should still be found
                # rather than poisoning the whole extraction (#131).
                by_distance = sorted(matches, key=lambda m: abs(m.start() - idx))
                value = _first_representable(by_distance, want_int=want_int)
                if value is not None:
                    return value
                # Every match is unrepresentable; a different hint word ranks
                # the same set, so it cannot help.
                return None
    return _first_representable(matches, want_int=want_int)


# Leading/trailing punctuation on a description word (#298): `caveat,` -> `caveat`.
_EDGE_PUNCT = re.compile(r"^[\W_]+|[\W_]+$")
# Scripts written without spaces between words (#302): CJK ideographs, kana,
# Bopomofo, Hangul, Thai, Lao, Khmer, Myanmar. `\w` matches all of them, so
# #298's `(?<!\w)kw(?!\w)` never matched a CJK keyword inside CJK text
# (`プラン名はProです。`). A keyword edge in one of these scripts takes no
# boundary, and a spaced-script edge only refuses a spaced-script word
# character beside it: a script change is a word edge (`您的plan是`).
_UNSPACED = (
    "\u0e00-\u0eff"  # Thai, Lao
    "\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f"  # Myanmar
    "\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff\uffa0-\uffdc"  # Hangul
    "\u1780-\u17ff\u19e0-\u19ff"  # Khmer
    "\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f"  # kana, 々〆〇
    "\u3100-\u312f\u31a0-\u31bf"  # Bopomofo
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"  # ideographs
)
_UNSPACED_CHAR = re.compile(f"[{_UNSPACED}]")


def _is_keyword(word: str) -> bool:
    """Whether a description word is long enough to search for (#307).

    `len > 3` stands in for "a meaningful word" in spaced text: it drops `of`,
    `the`, `if`. In an unspaced script a whole word is often two or three
    characters (`套餐`, `プラン`, `요금제`), so the same floor dropped every one,
    and a CJK description of short words never matched its own canonical. A
    word with an unspaced-script edge needs two characters -- one ideograph
    alone (`天`) sits inside too many other words.
    """
    if word and (_UNSPACED_CHAR.match(word[0]) or _UNSPACED_CHAR.match(word[-1])):
        return len(word) >= 2
    return len(word) > 3


# A keyword's spaced-script edge (#343). Both edges refused any word character
# outside the unspaced scripts, and `\w` takes `_`, so a keyword in underscore
# emphasis was never found: `You are on the _Pro plan_.` read `missing` for a
# string slot where `*Pro plan*` read, and a number slot whose hint was the
# emphasised word (`_14.5 days_`) fell through to the next hint or to the
# first number in the text. #337 gave
# numbers and yes/no words the rule stated above `_EMPHASIS`, and this is the
# same rule: a run of one to three underscores at the edge is looked through,
# and the keyword is refused only for what lies beyond it. A letter or digit
# beyond the run still joins the word, so `plan_b`, `my_plan` and `plan_name`
# are not `plan`, and four or more underscores (a fill-in blank) are not
# emphasis. With no underscore beside the keyword both guards accept and
# refuse what the old ones did.
#
# Beyond the run an unspaced-script character joins too (`_ALNUM`, not
# `_SPACED_ALNUM`): `プラン_plan` did not match before and does not now. The
# lookbehinds are fixed-width, one per run length, as in `_NUMBER_RE`; there is
# no unbounded repeat, so a search is linear in the text.
_SPACED_ALNUM = f"[^\\W_{_UNSPACED}]"
_KEYWORD_START = f"(?<!{_SPACED_ALNUM})(?<!{_ALNUM}_)(?<!{_ALNUM}__)(?<!{_ALNUM}___)(?<!____)"
_KEYWORD_END = f"(?!{_SPACED_ALNUM}|_{{1,3}}{_ALNUM}|____)"


def _keyword_pattern(kw: str) -> str:
    """`kw` as a word, bounded only on its spaced-script edges (#298, #302).

    An underscore run of one to three at such an edge is markdown emphasis and
    is looked through (#343); see `_KEYWORD_START`.
    """
    head = "" if _UNSPACED_CHAR.match(kw[0]) else _KEYWORD_START
    if _UNSPACED_CHAR.match(kw[-1]):
        return head + re.escape(kw)
    return head + re.escape(kw) + f"s?{_KEYWORD_END}"


def _extract_string(text: str, hint: str, name: str) -> str | None:
    quoted = _QUOTED_RE.search(text)
    if quoted:
        return quoted.group(1) or quoted.group(2)
    # Fallback: if any meaningful word from the hint or the slot name appears,
    # report the surrounding sentence as the slot value.
    #
    # As a WORD (#298). A substring search found the `name` of
    # "plan name" was found inside `username` and `renamed`, and a slot the
    # answer never stated read as present: here the hit IS the value. A
    # plural `s` still matches (`plans`). Edge punctuation is stripped first:
    # the shipped `eligibility_caveat` description split into `caveat,` and
    # `fees").`, which no response could ever contain as written.
    keywords = [
        w for w in (_EDGE_PUNCT.sub("", w) for w in (hint + " " + name).split()) if _is_keyword(w)
    ]
    for kw in keywords:
        word = re.search(_keyword_pattern(kw), text, re.IGNORECASE)
        if word:
            idx = word.start()
            # Trim to the surrounding sentence.
            sentence = _sentence_around(text, idx)
            return sentence
    return None


# Sentence terminators, one row per script -- the set chunking-strategies-lab
# (csl#240) and rag-production-kit (rag#301) settled on:
#   ASCII  . ! ?          Devanagari  । ॥        Arabic/Urdu  ؟ ۔
#   Ethiopic  ። ፧        Armenian  ։ ՜ ՞      Myanmar  ။    Khmer  ។ ៕
#   CJK  。！？ ｡ (halfwidth)                    general  … ‼ ⁇ ⁈ ⁉
_TERMINATORS = ".!?…。！？｡؟۔।॥።፧։՜՞။។៕‼⁇⁈⁉"
_CJK_TERMINATORS = "。！？｡"
# A boundary is a newline, a terminator run followed by whitespace or the end
# of the text, or a CJK full stop, which takes no space after it (#225). The
# old rule was any `.` and nothing else: a decimal point cut `3.5 days` to
# `...allows 3.`, and `?`, `!` and `。` never ended a sentence, so the previous
# one came along with the slot.
# Closing punctuation that stays with the sentence it ends (#239): `.)`, `.”`,
# `。」`. Without it the previous sentence came along with the slot value. The
# set rag-production-kit settled on (#262, rag#320's `text.SENTENCE_CLOSERS`),
# as the terminator set above came from rag#301.
_CLOSERS = "\"'”’»›)]}*_`~」』）】〕〗〙〛〉》＂＇］｝"
_SENTENCE_BOUNDARY = re.compile(
    rf"\n|[{re.escape(_TERMINATORS)}]+[{re.escape(_CLOSERS)}]*(?=\s|$)"
    rf"|[{re.escape(_CJK_TERMINATORS)}]+[{re.escape(_CLOSERS)}]*"
)


def _sentence_around(text: str, idx: int) -> str:
    """The sentence of ``text`` that contains position ``idx``, terminator included."""
    start = 0
    for boundary in _SENTENCE_BOUNDARY.finditer(text):
        if boundary.end() <= idx:
            start = boundary.end()
            continue
        if boundary.start() >= idx:
            return text[start : boundary.end()].strip()
    return text[start:].strip()


# A yes/no word may be wrapped in underscore emphasis (#333), under the rule
# `_NUMBER_RE` states above `_EMPHASIS`. Both patterns were `\b...\b`, so
# `_Yes_` read `missing`, and an emphasised negative beside a plain positive
# read the positive: `Is a refund allowed? _No_.` -> True. Each term may now
# carry up to three underscores on either side, and the run must end at a
# non-word character, so `refund_allowed`, `allow_no_reply`, `is_enabled` and
# `yes_no` still hold no term. With no underscore beside the term these are
# the old patterns exactly.
_TRUE_TERMS = "yes|true|allowed|permitted|enabled"
_BOOL_TRUE_RE = re.compile(rf"(?<!\w){_EMPHASIS}({_TRUE_TERMS}){_EMPHASIS}(?!\w)", re.IGNORECASE)
_BOOL_FALSE_RE = re.compile(
    rf"(?<!\w){_EMPHASIS}(no|false|not\s+allowed|refused|disabled|denied){_EMPHASIS}(?!\w)",
    re.IGNORECASE,
)

# A negation cue immediately before a positive term. `_BOOL_FALSE_RE` spelled
# out `not\s+allowed` — the negated form of exactly one of the five terms in
# `_BOOL_TRUE_RE` — so `not permitted`, `not enabled`, `not true` and `not yes`
# fell straight through to the positive branch and extracted as `True`, the
# precise inversion the negative-first ordering exists to prevent (#142). The
# bare word `not` was also the only cue recognised, so `isn't allowed`,
# `cannot be enabled` and `never allowed` inverted too.
#
# Deriving the negation instead of enumerating negated pairs is what keeps this
# from being whack-a-mole: adding a sixth positive term to `_BOOL_TRUE_RE` now
# gets its negated form for free, which is exactly the maintenance trap that
# produced this bug.
#
# The contractions are derived too (#263): any `n't` is a cue, under any of the
# three apostrophes text arrives with -- `'`, the typographic `’` (U+2019)
# that LLMs and word processors emit, and `ʼ` (U+02BC). The hand list spelled
# eleven contractions with a straight apostrophe, so `aren’t allowed` and
# `shouldn't be allowed` extracted True.
#
# `_ALNUM` (defined beside `_NUMBER_RE`) is a letter or digit. `\w` also takes `_`, which
# in a model's answer is markdown emphasis far more often than part of a word: under `\b`,
# `_not_ allowed` had no cue at all and extracted True (#325).
_NEGATION_CUES = rf"(?:not|never|cannot|no|{_ALNUM}+n['\u2019\u02bc]t)"

# What may sit between the cue, the fillers and the term (#325). It was bare
# whitespace, so `**not** allowed`, `*not* allowed`, `not-allowed`,
# `not "allowed"` and `**aren't** allowed` broke the match and the positive
# pattern read the term alone: True. The gap is now whitespace and/or marks
# that WRAP or JOIN words -- markdown emphasis (`*`, `_`), a backtick, double
# quotes, a hyphen (`-`, U+2010, U+2011) -- plus a single quote at a word edge
# (inside a word it is a possessive, `John's`, not a wrapper).
#
# Deliberately NOT in the gap: marks that can end a clause -- `,` `;` `:` `.`
# `!` `?` and the en/em dashes. `Refunds are not, however, allowed` needs the
# comma crossed, but so would `If not, refunds are allowed`, which reads True
# today and is right. `~` is out too: `~~not~~ allowed` is a struck-out "not".
_GAP = (
    r"(?:[\s*_`\"\u201c\u201d\u00ab\u00bb\-\u2010\u2011]"
    r"|(?<!\w)['\u2018\u2019]|(?<=\w)['\u2018\u2019](?!\w))+"
)

# One filler word, optionally bracketed whole: `not (yet) allowed`. A bracket
# is not a gap mark, so the cue cannot reach INTO a bracketed clause --
# `It is not broken (refunds are allowed)` stays True. An inner `_` is allowed
# only between letters, so a run of underscores has one reading (gap), not a
# choice of gap or filler at every position; and the word is an atomic group,
# so `a_b_c_...` is one filler rather than a split to retry at every `_`
# (measured without it: 0.4 s on `not ` + 2,000 repeats of `a_`).
_FILLER_WORD = rf"(?>{_ALNUM}+(?:_+{_ALNUM}+)*)"
_FILLER = rf"(?:{_FILLER_WORD}|\({_FILLER_WORD}\)|\[{_FILLER_WORD}\])"

# The window between cue and term: up to two short filler words, so
# `cannot be enabled` and `is not currently permitted` are caught while an
# unrelated `not` far earlier in the sentence is not. This is a heuristic
# extractor by design — unbounded negation scope would be worse than the bug,
# because it would start inverting sentences that merely contain a `not`.
_NEGATED_TRUE_RE = re.compile(
    rf"(?<!{_ALNUM}){_NEGATION_CUES}(?!{_ALNUM})"
    rf"(?:{_GAP}{_FILLER}){{0,2}}{_GAP}"
    rf"({_TRUE_TERMS})(?!{_ALNUM})",
    re.IGNORECASE,
)

# `_NEGATED_TRUE_RE.search` was quadratic on a long run of cues joined by
# underscores (#338): `"___no" * 12000` took 3 s. Nothing backtracks. A cue
# with more of the run after it has one way on: the underscores are the gap,
# and `_FILLER_WORD`, being atomic, reads the rest of the run to its end. That
# is one pass, and it fails once -- but `search` then starts again at the next
# cue and reads the rest of the same run again, for every cue in it.
#
# Every one of those cues arrives at the same place, the end of the run, with
# the same pattern left to match. So once one of them has failed, a later cue
# of the run can match in only one way, which does not read the run: a term
# glued straight to it (`no_allowed`). `_search_negated_true` tries the
# pattern, unchanged, at each place a cue starts, in order, and skips a start
# that this proves cannot match. What it returns is what `search` returns;
# tests/test_boolean_negation_linear.py runs the two side by side.
_CUE_START_RE = re.compile(
    rf"(?<!{_ALNUM})(?={_NEGATION_CUES}(?!{_ALNUM}))", re.IGNORECASE
)  # zero-width: every position where `_NEGATED_TRUE_RE` can begin
_CUE_IN_RUN_RE = re.compile(
    rf"{_NEGATION_CUES}(?!{_ALNUM})_+(?={_ALNUM})", re.IGNORECASE
)  # a cue with more of its run after it; ends where the filler word would start
_CUE_GLUED_TERM_RE = re.compile(
    rf"{_NEGATION_CUES}(?!{_ALNUM})_+(?:{_TRUE_TERMS})(?!{_ALNUM})", re.IGNORECASE
)
_FILLER_WORD_RE = re.compile(_FILLER_WORD)


def _search_negated_true(text: str) -> re.Match[str] | None:
    """``_NEGATED_TRUE_RE.search(text)``, without reading a run again for each cue in it."""
    # [dead_from, dead_to): the part of an underscore-joined run after a cue
    # that failed. Nothing that matches can follow the end of that run.
    dead_from = dead_to = 0
    for cue_start in _CUE_START_RE.finditer(text):
        start = cue_start.start()
        in_run = _CUE_IN_RUN_RE.match(text, start)
        dead = in_run is not None and dead_from <= start and in_run.end() < dead_to
        if dead and _CUE_GLUED_TERM_RE.match(text, start) is None:
            continue
        found = _NEGATED_TRUE_RE.match(text, start)
        if found is not None:
            return found
        if in_run is not None:
            rest = _FILLER_WORD_RE.match(text, in_run.end())
            if rest is not None:
                dead_from, dead_to = in_run.end(), rest.end()
    return None


def _extract_boolean(lowered: str) -> bool | None:
    # Negatives are checked before positives so "not allowed" wins over the
    # lone "allowed" — and `_NEGATED_TRUE_RE` is what makes that ordering
    # actually cover the class, rather than the single phrasing that was
    # spelled out by hand.
    #
    # Not changed here: a negated *negative* (`not refused`, `not denied`)
    # still resolves to `False`. Flipping those is a genuine semantic
    # judgement for a heuristic extractor — "not denied" is not the same claim
    # as "allowed" — the phrasings are much rarer, and changing them would
    # alter existing behaviour rather than repair a stated invariant. Filed as
    # a question on #142 rather than decided silently here.
    if _search_negated_true(lowered) or _BOOL_FALSE_RE.search(lowered):
        return False
    if _BOOL_TRUE_RE.search(lowered):
        return True
    return None


def diff_slots(slot_specs: dict[str, dict[str, Any]], candidate_text: str) -> list[SlotDelta]:
    """Compare extracted slot values from `candidate_text` against `slot_specs`."""
    if not slot_specs:
        return []
    extracted = extract_slots(candidate_text, slot_specs)
    deltas: list[SlotDelta] = []
    for name, spec in slot_specs.items():
        slot_type = spec.get("type", "string")
        # Anything we don't have an extractor for — a schema-valid
        # array/object/null, or an unrecognized type — is `type_unknown`, not a
        # model regression. Gating on SLOT_TYPE_PYTHON (which lists array/object/
        # null) wrongly let those fall through to the `missing` branch below (#77).
        if slot_type not in _EXTRACTABLE_SLOT_TYPES:
            deltas.append(
                SlotDelta(
                    name=name, expected_type=slot_type, actual_value=None, status="type_unknown"
                )
            )
            continue
        if name not in extracted:
            deltas.append(
                SlotDelta(name=name, expected_type=slot_type, actual_value=None, status="missing")
            )
            continue
        actual = extracted[name]
        expected_python = SLOT_TYPE_PYTHON[slot_type]
        # bool is a subclass of int; reject it if the slot's declared type is integer/number.
        if isinstance(actual, bool) and slot_type in ("integer", "number"):
            deltas.append(
                SlotDelta(
                    name=name,
                    expected_type=slot_type,
                    actual_value=actual,
                    status="type_mismatch",
                )
            )
            continue
        if not isinstance(actual, expected_python):
            deltas.append(
                SlotDelta(
                    name=name,
                    expected_type=slot_type,
                    actual_value=actual,
                    status="type_mismatch",
                )
            )
            continue
        deltas.append(
            SlotDelta(name=name, expected_type=slot_type, actual_value=actual, status="ok")
        )
    return deltas


def canonical_slot_failures(
    slot_specs: dict[str, dict[str, Any]], canonical_text: str
) -> list[SlotDelta]:
    """The slots a would-be canonical fails, i.e. why it would fail a diff against itself.

    One definition for every site that holds the invariant #207 stated -- a
    baseline must pass its own ``structured_slots`` -- because #207 enforced it
    on one writer (``update``) and the other two ways to reach the state, a
    hand-edited YAML and the library ``save_snapshot``, were left unchecked
    while ``validate`` called the result clean (#276). ``diff_slots`` is the
    check ``diff`` applies; ``type_unknown`` is not a failure there either.
    """
    return [d for d in diff_slots(slot_specs, canonical_text) if d.is_failure]


def describe_slot_failures(failing: Sequence[SlotDelta]) -> str:
    """``name: status`` for each failing slot, the wording ``update`` used since #207."""
    return ", ".join(f"{d.name}: {d.status}" for d in failing)


# ----------------------------------------------------------------------
# Semantic-category channel
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class SemanticCategoryScore:
    name: str
    cosine_to_response: float

    def to_dict(self) -> dict[str, Any]:
        # Two-field contract (#51).
        return {
            "name": self.name,
            "cosine_to_response": self.cosine_to_response,
        }


def score_semantic_categories(
    candidate_text: str,
    categories: list[str],
    *,
    embedder: Embedder,
) -> list[SemanticCategoryScore]:
    """Cosine similarity between the candidate response and each category label."""
    # First, ahead of the emptiness check and any embedder call (#192).
    # `ResponseShape` refuses this shape for the snapshot path; this exported
    # function is the other road in, and `"refund"` was scored as r, e, f, u, n, d
    # -- six categories, six embedder calls.
    if isinstance(categories, (str, bytes, bytearray)):
        fix = f"pass [{categories!r}]" if isinstance(categories, str) else "decode it first"
        raise ValueError(
            f"categories must be a list of labels, not a bare {type(categories).__name__}: "
            f"{categories!r} would be scored one character at a time -- {fix}"
        )
    if not categories:
        return []
    response_vec = embedder.embed(candidate_text)
    # The main cosine_score path validates candidate finiteness (#67), but this
    # channel re-embeds the candidate and each category label and calls
    # cosine() too. A BYO embedder returning a NaN/±Inf component here would
    # otherwise yield a `nan` cosine_to_response that leaks into the HTML/JSON/
    # PR-comment output. Raise the same catchable per-row error so the `run`
    # batch records `error` and continues — symmetric with the main path (#69).
    bad = _first_non_finite(response_vec)
    if bad is not None:
        raise NonFiniteEmbeddingError(
            f"candidate embedding from {embedder.model_name!r} has a non-finite "
            f"component at index {bad[0]}: {bad[1]!r} (semantic-category channel). "
            "The embedder returned a corrupt vector; fix the embedder or re-run."
        )
    out: list[SemanticCategoryScore] = []
    for cat in categories:
        cat_vec = embedder.embed(cat)
        bad = _first_non_finite(cat_vec)
        if bad is not None:
            raise NonFiniteEmbeddingError(
                f"embedding for semantic category {cat!r} from {embedder.model_name!r} "
                f"has a non-finite component at index {bad[0]}: {bad[1]!r}. The embedder "
                "returned a corrupt vector; fix the embedder or re-run."
            )
        out.append(
            SemanticCategoryScore(
                name=cat,
                cosine_to_response=_finite_or_raise(
                    cosine(response_vec, cat_vec),
                    model_name=embedder.model_name,
                    where=f"for semantic category {cat!r}",
                ),
            )
        )
    return out


# ----------------------------------------------------------------------
# Public diff entry point
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class DiffResult:
    cosine_score: float  # cosine vs canonical embedding
    semantic_category_scores: list[SemanticCategoryScore]
    slot_deltas: list[SlotDelta]
    verdict: str  # "pass" | "warn" | "fail"
    threshold: float
    embedder_model: str
    snapshot_embedding_model: str
    notes: list[str] = field(default_factory=list)
    # The bottom of the warn band the verdict was decided against (#203);
    # `None` when the run has no warn band.
    warn_floor: float | None = None

    def to_dict(self) -> dict[str, Any]:
        # Eight-field contract (#51) — replaces cli.py `_serialize_diff`'s
        # asdict-based render. Nests `slot_deltas[*].to_dict()` and
        # `semantic_category_scores[*].to_dict()` so the nested shapes
        # are owned by the nested classes' own contracts.
        return {
            "verdict": self.verdict,
            "cosine_score": self.cosine_score,
            "threshold": self.threshold,
            "warn_floor": self.warn_floor,
            "embedder_model": self.embedder_model,
            "snapshot_embedding_model": self.snapshot_embedding_model,
            "slot_deltas": [d.to_dict() for d in self.slot_deltas],
            "semantic_category_scores": [s.to_dict() for s in self.semantic_category_scores],
            "notes": list(self.notes),
        }


class EmbedderModelMismatchError(ValueError):
    """Raised when the diff embedder's model_name doesn't match the snapshot's
    `embedding_model`. Pass `force=True` to override; this is a deliberate
    footgun-prevention guard (D-006)."""


class EmbeddingDimensionMismatchError(ValueError):
    """Raised when the candidate embedding's dimension doesn't match the
    snapshot's stored canonical embedding. The D-006 model-name guard is a
    string compare and is dimension-blind, so a snapshot whose embedding_model
    matches the active embedder but whose stored vector is a different length
    (older embedder build, hand-edited YAML) would otherwise crash `cosine()`
    with a raw ValueError and abort the whole `run` batch mid-iteration."""


class NonFiniteEmbeddingError(ValueError):
    """Raised when a candidate embedding carries a non-finite component.

    The *stored* embedding's finiteness is enforced at schema load
    (`CanonicalResponse.__post_init__`), and the candidate's dimension is
    checked here (`EmbeddingDimensionMismatchError`), but a BYO embedder
    (Cohere / OpenAI / custom, per the `Embedder` Protocol) returning a
    `NaN`/`±Inf` component would otherwise slip through `cosine()` (which
    only guards a zero norm) into a `nan` `cosine_score`. That collapses the
    verdict to a misleading `fail` (`nan >= threshold` is `False`) and leaks
    `nan` into the HTML/JSON/PR-comment output. Raise a catchable error so
    the `run` batch records this row as `error` and continues — the symmetric
    guard to the stored-embedding finiteness check."""


def warn_floor(threshold: float, warn_band: float) -> float:
    """The bottom of the warn band, ``[threshold - warn_band, threshold)``, exactly.

    Both operands are decimals an operator wrote (`--threshold 0.75`,
    `--warn-band 0.18`), and the float subtraction did not compute their
    difference: ``0.75 - 0.18`` is ``0.5700000000000001``, so a cosine of
    exactly 0.57 was `fail`, and the default ``0.85 - 0.05`` is
    ``0.7999999999999999``, one ULP lenient. 48 two-decimal pairs at a
    threshold of 0.70 or more land above the documented floor (#203). The
    difference of the decimals each float stands for, rounded once, is the
    floor the docs describe. Clamped at 0, as the band always was.
    """
    exact = Fraction(repr(threshold)) - Fraction(repr(warn_band))
    return max(0.0, float(exact))


def resolve_effective_threshold(snapshot: Snapshot, threshold: float) -> float:
    """The threshold in force for ``snapshot``: its own ``tolerance``, else the run's.

    One definition (#187). ``diff_response`` applied this, and ``run``'s
    hand-built ``skipped`` / ``error`` rows published ``args.threshold``
    instead -- the run's number beside a note naming the effective one.
    """
    return snapshot.tolerance if snapshot.tolerance is not None else threshold


class WarnBandThresholdError(ValueError):
    """Raised when `warn_band > effective_threshold` (the #35 guard).

    A `warn_band` wider than the effective threshold makes the cosine warn floor
    `max(0.0, effective_threshold - warn_band)` clamp to `0.0`, collapsing the
    fail/warn distinction on the cosine channel — every sub-threshold cosine
    becomes "warn". Raising at the entry site keeps the misconfig fail-loud
    (D-006 "no silent degradation").

    The guard fires against the *effective* threshold, which `snapshot.tolerance`
    can lower below the run-level `warn_band` even when the operator never set
    `--warn-band`. That makes this raise reachable per-snapshot, so — like the
    three sibling guards above — it is a typed `ValueError` subclass the `run`
    loop catches and records as a per-row `error`, rather than a bare `ValueError`
    that escapes the loop and aborts the whole batch (#85, problem 1).

    Whether a low per-snapshot `tolerance` under the *default* `warn_band` should
    raise at all (vs. clamp `warn_band` down to the tolerance) is a separate
    semantics question deferred to a human (#85, problem 2); this class only
    addresses the batch-abort robustness gap and preserves the existing raise."""


def diff_response(
    snapshot: Snapshot,
    candidate_text: str,
    *,
    embedder: Embedder,
    threshold: float = DEFAULT_THRESHOLD,
    warn_band: float = DEFAULT_WARN_BAND,
    force: bool = False,
) -> DiffResult:
    """Compare `candidate_text` against `snapshot`. Returns a structured DiffResult.

    The effective cosine threshold is the snapshot's own ``tolerance`` when
    set (issue #10), falling back to the ``threshold`` kwarg / CLI flag
    otherwise. ``DiffResult.threshold`` carries the *effective* value so
    downstream surfaces (HTML report, PR comments) show the number that
    was actually applied to this row.
    """
    # Check the run `threshold` itself, not only the effective one: when the
    # snapshot carries its own `tolerance`, the override below replaces the run
    # value before the effective-threshold check sees it, so a NaN / negative /
    # >1 `threshold` was accepted silently and printed in the override note
    # ("overrides run threshold nan"). The CLI's `_validate_thresholds` relies on
    # these library-level raises staying loud (#292).
    if not 0.0 < threshold <= 1.0:
        raise ValueError(f"threshold must be in (0, 1]; got {threshold}")
    effective_threshold = resolve_effective_threshold(snapshot, threshold)
    if not 0.0 < effective_threshold <= 1.0:
        raise ValueError(f"threshold must be in (0, 1]; got {effective_threshold}")
    # `warn_band`'s sign checks below are NaN-blind: `NaN < 0` and
    # `NaN > effective_threshold` are both False, so a non-finite warn_band slips
    # past both and reaches the cosine_warn floor `max(0.0, effective_threshold -
    # warn_band)`, where `max(0.0, NaN)` collapses to 0.0 and demotes *every*
    # failing cosine to "warn" — silently disabling the gate, the same fail/warn
    # collapse #35 guards against, reached through a value `>` can't catch. The
    # sibling `threshold` range check above already rejects NaN; close the same
    # hole here, continuing this repo's finiteness sweep (#68/#69/#70).
    if not math.isfinite(warn_band):
        raise ValueError(f"warn_band must be finite; got {warn_band}")
    if warn_band < 0:
        raise ValueError(f"warn_band must be non-negative; got {warn_band}")
    # Upper bound matches the existing `(0, 1]` contract on `effective_threshold`.
    # When `warn_band >= effective_threshold`, the warn floor `max(0.0,
    # effective_threshold - warn_band)` clamps to `0.0` — at `warn_band >
    # effective_threshold` the raw floor is negative, and at the *exact boundary*
    # `warn_band == effective_threshold` it is already `0.0`. Either way the
    # cosine_warn floor becomes `0.0`, so `cosine_score >= 0.0` holds for *every*
    # sub-threshold cosine down to maximum drift (0.0): the fail/warn distinction
    # collapses on the cosine channel and every regression is demoted to "warn",
    # which `run`/`diff` never count as a failure — the gate passes CI green
    # (#105). The floor is only safe when strictly positive, i.e. `warn_band <
    # effective_threshold`, so reject `>=` (not just `>`) at the entry site (#35)
    # so the misconfig fails loud, matching D-006's "no silent degradation"
    # posture and the contract-tightening sweep in llm-eval-harness #40 /
    # llm-cost-optimizer #34 / rag-production-kit #36 / embedding-model-shootout
    # #29 / vector-search-at-scale #27.
    if warn_band >= effective_threshold:
        raise WarnBandThresholdError(
            f"warn_band must be < effective_threshold ({effective_threshold}); got {warn_band}"
        )

    if not force and embedder.model_name != snapshot.canonical.embedding_model:
        # `run` and `diff` relay this text verbatim (row note / `error:` line),
        # where the override is `--force-embedder`, not the keyword -- so the
        # one message names both spellings (#255).
        raise EmbedderModelMismatchError(
            f"snapshot was embedded with {snapshot.canonical.embedding_model!r} but "
            f"the diff embedder reports {embedder.model_name!r}. Re-embed the snapshot "
            "or pass force=True (CLI: --force-embedder) to override."
        )

    notes: list[str] = []
    if snapshot.tolerance is not None and snapshot.tolerance != threshold:
        # The cleanest case of #175's class: the `!=` on the line above has
        # *already established* the two values differ, and rendering both at a
        # fixed three places could then publish "tolerance 0.850 overrides run
        # threshold 0.850" -- an override the sentence describes as doing
        # nothing. The guard proved the difference; the rendering hid it.
        # **Both** operands are configured here, and this is the site that
        # proves the sibling helper's `exact_other`-only signature is a fact
        # about that repo rather than about the class (#181, D-015).
        # `snapshot.tolerance` is YAML and `threshold` is the run parameter;
        # at 0.8500001 / 0.9000001 this note published "tolerance 0.850
        # overrides run threshold 0.900", two numbers nobody set, in the one
        # sentence that tells an operator which of their values won.
        tol_str, thr_str = render_comparison(
            snapshot.tolerance,
            threshold,
            places=COMPARISON_PLACES,
            exact_value=True,
            exact_other=True,
        )
        notes.append(f"per-snapshot tolerance {tol_str} overrides run threshold {thr_str}")
    candidate_vec = embedder.embed(candidate_text)
    # The D-006 model-name guard above is a string compare and dimension-blind.
    # A snapshot whose embedding_model matches the active embedder but whose
    # stored vector is a different length (older build, hand-edited YAML) would
    # otherwise hit cosine()'s raw "length mismatch" ValueError, which escapes
    # the `run` batch loop and aborts every remaining snapshot. Raise a
    # catchable error so the loop records this one row as `error` and continues.
    # The remedy names every argument `update` requires (#257): the bare
    # `update --force` it used to give stopped at argparse, and re-embedding
    # means passing the snapshot's existing text back in.
    if len(candidate_vec) != len(snapshot.canonical.embedding):
        raise EmbeddingDimensionMismatchError(
            f"candidate embedding has {len(candidate_vec)} dims but snapshot "
            f"{snapshot.canonical.embedding_model!r} stored "
            f"{len(snapshot.canonical.embedding)}. Re-embed the snapshot with the "
            "current embedder: prompt-snap update --snapshot <file> --canonical-stdin "
            "--force, with the snapshot's own canonical.text on stdin."
        )
    # The stored embedding's finiteness is enforced at schema load; the
    # candidate comes from a BYO embedder (Protocol) and isn't, so a NaN/±Inf
    # component here would otherwise produce a `nan` cosine_score. Fail loud as
    # a catchable per-row error rather than emit a garbage score (#67).
    bad = _first_non_finite(candidate_vec)
    if bad is not None:
        raise NonFiniteEmbeddingError(
            f"candidate embedding from {embedder.model_name!r} has a non-finite "
            f"component at index {bad[0]}: {bad[1]!r}. The embedder returned a "
            "corrupt vector; fix the embedder or re-run."
        )
    cosine_score = _finite_or_raise(
        cosine(candidate_vec, snapshot.canonical.embedding),
        model_name=embedder.model_name,
        where="for the main cosine_score",
    )

    category_scores = score_semantic_categories(
        candidate_text, snapshot.response_shape.semantic_categories, embedder=embedder
    )
    slot_deltas = diff_slots(snapshot.response_shape.structured_slots, candidate_text)

    cosine_pass = cosine_score >= effective_threshold
    floor = warn_floor(effective_threshold, warn_band)
    cosine_warn = (not cosine_pass) and cosine_score >= floor
    slots_ok = all(not d.is_failure for d in slot_deltas)
    # An empty or whitespace-only candidate against a canonical that has words
    # is a `fail` whatever its cosine (#285): the model returned nothing. #63
    # made `run` diff an empty candidate instead of skipping it, and rested the
    # `fail` on the empty text's `e0` vector (D-016) never matching a real
    # canonical. It does: `e0` is also slot 0, where about 1 in 128 one-word
    # canonicals hash every gram -- "close" scored an empty response at 1.000,
    # passing even at `tolerance: 1.0`. Decided here on the text, not the score,
    # so no embedder (this one or a BYO one) can make nothing look like a match.
    # `str.split()` is the embedder's own "no tokens" test, so "\n" counts too.
    empty_candidate = not candidate_text.split() and bool(snapshot.canonical.text.split())

    if empty_candidate or not slots_ok:
        verdict = "fail"
        if empty_candidate:
            notes.append(
                "candidate is empty or whitespace-only but the canonical is not: "
                "the model returned nothing (#285)"
            )
        for d in slot_deltas:
            if d.is_failure:
                notes.append(f"slot {d.name!r}: {d.status}")
    elif cosine_pass:
        verdict = "pass"
    elif cosine_warn:
        verdict = "warn"
        # Both notes say "below", which is a claim about an ordering, so both
        # render through `render_comparison` (#175). Reached only when
        # `cosine_score < effective_threshold` strictly, so the two values are
        # never equal here.
        _, thr_str = render_comparison(
            cosine_score, effective_threshold, places=COMPARISON_PLACES, exact_other=True
        )
        # "Inside the warn band" is a claim about the floor too (#231): rendered
        # against the threshold alone, a cosine just above the floor printed
        # as `0.659` beside a floor of `0.65930`. Widen against both, and name
        # the floor the way the `fail` note below does.
        score_str = render_classified(
            cosine_score, effective_threshold, places=COMPARISON_PLACES, others=(floor,)
        )
        _, floor_str = render_comparison(
            cosine_score, floor, places=COMPARISON_PLACES, exact_other=True
        )
        notes.append(
            f"cosine {score_str} below threshold {thr_str} but inside warn band "
            f"(at or above warn floor {floor_str})"
        )
    elif warn_band > 0:
        verdict = "fail"
        # Name the boundary the verdict was decided at (#203). The note said
        # only "below threshold", exactly what a `warn` row's note also says,
        # and the floor that separates them appeared nowhere in the output.
        # The score renders against the floor, the boundary it fell below; the
        # floor is below the threshold, so the first ordering holds as printed.
        score_str, floor_str = render_comparison(
            cosine_score, floor, places=COMPARISON_PLACES, exact_other=True
        )
        _, thr_str = render_comparison(
            cosine_score, effective_threshold, places=COMPARISON_PLACES, exact_other=True
        )
        notes.append(
            f"cosine {score_str} below threshold {thr_str} and below warn floor {floor_str}"
        )
    else:
        verdict = "fail"
        score_str, thr_str = render_comparison(
            cosine_score, effective_threshold, places=COMPARISON_PLACES, exact_other=True
        )
        notes.append(f"cosine {score_str} below threshold {thr_str}")

    return DiffResult(
        cosine_score=cosine_score,
        semantic_category_scores=category_scores,
        slot_deltas=slot_deltas,
        verdict=verdict,
        threshold=effective_threshold,
        warn_floor=floor if warn_band > 0 else None,
        embedder_model=embedder.model_name,
        snapshot_embedding_model=snapshot.canonical.embedding_model,
        notes=notes,
    )


def _band(value: float, boundary: float) -> int:
    """Which side of *boundary* *value* falls on: ``-1`` below, ``0`` at, ``1`` above."""
    if value < boundary:
        return -1
    if value > boundary:
        return 1
    return 0


def render_classified(
    value: float, boundary: float, *, places: int, others: Sequence[float] = ()
) -> str:
    """Render one number so a verdict printed beside it cannot contradict it.

    The neighbouring population to :func:`render_comparison`, and the one its
    own arms provably cannot reach: they require a **threshold** to be in the
    string, and `cli._format_text_table` publishes a cosine beside its
    ``verdict`` with no threshold in the table at all (#179).

    At three places against the shipped ``DEFAULT_THRESHOLD = 0.85``, three rows
    of one table read::

        verdict   cosine  snapshot
        -------- -------  ------------------------
        fail      0.850   snapshots/just-below.yml
        pass      0.850   snapshots/exactly-at.yml
        pass      0.850   snapshots/just-above.yml

    One published number, two verdicts, **in a single table** rather than across
    two runs. And the gate is ``>=``, so ``0.850`` beside ``fail`` claims both
    "at or above the threshold" and "did not reach it".

    **The property is on the band, not on two numbers differing.** There is no
    second number in the table to widen against, so the rule is stated one level
    up: *the rendered value, read back as a float, falls on the same side of the
    boundary as the true value does* -- below, at, or above, the boundary being
    its own degenerate band. Three levels rather than two, because a "would the
    verdict flip" check is satisfied by a below-threshold value rendering **at**
    the threshold, which is exactly the string a passing row produces.

    **Per row, against that row's own threshold.** Per-snapshot tolerances mean
    two rows legitimately showing the same cosine with different verdicts is
    *correct*, so a run-level number in the header would be the wrong unit.

    Its own loop rather than ``render_comparison(value, boundary, places=...)[0]``:
    that delegation is wrong on signed zero (``-0.000`` and ``0.000`` are
    different strings for one value, so the pairwise loop stops while
    ``float("-0.000")`` is not below ``0.0``) and on a boundary that does not
    survive a round trip at *places*. Neither is reachable through
    ``_format_text_table`` today -- a cosine lives in ``[-1, 1]`` and the shipped
    threshold is round -- which is the point: a rule stated over the current call
    sites is not the rule it claims to be. Duplicated from
    ``llm-eval-harness``' D-028 rather than shared, for the reason D-012 already
    records for ``render_comparison`` itself.

    ``repr`` is the terminal fallback, as in :func:`render_comparison`: it
    round-trips a double by definition, so it classifies exactly.
    """
    # `others`: further boundaries the same verdict depends on. A `run` row's
    # verdict is decided at the threshold AND, under a warn band, at the warn
    # floor -- widening against the threshold alone printed `warn 0.800` and
    # `fail 0.800` in one table (#203). The rule is unchanged, stated over
    # every boundary: the rendering reads back on the same side of each.
    boundaries = (boundary, *others)
    targets = [_band(value, b) for b in boundaries]
    for width in range(places, max(places, COMPARISON_MAX_PLACES) + 1):
        rendered = f"{value:.{width}f}"
        if [_band(float(rendered), b) for b in boundaries] == targets:
            return rendered
    return repr(value)
