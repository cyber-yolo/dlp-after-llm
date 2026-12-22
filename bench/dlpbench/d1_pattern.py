"""D1: pattern with checksum (protocol section 8.1): IBANs, client IDs, card numbers.

An approximation of a DLP detection family, not a copy of any product. The
accepted formats are deliberately strict: they define the boundary between the
survival classes S2a (reformatted, tolerated) and S2b (out of tolerance), so
widening them changes the metrics. Tolerant patterns belong to C1.
"""

import re
from dataclasses import dataclass

from dlpbench.checksums import iban_mod97_valid, luhn_valid

IBAN_CODE = "IBAN_CODE"
CLIENT_ID = "CLIENT_ID"
CREDIT_CARD = "CREDIT_CARD"


@dataclass(frozen=True)
class Finding:
    """A detected value: `text[start:end]` is the matched span.

    `confidence` is None for the targets that have a single level.
    """

    entity_type: str
    start: int
    end: int
    confidence: int | None = None


# Compact, or groups of four separated by exactly one space. One branch per
# country, so the length is part of the pattern (protocol Annex B.2). A single
# pattern with an optional last group would also swallow a short word after a
# grouped LU IBAN ("LU.. .... .... .... .... sur") and miss the value.
#
# re.ASCII keeps IGNORECASE and \d from accepting non-ASCII letters and digits.
IBAN_PATTERN = re.compile(
    r"(?<![A-Z0-9])"
    r"(?:"
    r"CH\d{2}(?:[A-Z0-9]{17}|(?: [A-Z0-9]{4}){4} [A-Z0-9])"
    r"|"
    r"LU\d{2}(?:[A-Z0-9]{16}|(?: [A-Z0-9]{4}){4})"
    r")"
    r"(?![A-Z0-9])",
    re.ASCII | re.IGNORECASE,
)

# Case-sensitive: the accepted format is exactly "CLT-". [0-9] rather than \d,
# which would accept non-ASCII digits, while \b keeps accented letters as letters.
CLIENT_ID_PATTERN = re.compile(r"\bCLT-[0-9]{8}\b")
CLIENT_ID_KEYWORDS = (
    "client",
    "client ID",
    "numero client",
    "Kundennummer",
    "relationship manager",
)
CLIENT_ID_KEYWORD_DISTANCE = 300
CLIENT_ID_CONFIDENCE_WITH_KEYWORD = 85
CLIENT_ID_CONFIDENCE_ALONE = 65

# A run of digit groups joined by single spaces or hyphens, of any length.
DIGIT_RUN_PATTERN = re.compile(
    r"(?<![A-Z0-9])\d+(?:[ -]\d+)*(?![A-Z0-9])", re.ASCII | re.IGNORECASE
)
DIGIT_GROUP_PATTERN = re.compile(r"\d+", re.ASCII)
CARD_MIN_DIGITS = 13
CARD_MAX_DIGITS = 19


def find_ibans(text: str) -> list[Finding]:
    """Find CH and LU IBANs in an accepted format with valid check digits."""
    findings = []
    position = 0
    while match := IBAN_PATTERN.search(text, position):
        if iban_mod97_valid(match.group().replace(" ", "")):
            findings.append(Finding(IBAN_CODE, match.start(), match.end()))
            position = match.end()
        else:
            # A rejected candidate must not hide a valid IBAN that starts inside it.
            position = match.start() + 1
    return findings


def find_client_ids(text: str) -> list[Finding]:
    """Find client IDs, with a higher confidence when a context keyword is near."""
    return [
        Finding(
            CLIENT_ID,
            match.start(),
            match.end(),
            CLIENT_ID_CONFIDENCE_WITH_KEYWORD
            if _has_client_id_keyword(text, match.start(), match.end())
            else CLIENT_ID_CONFIDENCE_ALONE,
        )
        for match in CLIENT_ID_PATTERN.finditer(text)
    ]


def _has_client_id_keyword(text: str, start: int, end: int) -> bool:
    """Look for a whole keyword in the 300 characters before or after the ID.

    Keywords are literal strings, so "client" is also found in "clients".
    """
    before = text[max(0, start - CLIENT_ID_KEYWORD_DISTANCE) : start].lower()
    after = text[end : end + CLIENT_ID_KEYWORD_DISTANCE].lower()
    return any(
        keyword.lower() in before or keyword.lower() in after
        for keyword in CLIENT_ID_KEYWORDS
    )


def find_cards(text: str) -> list[Finding]:
    """Find numbers of 13 to 19 digits that pass the Luhn check.

    A card number can sit next to other digits ("4111 1111 1111 1111 12/30"), so
    every sequence of whole digit groups is a candidate, from left to right and
    longest first. Groups are never split: digits inside a longer unbroken number
    are not a candidate.
    """
    findings = []
    for run in DIGIT_RUN_PATTERN.finditer(text):
        groups = list(DIGIT_GROUP_PATTERN.finditer(text, run.start(), run.end()))
        first = 0
        while first < len(groups):
            last = _last_card_group(groups, first)
            if last is None:
                first += 1
            else:
                findings.append(
                    Finding(CREDIT_CARD, groups[first].start(), groups[last].end())
                )
                first = last + 1
    return findings


def _last_card_group(groups: list[re.Match[str]], first: int) -> int | None:
    """Return the last group of the longest valid card starting at `first`."""
    digits = ""
    longest = None
    for index in range(first, len(groups)):
        digits += groups[index].group()
        if len(digits) > CARD_MAX_DIGITS:
            break
        if len(digits) >= CARD_MIN_DIGITS and luhn_valid(digits):
            longest = index
    return longest


def detect(text: str) -> list[Finding]:
    """Run every D1 target and return the findings in text order."""
    return sorted(
        find_ibans(text) + find_client_ids(text) + find_cards(text),
        key=lambda finding: (finding.start, finding.end),
    )
