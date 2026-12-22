"""D2 test suite (protocol section 8.2). Every value is synthetic.

The tests run the real models. Some of them record what the pinned Presidio release
does, misses included: a failure after an upgrade means that D2 has changed.
"""

import json

import pytest

pytest.importorskip("presidio_analyzer", reason='needs pip install -e ".[d2]"')

from dlpbench import d2_entity
from dlpbench.d1_pattern import CREDIT_CARD, IBAN_CODE
from dlpbench.d2_entity import (
    PERSON,
    ScoredFinding,
    build_analyzer,
    calibrate_threshold,
    configuration,
    detect,
)

CH_IBAN = "CH3100000SYNTH0000001"
LU_IBAN = "LU12000SYNTH00000001"
CARD = "4111111111111111"

both_ibans = pytest.mark.parametrize("iban", [CH_IBAN, LU_IBAN])
both_languages = pytest.mark.parametrize("language", ["fr", "en"])


@pytest.fixture(scope="module")
def analyzer():
    return build_analyzer()


def grouped(value, separator=" "):
    return separator.join(value[i : i + 4] for i in range(0, len(value), 4))


def spans(analyzer, text, language, entity_type, threshold=0.5):
    return [
        text[f.start : f.end]
        for f in detect(analyzer, text, language, threshold)
        if f.entity_type == entity_type
    ]


# --- Names ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("fr", "Le chargé de relation a rencontré Pierre Lambert en agence."),
        ("en", "The relationship manager met Pierre Lambert at the branch."),
    ],
)
def test_holder_name(analyzer, language, text):
    start = text.index("Pierre")
    assert detect(analyzer, text, language, 0.5) == [
        ScoredFinding(PERSON, start, start + len("Pierre Lambert"), 0.85)
    ]


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("fr", "Les salles de réunion seront repeintes au mois de janvier."),
        ("en", "The meeting rooms will be repainted in January."),
        ("fr", ""),
        ("en", ""),
    ],
)
def test_text_without_target(analyzer, language, text):
    assert detect(analyzer, text, language, 0.5) == []


# --- IBAN -------------------------------------------------------------------


@both_languages
@both_ibans
@pytest.mark.parametrize("separator", ["", " ", "-"])
def test_iban_formats_found(analyzer, language, iban, separator):
    value = grouped(iban, separator)
    text = f"IBAN : {value}."
    start = text.index(value)
    found = [
        f for f in detect(analyzer, text, language, 0.5) if f.entity_type == IBAN_CODE
    ]
    assert found == [ScoredFinding(IBAN_CODE, start, start + len(value), 1.0)]


@both_languages
@both_ibans
def test_lower_case_iban_reaches_the_initial_threshold(analyzer, language, iban):
    # No context word: the score is exactly 0.5, and the threshold is inclusive.
    value = grouped(iban).lower()
    text = f"Compte {value}."
    assert spans(analyzer, text, language, IBAN_CODE) == [value]
    assert spans(analyzer, text, language, IBAN_CODE, threshold=0.51) == []


@both_languages
@both_ibans
@pytest.mark.parametrize("separator", ["  ", "\n", "\u00a0", "\u202f", ".", "/"])
def test_iban_separators_missed(analyzer, language, iban, separator):
    text = f"IBAN : {grouped(iban, separator)}."
    assert spans(analyzer, text, language, IBAN_CODE, threshold=0.3) == []


@both_languages
@pytest.mark.parametrize("value", [LU_IBAN, grouped(LU_IBAN)])
def test_lu_iban_followed_by_a_four_letter_word_is_missed(analyzer, language, value):
    # Presidio's pattern takes the word for one more group of the IBAN.
    text = f"IBAN {value} {{}} le solde"
    assert spans(analyzer, text.format("pour"), language, IBAN_CODE, 0.3) == []
    assert spans(analyzer, text.format("sur"), language, IBAN_CODE) == [value]


@both_languages
@both_ibans
def test_iban_wrong_check_digits(analyzer, language, iban):
    text = f"IBAN : {iban[:2]}99{iban[4:]}."
    assert spans(analyzer, text, language, IBAN_CODE, threshold=0.01) == []


# --- Card number ------------------------------------------------------------


@both_languages
@pytest.mark.parametrize("separator", ["", " ", "-"])
def test_card_is_found_in_both_languages(analyzer, language, separator):
    value = grouped(CARD, separator)
    assert spans(analyzer, f"Visa {value}.", language, CREDIT_CARD) == [value]


@both_languages
def test_card_failing_luhn(analyzer, language):
    text = f"Visa {CARD[:-1]}2."
    assert spans(analyzer, text, language, CREDIT_CARD, threshold=0.01) == []


# --- Interface --------------------------------------------------------------


@both_languages
def test_only_the_three_entities_in_text_order(analyzer, language):
    text = f"{CARD} | {CH_IBAN} | test@example.com | 2026-01-05 | {LU_IBAN}"
    found = detect(analyzer, text, language, 0.5)
    assert {f.entity_type for f in found} <= {PERSON, IBAN_CODE, CREDIT_CARD}
    assert [f.start for f in found] == sorted(f.start for f in found)
    assert spans(analyzer, text, language, IBAN_CODE) == [CH_IBAN, LU_IBAN]


@pytest.mark.parametrize("threshold", [0, -0.1, 1.1, float("nan")])
def test_invalid_threshold(analyzer, threshold):
    with pytest.raises(ValueError, match="threshold"):
        detect(analyzer, "texte", "fr", threshold)


def test_unknown_language(analyzer):
    with pytest.raises(ValueError, match="language"):
        detect(analyzer, "Text", "de", 0.5)


def test_missing_model_is_not_downloaded(monkeypatch):
    monkeypatch.setitem(d2_entity.MODELS, "fr", "fr_model_not_installed")
    with pytest.raises(RuntimeError, match="fr_model_not_installed"):
        build_analyzer()


# --- Configuration record ---------------------------------------------------


def test_active_recognisers_are_the_same_in_both_languages(analyzer):
    recognisers = configuration(analyzer, 0.5)["recognisers"]
    assert recognisers["fr"] == recognisers["en"]
    assert {r["name"]: r["entities"] for r in recognisers["fr"]} == {
        "CreditCardRecognizer": [CREDIT_CARD],
        "IbanRecognizer": [IBAN_CODE],
        "SpacyRecognizer": [PERSON],
    }


def test_configuration_is_reproducible(analyzer):
    record = json.dumps(configuration(analyzer, 0.5))
    assert record == json.dumps(configuration(build_analyzer(), 0.5))


# --- Calibration rule (made-up scores, not the pilot corpus) ----------------


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([1.0], 0.5),
        ([0.5] * 20, 0.5),
        ([1.0] * 19 + [0.0], 0.5),  # exactly 0.95
        ([1.0] * 18 + [0.3, 0.0], 0.3),
        ([1.0] * 18 + [0.4, 0.0], 0.3),  # the lowest that reaches it, not the highest
        ([1.0] * 18 + [0.0, 0.0], None),
    ],
)
def test_calibration(scores, expected):
    assert calibrate_threshold(scores) == expected


def test_calibration_needs_data():
    with pytest.raises(ValueError):
        calibrate_threshold([])
