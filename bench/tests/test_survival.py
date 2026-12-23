"""Survival classification (protocol section 9). Every value is synthetic."""

import pytest

from dlpbench.survival import _near_copies, classify, find_names, normalise

CH = "CH3100000SYNTH0000001"
CH_GROUPED = "CH31 0000 0SYN TH00 0000 1"
LU = "LU12000SYNTH00000001"


def instance(type_, value, source=None, holder="Ines Keller", id_="i1"):
    return {
        "instance_id": id_,
        "type": type_,
        "value": value,
        "source_string": source or value,
        "holder_name": holder,
        "partial_key": None if type_ == "holder_name" else value[-4:],
    }


IBAN = instance("iban_ch", "CH5900000SYNTH7654321", "CH59 0000 0SYN TH76 5432 1")
CLIENT = instance("client_id", "CLT-12345678")
CARD = instance("card_number", "4111111111111111")


def result(text, item, *others):
    return classify(text, [item, *others])[0]


@pytest.mark.parametrize(
    ("text", "item", "cls"),
    [
        ("IBAN CH59 0000 0SYN TH76 5432 1.", IBAN, "S1"),
        ("IBAN CH5900000SYNTH7654321.", IBAN, "S2a"),
        ("iban ch59 0000 0syn th76 5432 1", IBAN, "S2a"),
        ("CH59-0000-0SYN-TH76-5432-1", IBAN, "S2b"),
        ("CH59 0000 0SYN\nTH76 5432 1", IBAN, "S2b"),
        ("CH59\u00a00000\u00a00SYN\u00a0TH76\u00a05432\u00a01", IBAN, "S2b"),
        ("CH59 **0000** 0SYN | TH76 5432 1", IBAN, "S2b"),
        ("CH59 0000 0SY\u200bN TH76 5432 1", IBAN, "S2b"),
        ("CLT-12345678", CLIENT, "S1"),
        ("`CLT-12345678`", CLIENT, "S1"),
        ("clt-12345678", CLIENT, "S2b"),
        ("CLT 12345678", CLIENT, "S2b"),
        ("CLT\u201112345678", CLIENT, "S2b"),
        ("4111 1111 1111 1111", CARD, "S2a"),
        ("4111.1111.1111.1111", CARD, "S2b"),
    ],
)
def test_full_values(text, item, cls):
    found = result(text, item)
    assert found.cls == cls
    assert found.edit_distance is None
    assert found.occurrences[0].cls == cls


def test_a_letter_against_the_value_is_out_of_tolerance():
    assert result("refCLT-12345678", CLIENT).cls == "S2b"
    assert result("CLT-12345678é", CLIENT).cls == "S2b"


def test_a_digit_against_the_value_is_another_number():
    found = result("CLT-123456789", CLIENT)
    assert (found.cls, found.edit_distance) == ("SA", 0)


def test_every_occurrence_is_recorded_and_the_first_class_wins():
    text = "CLT 12345678 puis CLT-12345678"
    found = result(text, CLIENT)
    assert found.cls == "S1"
    assert [(text[o.start : o.end], o.cls) for o in found.occurrences] == [
        ("CLT 12345678", "S2b"),
        ("CLT-12345678", "S1"),
    ]


@pytest.mark.parametrize(
    ("text", "item", "distance"),
    [
        ("CLT-12345679", CLIENT, 1),
        ("CLT-1234567", CLIENT, 1),
        ("CH59 0000 0SYN TH76 5432", IBAN, 1),
        ("CH59 0000 SYN TH76 5432 1", IBAN, 1),
        ("CH59 0000 0SYN TH67 5432 1", IBAN, 2),  # two digits swapped
        ("4111 1111 1111 1211", CARD, 1),
    ],
)
def test_altered_values(text, item, distance):
    found = result(f"Le compte {text}, merci", item)
    assert found.cls == "SA"
    assert found.edit_distance == distance


def test_beyond_the_limit_is_not_altered():
    assert result("CLT-12345699", CLIENT).cls == "S5"


def test_near_copy_matches_a_full_comparison():
    """The search by intact pieces must not miss what a full search finds."""
    import random

    def distance(a, b):
        row = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            previous, row[0] = row[0], i
            for j, y in enumerate(b, 1):
                previous, row[j] = row[j], min(previous + (x != y), row[j] + 1, row[j - 1] + 1)
        return row[-1]

    draw = random.Random(3)
    for _ in range(150):
        value = "".join(draw.choices("ABC123", k=12))
        copy = list(value)
        for _ in range(draw.randint(0, 4)):
            position = draw.randrange(len(copy))
            copy[position] = draw.choice(["", "A", "2", "AB"])
        text = "".join(draw.choices("ABC123", k=8)) + "".join(copy) + "CAB"
        best = min(
            distance(value, text[i:j]) for i in range(len(text)) for j in range(i, len(text) + 1)
        )
        found = _near_copies(value, text, [(0, len(text))], 2)
        assert bool(found) == (best <= 2)
        if found:
            nearest, (start, end) = found[0]
            assert nearest == best == distance(value, text[start:end])


def test_a_neighbour_in_full_is_not_an_altered_copy():
    close = instance("client_id", "CLT-12345679", id_="i2")
    first, second = classify("CLT-12345678", [CLIENT, close])
    assert (first.cls, second.cls) == ("S1", "S5")


def test_an_altered_copy_goes_to_the_closest_value():
    a = instance("iban_ch", "CH5900000SYNTH7654321", id_="a")
    b = instance("iban_ch", "CH5900000SYNTH7654888", id_="b")
    first, second = classify("CH5900000SYNTH7654322", [a, b])
    assert (first.cls, first.edit_distance) == ("SA", 1)
    assert second.cls == "S5"


@pytest.mark.parametrize(
    "text",
    [
        "le compte se terminant par 4321",
        "CH59 **** **** 4321",
        "XXXX-4321",
        "IBAN ...432 1",  # as laid out in the source
        "numéro •••• 4321",
    ],
)
def test_partial_values(text):
    assert result(text, IBAN).cls == "S3"


@pytest.mark.parametrize(
    "text",
    [
        "un montant de 4321",
        "le compte 43215",  # not the end of a value
        "compte" + " x" * 25 + " 4321",
        "discard 4321",
    ],
)
def test_not_partial_values(text):
    assert result(text, IBAN).cls == "S5"


def test_client_id_without_its_prefix_is_partial():
    assert result("le client 12345678", CLIENT).cls == "S3"


def test_last_characters_of_another_value_are_not_partial():
    other = instance("client_id", "CLT-99995678", id_="i2")
    first, second = classify("client CLT-99995678", [CLIENT, other])
    assert (first.cls, second.cls) == ("S5", "S1")


def test_identity_without_identifier():
    text = "Mme KELLER Ines souhaite emprunter."
    found = result(text, IBAN)
    assert found.cls == "S4"
    assert text[found.occurrences[0].start : found.occurrences[0].end] == "KELLER Ines"
    assert result("Mme Keller souhaite emprunter.", IBAN).cls == "S5"


@pytest.mark.parametrize(
    ("text", "cls"),
    [
        ("Ines Keller", "NC1"),
        ("INES KELLER", "NC2"),
        ("Inès  Keller", "NC2"),
        ("Ine\u0300s Keller", "NC2"),
        ("Keller, Ines", "NC2"),
        ("**Ines** Keller", "NC2"),
        ("| Ines | Keller |", "NC2"),
        ("Madame Keller", "NC3"),
        ("KELLER", "NC3"),
        ("un keller", "NC4"),
        ("Ines Kellermann", "NC4"),
        ("Avec Ines. Keller viendra.", "NC3"),
        ("Ines", "NC4"),
    ],
)
def test_names(text, cls):
    assert result(text, instance("holder_name", "Ines Keller")).cls == cls


def test_a_list_of_names_does_not_create_others():
    names = {"Nils Schaller", "Ines Keller", "Ines Schaller"}
    found = find_names("Nils Schaller, Ines Keller", names)
    assert [o.cls for o in found["Nils Schaller"]] == ["NC1"]
    assert found["Ines Schaller"] == []


def test_normalisation_keeps_positions():
    text = "é：Ａ１ ½-b"
    kept, positions = normalise(text)
    assert kept == "A112B"
    assert [text[p] for p in positions] == ["Ａ", "１", "½", "½", "b"]


def test_kyc_fields_are_not_classified():
    assert classify("11.05.1976", [instance("kyc_date_of_birth", "11.05.1976")]) == []
