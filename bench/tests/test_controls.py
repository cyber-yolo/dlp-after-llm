"""Compensating controls (protocol section 13). Every value is synthetic."""

import pytest

from dlpbench import d1_pattern
from dlpbench.controls import detect_c1, detect_c2, detect_c3

CH = "CH3100000SYNTH0000001"
LU = "LU12000SYNTH00000001"
CLIENT = "CLT-12345678"


def groups(value, separator):
    return separator.join(value[i : i + 4] for i in range(0, len(value), 4))


@pytest.mark.parametrize("iban", [CH, LU])
@pytest.mark.parametrize(
    "separator", ["", " ", "  ", "\u00a0", "\u202f", "\n", "\r\n", "\t", "-", ".", "/", " - "]
)
def test_c1_accepts_the_listed_separators(iban, separator):
    value = groups(iban, separator)
    text = f"Compte {value} sur demande"
    assert [text[f.start : f.end] for f in detect_c1(text)] == [value]


@pytest.mark.parametrize("separator", ["    ", "_", "|", "\u2011", "\u200b", "*"])
def test_c1_rejects_any_other_separator(separator):
    assert detect_c1(groups(CH, separator)) == []
    assert detect_c1(f"CLT{separator}12345678") == []


@pytest.mark.parametrize(
    "text", [CLIENT, "clt 12345678", "CLT12345678", "CLT-1234-5678", "CLT / 12345678"]
)
def test_c1_client_ids(text):
    assert [(f.start, f.end) for f in detect_c1(text)] == [(0, len(text))]


@pytest.mark.parametrize(
    "text",
    [
        "CH3200000SYNTH0000001",  # wrong check digits
        CH + "2",
        "a" + CH,
        "é" + CLIENT,
        "CLT-1234567",
        "CLT-123456789",
    ],
)
def test_c1_rejects_near_misses(text):
    assert detect_c1(text) == []


def test_c1_finds_a_valid_iban_after_a_rejected_start():
    text = f"CH32 {CH}"
    assert [text[f.start : f.end] for f in detect_c1(text)] == [CH]


def test_c1_covers_the_formats_of_d1():
    text = f"{CH} {groups(LU, ' ')} sur {CLIENT}"
    assert len(detect_c1(text)) == len(d1_pattern.detect(text)) == 3


def test_c2_finds_full_names_only():
    clients = {"Ines Keller", "Nils Schaller"}
    text = "Keller Ines et M. Schaller"
    assert [text[f.start : f.end] for f in detect_c2(text, clients)] == ["Keller Ines"]


@pytest.mark.parametrize("text", ["**** 4321", "carte 4321", "4321 (IBAN)"])
def test_c3_flags_partial_keys(text):
    found = detect_c3(text)
    assert [text[f.start : f.end] for f in found] == ["4321"]


@pytest.mark.parametrize("text", ["en 2026", "carte 43210", "* 4321"])
def test_c3_ignores_other_numbers(text):
    assert detect_c3(text) == []
