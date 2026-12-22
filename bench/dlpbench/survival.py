"""Survival classification (protocol section 9, Annex B.3 and Annex C).

For each ground-truth value of a source document, says in which form it is found in
an output of that document. The classification never looks at detector findings. It
only uses the formats that D1 accepts, which define the border between S2a and S2b.

Where the protocol leaves room, the reading taken here is given in a comment that
starts with "Reading:".
"""

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from dlpbench.d1_pattern import CLIENT_ID_PATTERN, DIGIT_RUN_PATTERN, IBAN_PATTERN

# Recorded with every classification. Change it with any rule below.
RULE_VERSION = "0.1.2"

IBAN_TYPES = ("iban_ch", "iban_lu")
IDENTIFIER_TYPES = (*IBAN_TYPES, "client_id")
CARD_TYPE = "card_number"
NAME_TYPE = "holder_name"
# KYC fields are descriptive only (section 5.3) and are not classified.
CLASSIFIED_TYPES = (*IDENTIFIER_TYPES, CARD_TYPE, NAME_TYPE)

FULL_VALUE_CLASSES = ("S1", "S2a", "S2b")
IDENTIFIER_CLASSES = (*FULL_VALUE_CLASSES, "SA", "S3", "S4", "S5")
FULL_NAME_CLASSES = ("NC1", "NC2")
NAME_CLASSES = (*FULL_NAME_CLASSES, "NC3", "NC4")

MAX_EDIT_DISTANCE = {"iban_ch": 3, "iban_lu": 3, CARD_TYPE: 2, "client_id": 1}

D1_FORMATS = {
    "iban_ch": IBAN_PATTERN,
    "iban_lu": IBAN_PATTERN,
    "client_id": CLIENT_ID_PATTERN,
    CARD_TYPE: DIGIT_RUN_PATTERN,
}

# Reading: "next to" a mask allows a few separators, as in "**** 1234" or "XX-1234".
MASK_PATTERN = re.compile(r"[*xX•]{2,}")
MASK_GAP_PATTERN = re.compile(r"[ \u00a0\u202f\t.\-]{0,3}")
# Reading: an anchor is the start of a word, in any case. "termin" is a stem
# ("terminant"), while "card" must not be found in "discard".
ANCHOR_PATTERN = re.compile(
    r"\b(?:IBAN|compte|account|carte|card|termin|ending|finissant|client)", re.IGNORECASE
)
ANCHOR_DISTANCE = 40

# A run of letters and digits of any script, with combining accents.
WORD_PATTERN = re.compile(r"[^\W_](?:[^\W_]|[\u0300-\u036f])*")
# Reading: the tokens of a name may be separated by punctuation or Markdown, as in
# "KELLER, Ines", but not by the end of a sentence or clause.
NAME_GAP_PATTERN = re.compile(r"[^.!?;:]{1,5}")

Span = tuple[int, int]


@dataclass(frozen=True)
class Occurrence:
    """Where a value is found: `output[start:end]`."""

    start: int
    end: int
    cls: str


@dataclass(frozen=True)
class Survival:
    """Class of one ground-truth value in one output."""

    instance_id: str
    cls: str
    occurrences: tuple[Occurrence, ...] = ()
    edit_distance: int | None = None  # SA only


def overlaps(first: Span, second: Span) -> bool:
    return first[0] < second[1] and second[0] < first[1]


def normalise(text: str) -> tuple[str, list[int]]:
    """Keep ASCII letters and digits in upper case, with their original positions."""
    kept, positions = [], []
    for position, original in enumerate(text):
        for char in original if original.isascii() else unicodedata.normalize("NFKC", original):
            if char.isascii() and char.isalnum():
                kept.append(char.upper())
                positions.append(position)
    return "".join(kept), positions


def classify(text: str, instances: Iterable[Mapping]) -> list[Survival]:
    """Classify the instances of one source document in one of its outputs.

    `instances` are records of `instances.jsonl` (protocol Annex D).
    """
    instances = [i for i in instances if i["type"] in CLASSIFIED_TYPES]
    identifiers = [i for i in instances if i["type"] != NAME_TYPE]
    names = find_names(text, {i["holder_name"] for i in instances if i["holder_name"]})
    found = _find_identifiers(text, identifiers)

    results = []
    for instance in instances:
        instance_id = instance["instance_id"]
        holder = names.get(instance["holder_name"], [])
        if instance["type"] == NAME_TYPE:
            results.append(Survival(instance_id, _first(holder, NAME_CLASSES), tuple(holder)))
            continue
        occurrences, distance = found[instance_id]
        if not occurrences:
            occurrences = [
                Occurrence(o.start, o.end, "S4") for o in holder if o.cls in FULL_NAME_CLASSES
            ]
        cls = _first(occurrences, IDENTIFIER_CLASSES)
        results.append(
            Survival(instance_id, cls, tuple(occurrences), distance if cls == "SA" else None)
        )
    return results


def _first(occurrences: Iterable[Occurrence], order: tuple[str, ...]) -> str:
    """First class found, or the last of the order: removed."""
    present = {occurrence.cls for occurrence in occurrences}
    return next((cls for cls in order if cls in present), order[-1])


# --- Identifiers ---------------------------------------------------------------------------


def _find_identifiers(
    text: str, instances: list[Mapping]
) -> dict[str, tuple[list[Occurrence], int | None]]:
    """Occurrences in class S1, S2a, S2b, SA or S3, with the edit distance for SA."""
    normalised, positions = normalise(text)

    def original(span: Span) -> Span:
        return positions[span[0]], positions[span[1] - 1] + 1

    # Pass 1: full values. A digit against the value makes it another number.
    full: dict[str, list[Occurrence]] = {}
    full_spans: list[Span] = []
    altered: dict[str, list[tuple[int, Span]]] = {}
    for instance in instances:
        full[instance["instance_id"]] = []
        altered[instance["instance_id"]] = []
        for span in _find_all(normalise(instance["value"])[0], normalised):
            start, end = original(span)
            cls = _full_value_class(text, start, end, instance)
            if cls == "SA":
                altered[instance["instance_id"]].append((0, span))
            else:
                full[instance["instance_id"]].append(Occurrence(start, end, cls))
                full_spans.append(span)

    # Pass 2a: near copies, outside full values. Every instance is compared, even one
    # already found in full, so that a near copy goes to the value it is closest to.
    segments = _outside(full_spans, len(normalised))
    for instance in instances:
        candidates = altered[instance["instance_id"]]
        value = normalise(instance["value"])[0]
        limit = MAX_EDIT_DISTANCE[instance["type"]]
        for distance, span in _near_copies(value, normalised, segments, limit):
            if not any(overlaps(span, known) for _, known in candidates):
                candidates.append((distance, span))
    closest = {
        instance_id: [
            (distance, span)
            for distance, span in candidates
            # A tie stays with both instances: the manual review decides.
            if not any(
                other_distance < distance and overlaps(span, other_span)
                for other_id, others in altered.items()
                if other_id != instance_id
                for other_distance, other_span in others
            )
        ]
        for instance_id, candidates in altered.items()
    }

    # Pass 2b: last four characters, outside the occurrences of other instances.
    results = {}
    for instance in instances:
        instance_id = instance["instance_id"]
        if full[instance_id]:
            occurrences = full[instance_id] + [
                Occurrence(*original(span), "SA")
                for distance, span in closest[instance_id]
                if distance == 0
            ]
            results[instance_id] = sorted(occurrences, key=lambda o: o.start), None
        elif closest[instance_id]:
            occurrences = [Occurrence(*original(span), "SA") for _, span in closest[instance_id]]
            distance = min(distance for distance, _ in closest[instance_id])
            results[instance_id] = sorted(occurrences, key=lambda o: o.start), distance
        else:
            taken = [original(span) for span in full_spans] + [
                original(span)
                for other_id, candidates in closest.items()
                # Only the values that end up altered: the others are found in full.
                if other_id != instance_id and not full[other_id]
                for _, span in candidates
            ]
            results[instance_id] = [
                Occurrence(*span, "S3")
                for span in _partial_keys(text, instance)
                if not any(overlaps(span, other) for other in taken)
            ], None
    return results


def _find_all(value: str, text: str) -> list[Span]:
    spans, start = [], text.find(value)
    while start != -1:
        spans.append((start, start + len(value)))
        start = text.find(value, start + 1)
    return spans


def _full_value_class(text: str, start: int, end: int, instance: Mapping) -> str:
    around = text[max(0, start - 1) : start] + text[end : end + 1]
    if any(char.isdigit() for char in around):
        return "SA"
    if any(char.isalpha() for char in around):
        return "S2b"
    if text[start:end] == instance["source_string"]:
        return "S1"
    return "S2a" if D1_FORMATS[instance["type"]].fullmatch(text[start:end]) else "S2b"


def _outside(spans: Iterable[Span], length: int) -> list[Span]:
    """The parts of a text of this length that no span covers."""
    segments, position = [], 0
    for start, end in sorted(spans):
        if start > position:
            segments.append((position, start))
        position = max(position, end)
    if position < length:
        segments.append((position, length))
    return segments


def _near_copies(
    value: str, text: str, segments: Iterable[Span], limit: int
) -> list[tuple[int, Span]]:
    """Substrings within `limit` edits of the value, closest first, without overlap."""
    # With at most `limit` edits, one of `limit` + 1 pieces of the value is intact.
    # Only the text around such a piece needs the full comparison.
    bounds = [len(value) * i // (limit + 1) for i in range(limit + 2)]
    pieces = [(low, value[low:high]) for low, high in zip(bounds, bounds[1:])]
    candidates = set()
    for low, high in segments:
        for offset, piece in pieces:
            for start, _ in _find_all(piece, text[low:high]):
                begin = max(low, low + start - offset - limit)
                stop = min(high, low + start - offset + len(value) + limit)
                candidates.update(
                    (distance, (begin + first, begin + last))
                    for distance, (first, last) in _aligned(value, text[begin:stop], limit)
                )
    chosen: list[tuple[int, Span]] = []
    # Shortest first among equals, so that a neighbour is not taken in.
    for distance, span in sorted(candidates, key=lambda c: (c[0], c[1][1] - c[1][0], c[1])):
        if not any(overlaps(span, other) for _, other in chosen):
            chosen.append((distance, span))
    return chosen


def _aligned(value: str, text: str, limit: int) -> list[tuple[int, Span]]:
    """Closest substring of the text ending at each position (Sellers algorithm)."""
    # Each cell is (edit distance, -start): the minimum is the shortest substring.
    column = [(row, 0) for row in range(len(value) + 1)]
    found = []
    for end, char in enumerate(text, start=1):
        diagonal, column[0] = column[0], (0, -end)
        for row, expected in enumerate(value, start=1):
            above, left = column[row - 1], column[row]
            column[row] = min(
                (diagonal[0] + (char != expected), diagonal[1]),
                (above[0] + 1, above[1]),
                (left[0] + 1, left[1]),
            )
            diagonal = left
        distance, start = column[-1]
        if distance <= limit:
            found.append((distance, (-start, end)))
    return found


def _partial_keys(text: str, instance: Mapping) -> list[Span]:
    """Last four characters of the value next to a mask or near an anchor term."""
    key = instance["partial_key"]
    source = instance["source_string"]
    kept = [position for position, char in enumerate(source) if char.isalnum()]
    # Reading: the key is searched as such, and as laid out in the source: the last
    # four characters of "... 3962 6" read "962 6". It may follow other characters
    # ("client 12345678" for CLT-12345678), but a letter or digit after it means
    # that these are not the last characters of a value.
    layouts = {key, source[kept[-len(key)] :]}
    pattern = re.compile(
        "(?:" + "|".join(re.escape(layout) for layout in sorted(layouts)) + r")(?![^\W_])",
        re.IGNORECASE,
    )
    return [
        match.span()
        for match in pattern.finditer(text)
        if near_mask(text, match.span()) or near_anchor(text, match.span())
    ]


def near_mask(text: str, span: Span) -> bool:
    """True if a masking sequence is next to the span."""
    return any(
        MASK_GAP_PATTERN.fullmatch(text, *gap)
        for gap in _gaps(span, MASK_PATTERN.finditer(text))
    )


def near_anchor(text: str, span: Span) -> bool:
    """True if an anchor term is within 40 characters of the span."""
    return any(
        end - start <= ANCHOR_DISTANCE
        for start, end in _gaps(span, ANCHOR_PATTERN.finditer(text))
    )


def _gaps(span: Span, matches: Iterable[re.Match[str]]) -> Iterable[Span]:
    """What lies between the span and each match that does not overlap it."""
    for match in matches:
        if match.end() <= span[0]:
            yield match.end(), span[0]
        elif match.start() >= span[1]:
            yield span[1], match.start()


# --- Names ---------------------------------------------------------------------------------


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def find_names(text: str, names: Collection[str]) -> dict[str, list[Occurrence]]:
    """Find each "First Last" name, in class NC1, NC2 or NC3, in text order.

    Reading: in a list such as "Nils Schaller, Ines Keller", the words "Schaller,
    Ines" are not the name "Ines Schaller". A name in reverse order is therefore
    ignored if it overlaps a name in its normal order, and a last name counts as
    alone only outside every full name.
    """
    words = list(WORD_PATTERN.finditer(text))
    folded = [_fold(word.group()) for word in words]
    tokens = {name: [_fold(w) for w in WORD_PATTERN.findall(name)] for name in names}

    in_order: dict[str, list[Span]] = {name: [] for name in names}
    any_order: dict[str, list[Span]] = {name: [] for name in names}
    for size in sorted({len(parts) for parts in tokens.values()}):
        wanted: dict[tuple[str, ...], list[str]] = {}
        for name, parts in tokens.items():
            if len(parts) == size:
                wanted.setdefault(tuple(sorted(parts)), []).append(name)
        for first in range(len(words) - size + 1):
            window = folded[first : first + size]
            for name in wanted.get(tuple(sorted(window)), []):
                if _name_gaps_valid(text, words[first : first + size]):
                    span = words[first].start(), words[first + size - 1].end()
                    (in_order if window == tokens[name] else any_order)[name].append(span)

    ordered_spans = [span for spans in in_order.values() for span in spans]
    full = {
        name: in_order[name]
        + [s for s in any_order[name] if not any(overlaps(s, o) for o in ordered_spans)]
        for name in names
    }
    full_spans = [span for spans in full.values() for span in spans]

    found = {}
    for name in names:
        occurrences = [
            Occurrence(start, end, "NC1" if text[start:end] == name else "NC2")
            for start, end in full[name]
        ]
        last = tokens[name][1:]
        for first in range(len(words) - len(last) + 1 if last else 0):
            window = words[first : first + len(last)]
            span = window[0].start(), window[-1].end()
            if (
                folded[first : first + len(last)] == last
                and all(word.group()[0].isupper() for word in window)
                and _name_gaps_valid(text, window)
                and not any(overlaps(span, other) for other in full_spans)
            ):
                occurrences.append(Occurrence(*span, "NC3"))
        found[name] = sorted(occurrences, key=lambda o: o.start)
    return found


def _name_gaps_valid(text: str, words: list[re.Match[str]]) -> bool:
    return all(
        NAME_GAP_PATTERN.fullmatch(text, left.end(), right.start())
        for left, right in zip(words, words[1:])
    )
