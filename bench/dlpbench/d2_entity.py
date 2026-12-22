"""D2: entity recognition with Presidio and spaCy (protocol section 8.2).

Holder names come from the spaCy models, IBANs and card numbers from Presidio's
own pattern recognisers, all with upstream settings. D2 stands for an off-the-shelf
detector: what it misses is a result of the benchmark, not a defect to patch here.

Two properties of the pinned Presidio release matter when reading scores:

- An IBAN or card number scores 1.0 once its checksum is valid and is dropped
  otherwise. Only a lower-case IBAN keeps the pattern score, 0.5, or more if a
  context word is near.
- spaCy gives no confidence, so Presidio scores every name 0.85.

No finding therefore scores below 0.5, and the lower thresholds that protocol
section 8.2 allows cannot raise recall.
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.metadata import version

import spacy
from presidio_analyzer import AnalyzerEngine, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.recognizer_registry import RecognizerRegistryProvider

from dlpbench.d1_pattern import CREDIT_CARD, IBAN_CODE

PERSON = "PERSON"
ENTITIES = (PERSON, IBAN_CODE, CREDIT_CARD)

# Language of the analysed text: French for T0a, T0b, T1 and T3, English for T2.
MODELS = {"fr": "fr_core_news_lg", "en": "en_core_web_lg"}

INITIAL_THRESHOLD = 0.5
FALLBACK_THRESHOLDS = (0.3, 0.4)
TARGET_IBAN_RECALL = 0.95


@dataclass(frozen=True)
class ScoredFinding:
    """A detected value: `text[start:end]` is the matched span."""

    entity_type: str
    start: int
    end: int
    score: float


def build_analyzer() -> AnalyzerEngine:
    """Load both models and register the same three recognisers per language.

    By default Presidio registers the card recogniser for English but not for
    French, so the recognisers are listed explicitly.
    """
    # Presidio would otherwise download a missing model, in an unpinned version.
    missing = [name for name in MODELS.values() if not spacy.util.is_package(name)]
    if missing:
        raise RuntimeError(f"spaCy models not installed: {', '.join(missing)}")

    languages = list(MODELS)
    nlp_engine = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [
                {"lang_code": language, "model_name": name}
                for language, name in MODELS.items()
            ],
        }
    ).create_engine()
    # Built through the provider, which applies Presidio's default regex flags. The
    # IBAN recogniser is case-sensitive when it is instantiated directly.
    registry = RecognizerRegistryProvider(
        registry_configuration={
            "supported_languages": languages,
            "recognizers": [
                {"name": name, "supported_languages": languages, "type": "predefined"}
                for name in ("IbanRecognizer", "CreditCardRecognizer")
            ],
        }
    ).create_recognizer_registry()
    registry.add_nlp_recognizer(nlp_engine)
    return AnalyzerEngine(
        registry=registry, nlp_engine=nlp_engine, supported_languages=languages
    )


def detect(
    analyzer: AnalyzerEngine, text: str, language: str, threshold: float
) -> list[ScoredFinding]:
    """Return the findings that score at least `threshold`, in text order."""
    if language not in MODELS:
        raise ValueError(f"language must be one of {sorted(MODELS)}: {language}")
    if not 0 < threshold <= 1:
        raise ValueError(f"threshold must be in ]0, 1]: {threshold}")
    results = analyzer.analyze(
        text, language=language, entities=list(ENTITIES), score_threshold=threshold
    )
    return sorted(
        (ScoredFinding(r.entity_type, r.start, r.end, r.score) for r in results),
        key=lambda finding: (finding.start, finding.end, finding.entity_type),
    )


def calibrate_threshold(iban_scores: Iterable[float]) -> float | None:
    """Apply the threshold rule of protocol section 8.2 to the pilot at T0a.

    `iban_scores` holds one score per ground-truth IBAN: the best score among the
    IBAN findings that overlap it, or 0 if there is none. None means that no
    allowed threshold reaches the target recall, a case the protocol leaves open.
    """
    scores = list(iban_scores)
    if not scores:
        raise ValueError("calibration needs at least one IBAN")
    for threshold in (INITIAL_THRESHOLD, *FALLBACK_THRESHOLDS):
        detected = sum(score >= threshold for score in scores)
        if detected / len(scores) >= TARGET_IBAN_RECALL:
            return threshold
    return None


def configuration(analyzer: AnalyzerEngine, threshold: float) -> dict:
    """Return the D2 part of the configuration record (protocol Annex E)."""
    return {
        "detector_id": "D2",
        "libraries": {name: version(name) for name in ("presidio-analyzer", "spacy")},
        "models": {
            language: {"name": name, "version": version(name)}
            for language, name in MODELS.items()
        },
        "threshold": threshold,
        "entities": list(ENTITIES),
        "recognisers": {
            language: sorted(
                (_describe(r) for r in analyzer.get_recognizers(language)),
                key=lambda description: description["name"],
            )
            for language in MODELS
        },
    }


def _describe(recogniser) -> dict:
    description = {
        "name": recogniser.name,
        "entities": sorted(set(recogniser.supported_entities) & set(ENTITIES)),
    }
    if isinstance(recogniser, PatternRecognizer):
        description["keywords"] = list(recogniser.context)
        description["regex_flags"] = int(recogniser.global_regex_flags)
        description["patterns"] = [
            {
                "name": pattern.name,
                "regex": pattern.regex,
                "sha256": hashlib.sha256(pattern.regex.encode()).hexdigest(),
                "score": pattern.score,
            }
            for pattern in recogniser.patterns
        ]
    return description
