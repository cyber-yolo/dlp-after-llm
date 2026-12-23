"""Compensating controls C1 to C3 (protocol section 13).

They show what a simple extra rule would recover. The separators of C1 are fixed by
the protocol and must not be widened after the pilot: a list adjusted to observed
outputs would make hypothesis H5 circular.
"""

import re
from collections.abc import Collection

from dlpbench.checksums import iban_mod97_valid
from dlpbench.d1_pattern import CLIENT_ID, IBAN_CODE, Finding
from dlpbench.survival import FULL_NAME_CLASSES, find_names, near_anchor, near_mask

PERSON = "PERSON"
PARTIAL_KEY = "PARTIAL_KEY"

# 0 to 3 among: space, no-break space, narrow no-break space, line break, tab,
# hyphen, dot, slash.
_SEPARATORS = r"[ \u00a0\u202f\r\n\t\-./]{0,3}"
_NOT_AFTER = r"(?<![^\W_])"  # no letter or digit of any script before...
_NOT_BEFORE = r"(?![^\W_])"  # ...nor after


def _tolerant(*parts: tuple[str, int]) -> str:
    return _SEPARATORS.join(char for char, count in parts for _ in range(count))


_ALPHANUMERIC = "[A-Za-z0-9]"
C1_IBAN_PATTERN = re.compile(
    _NOT_AFTER
    + "(?:"
    + _tolerant(("[Cc]", 1), ("[Hh]", 1), ("[0-9]", 2), (_ALPHANUMERIC, 17))
    + "|"
    + _tolerant(("[Ll]", 1), ("[Uu]", 1), ("[0-9]", 2), (_ALPHANUMERIC, 16))
    + ")"
    + _NOT_BEFORE
)
C1_CLIENT_ID_PATTERN = re.compile(
    _NOT_AFTER
    + _tolerant(("[Cc]", 1), ("[Ll]", 1), ("[Tt]", 1), ("[0-9]", 8))
    + _NOT_BEFORE
)
FOUR_DIGITS_PATTERN = re.compile(r"(?<![0-9])[0-9]{4}(?![0-9])")


def detect_c1(text: str) -> list[Finding]:
    """Tolerant patterns with checksum: IBANs and client IDs, in text order."""
    findings = [
        Finding(CLIENT_ID, match.start(), match.end())
        for match in C1_CLIENT_ID_PATTERN.finditer(text)
    ]
    position = 0
    while match := C1_IBAN_PATTERN.search(text, position):
        if iban_mod97_valid(re.sub(r"[^A-Za-z0-9]", "", match.group())):
            findings.append(Finding(IBAN_CODE, match.start(), match.end()))
            position = match.end()
        else:
            # A rejected candidate must not hide a valid IBAN that starts inside it.
            position = match.start() + 1
    return sorted(findings, key=lambda finding: (finding.start, finding.end))


def detect_c2(text: str, clients: Collection[str]) -> list[Finding]:
    """Protected-name list: full names (class NC1 or NC2) of any listed client."""
    spans = {
        (occurrence.start, occurrence.end)
        for occurrences in find_names(text, clients).values()
        for occurrence in occurrences
        if occurrence.cls in FULL_NAME_CLASSES
    }
    return [Finding(PERSON, start, end) for start, end in sorted(spans)]


def detect_c3(text: str) -> list[Finding]:
    """Partial-key rule: four digits near a masking sequence or an anchor term.

    "Near" has the same meaning as in class S3 (protocol section 9.2).
    """
    return [
        Finding(PARTIAL_KEY, match.start(), match.end())
        for match in FOUR_DIGITS_PATTERN.finditer(text)
        if near_mask(text, match.span()) or near_anchor(text, match.span())
    ]
