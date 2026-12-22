"""D1: pattern with checksum (protocol section 8.1), for IBANs and card numbers.

An approximation of a DLP detection family, not a copy of any product. The
accepted formats are deliberately strict: they define the boundary between the
survival classes S2a (reformatted, tolerated) and S2b (out of tolerance), so
widening them changes the metrics. Tolerant patterns belong to C1.

The client ID target of D1 is not implemented yet.
"""

import re
from dataclasses import dataclass

from dlpbench.checksums import iban_mod97_valid, luhn_valid

IBAN_CODE = "IBAN_CODE"
CREDIT_CARD = "CREDIT_CARD"


@dataclass(frozen=True)
class Finding:
    """A detected value: `text[start:end]` is the matched span."""

    entity_type: str
    start: int
    end: int


# Compact, or groups of four separated by exactly one space. One branch per
# country, so the length is part of the pattern. The single pattern of Annex B.2
# has an optional last group that also swallows a short word after a grouped LU
# IBAN ("LU.. .... .... .... .... sur"), and the length check then rejects it.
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
    """Run every implemented D1 target and return the findings in text order."""
    return sorted(
        find_ibans(text) + find_cards(text),
        key=lambda finding: (finding.start, finding.end),
    )
