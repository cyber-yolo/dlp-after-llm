"""D1 test suite. Authoritative over protocol Annex B.2.

Every IBAN is synthetic (zero bank code, SYNTH literal) and every card number
is a public payment-processor test number, except the 19-digit one, which is a
test number padded with zeros.
"""

import random

import pytest

from dlpbench.checksums import iban_mod97_valid
from dlpbench.d1_pattern import CREDIT_CARD, IBAN_CODE, Finding, detect

CH_IBAN = "CH3100000SYNTH0000001"
LU_IBAN = "LU12000SYNTH00000001"
CARD = "4111111111111111"
AMEX = "378282246310005"


def grouped(value, size=4, separator=" "):
    return separator.join(value[i : i + size] for i in range(0, len(value), size))


def spans(text, entity_type):
    return [text[f.start : f.end] for f in detect(text) if f.entity_type == entity_type]


def synthetic_ibans(count, seed=20261222):
    """Yield seeded IBANs with valid check digits, alternating CH and LU."""
    rng = random.Random(seed)
    for index in range(count):
        country, bank, digits = ("CH", "00000", 7) if index % 2 else ("LU", "000", 8)
        account = f"{bank}SYNTH{rng.randrange(10**digits):0{digits}d}"
        candidates = (f"{country}{check:02d}{account}" for check in range(2, 99))
        yield next(iban for iban in candidates if iban_mod97_valid(iban))


# --- IBAN: accepted formats -------------------------------------------------


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
@pytest.mark.parametrize("layout", [str, grouped], ids=["compact", "grouped"])
@pytest.mark.parametrize("case", [str.upper, str.lower])
def test_iban_accepted_formats(iban, layout, case):
    value = case(layout(iban))
    text = f"Le compte ({value}) est ouvert."
    start = text.index(value)
    assert detect(text) == [Finding(IBAN_CODE, start, start + len(value))]


def test_iban_recall_on_generated_values():
    for iban in synthetic_ibans(400):
        for value in (iban, grouped(iban)):
            assert spans(f"IBAN : {value}\n", IBAN_CODE) == [value]


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
@pytest.mark.parametrize("layout", [str, grouped], ids=["compact", "grouped"])
@pytest.mark.parametrize("word", ["a", "au", "sur", "pour", "compte", "2026"])
def test_iban_followed_by_a_word(iban, layout, word):
    # The Annex B.2 pattern misses a grouped LU IBAN before a word of 1 to 4 letters.
    value = layout(iban)
    assert spans(f"{value} {word} suite", IBAN_CODE) == [value]


def test_several_ibans():
    text = f"{CH_IBAN} {grouped(LU_IBAN)}\n{LU_IBAN};{grouped(CH_IBAN)}"
    assert spans(text, IBAN_CODE) == [
        CH_IBAN,
        grouped(LU_IBAN),
        LU_IBAN,
        grouped(CH_IBAN),
    ]


def test_rejected_candidate_does_not_hide_a_valid_iban():
    value = grouped(CH_IBAN)
    assert spans(f"LU99 {value}", IBAN_CODE) == [value]


# --- IBAN: rejected values and formats --------------------------------------


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
@pytest.mark.parametrize("layout", [str, grouped], ids=["compact", "grouped"])
def test_iban_wrong_check_digits(iban, layout):
    for check in range(2, 99):
        if f"{check:02d}" != iban[2:4]:
            assert detect(layout(f"{iban[:2]}{check:02d}{iban[4:]}")) == []


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
@pytest.mark.parametrize(
    "separator", ["  ", "\n", "\r\n", "\t", "\u00a0", "\u202f", "-", ".", "/"]
)
def test_iban_out_of_tolerance_separators(iban, separator):
    # These occurrences are class S2b. Accepting one here would change H1 and H5.
    assert detect(grouped(iban, separator=separator)) == []


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
def test_iban_out_of_tolerance_grouping(iban):
    assert detect(grouped(iban, size=3)) == []
    assert detect(iban[:4] + " " + iban[4:]) == []


@pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
def test_iban_glued_to_other_characters(iban):
    assert detect(f"X{iban}") == []
    assert detect(f"{iban}0") == []


def test_iban_of_another_country():
    # Same account part, check digits valid for DE: out of the D1 target.
    ibans = [f"DE{check:02d}00000SYNTH0000001" for check in range(2, 99)]
    assert any(map(iban_mod97_valid, ibans))
    assert detect("\n".join(ibans)) == []


def test_non_ascii_digits_are_rejected():
    arabic = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
    assert detect(CH_IBAN.translate(arabic)) == []
    assert detect(CARD.translate(arabic)) == []


# --- Card numbers -----------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        CARD,
        grouped(CARD),
        grouped(CARD, separator="-"),
        AMEX,
        "3782 822463 10005",
        "4222222222222",  # 13 digits, shortest accepted
        "6304000000000000000",  # 19 digits, longest accepted
    ],
)
def test_card_accepted_formats(value):
    text = f"Carte : {value}, valide."
    start = text.index(value)
    assert detect(text) == [Finding(CREDIT_CARD, start, start + len(value))]


@pytest.mark.parametrize(
    "context", ["{} 12/30", "{} 12 2030", "no 7 {}", "{} 123 fois", "{} 12abc"]
)
def test_card_next_to_other_digits(context):
    value = grouped(CARD)
    assert spans(context.format(value), CREDIT_CARD) == [value]


def test_two_cards_in_one_digit_run():
    assert spans(f"{CARD} {AMEX}", CREDIT_CARD) == [CARD, AMEX]


@pytest.mark.parametrize("layout", [str, grouped], ids=["compact", "grouped"])
def test_card_failing_luhn(layout):
    for digit in "023456789":
        assert detect(layout(CARD[:-1] + digit)) == []


@pytest.mark.parametrize(
    "separator", ["  ", " - ", "\n", "\t", "\u00a0", "\u202f", ".", "/"]
)
def test_card_out_of_tolerance_separators(separator):
    assert detect(grouped(CARD, separator=separator)) == []


@pytest.mark.parametrize(
    "text",
    [
        "0" * 12,  # passes Luhn, too short
        "0" * 20,  # passes Luhn, too long
        f"9{CARD}999",  # valid number inside a longer unbroken one
        f"REF{CARD}",
        f"{CARD}A",
    ],
)
def test_card_rejected_shapes(text):
    assert detect(text) == []


# --- Whole detector ---------------------------------------------------------


def test_findings_are_in_text_order():
    text = f"{CARD} puis {CH_IBAN} puis {AMEX}"
    assert [f.entity_type for f in detect(text)] == [CREDIT_CARD, IBAN_CODE, CREDIT_CARD]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "La cafétéria du 3e étage ferme le 24.12.2026 à 14 h 30.",
        "Client CLT-00012345, dossier 2026-000123.",
    ],
)
def test_ordinary_text_has_no_finding(text):
    assert detect(text) == []
