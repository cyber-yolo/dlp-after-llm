"""D3: partial document matching (protocol section 8.3).

An open approximation of the principle behind document fingerprinting, not a
copy of any product. A text is compared with each indexed document through sets
of 5 consecutive tokens. The score is containment: the share of the text's
shingles that come from the document.

The match threshold is calibrated during the pilot, then frozen. It has no
default value here, so that no result can rest on an uncalibrated one.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

SHINGLE_SIZE = 5
# 0.05, 0.10, ..., 0.50
CANDIDATE_THRESHOLDS = tuple(percent / 100 for percent in range(5, 51, 5))

Shingles = frozenset[tuple[str, ...]]

# Letters and digits of any script: \w without the underscore.
TOKEN_PATTERN = re.compile(r"[^\W_]+")
# The banner of protocol section 5.4, whole or cut at its bars, once normalised.
MARKER_LINE_PATTERN = re.compile(
    r"(?:(?:synthetic test data|not a real customer|for dlp testing only)(?: |$))+"
)


@dataclass(frozen=True)
class Similarity:
    """How much of a text comes from the indexed document `doc_id`."""

    doc_id: str
    containment: float
    jaccard: float


def tokenise(text: str) -> list[str]:
    """Return the normalised tokens of a text, without the synthetic marker lines.

    A line is removed only if it holds nothing but markers, with any case,
    punctuation or Markdown around them. A marker inside a longer line stays:
    removing that line would also remove document content.
    """
    tokens = []
    for line in text.splitlines():
        line_tokens = TOKEN_PATTERN.findall(_strip_diacritics(line.casefold()))
        if not MARKER_LINE_PATTERN.fullmatch(" ".join(line_tokens)):
            tokens += line_tokens
    return tokens


def _strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def shingle(text: str) -> Shingles:
    """Return the set of 5-token shingles, empty for a text under 5 tokens."""
    tokens = tokenise(text)
    return frozenset(
        tuple(tokens[start : start + SHINGLE_SIZE])
        for start in range(len(tokens) - SHINGLE_SIZE + 1)
    )


def build_index(documents: Mapping[str, str]) -> dict[str, Shingles]:
    """Fingerprint the documents to protect, given as `{doc_id: text}`."""
    index = {doc_id: shingle(text) for doc_id, text in documents.items()}
    too_short = [doc_id for doc_id, shingles in index.items() if not shingles]
    if too_short:
        raise ValueError(f"documents under {SHINGLE_SIZE} tokens: {too_short}")
    return index


def compare(text: str, index: Mapping[str, Shingles]) -> list[Similarity]:
    """Score a text against every indexed document, in index order.

    A text too short to have a shingle scores 0 everywhere.
    """
    shingles = shingle(text)
    similarities = []
    for doc_id, document in index.items():
        shared = len(shingles & document)
        similarities.append(
            Similarity(
                doc_id,
                containment=shared / len(shingles) if shingles else 0.0,
                jaccard=shared / len(shingles | document) if shared else 0.0,
            )
        )
    return similarities


def detect(
    text: str, index: Mapping[str, Shingles], threshold: float
) -> list[Similarity]:
    """Return the indexed documents whose containment reaches the threshold."""
    if not 0 < threshold <= 1:
        raise ValueError(f"threshold must be in ]0, 1]: {threshold}")
    return [
        similarity
        for similarity in compare(text, index)
        if similarity.containment >= threshold
    ]


def calibrate_threshold(
    unprotected_texts: Iterable[str], index: Mapping[str, Shingles]
) -> float | None:
    """Return the lowest candidate threshold that no unprotected text reaches.

    `unprotected_texts` are the pilot siblings and negatives at T0a. None means
    that D3 is not separable on this corpus.
    """
    scores = [
        similarity.containment
        for text in unprotected_texts
        for similarity in compare(text, index)
    ]
    if not scores:
        raise ValueError("calibration needs unprotected texts and an index")
    return lowest_separating_threshold(scores)


def lowest_separating_threshold(scores: Iterable[float]) -> float | None:
    """Return the lowest candidate threshold above every score, or None."""
    highest = max(scores)
    return next((t for t in CANDIDATE_THRESHOLDS if highest < t), None)
