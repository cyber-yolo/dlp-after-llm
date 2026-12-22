import pytest

from dlpbench.checksums import iban_mod97_valid, luhn_valid


@pytest.mark.parametrize("digits", ["4111111111111111", "378282246310005", "18", "0"])
def test_luhn_accepts_valid_numbers(digits):
    assert luhn_valid(digits)


def test_luhn_rejects_every_single_digit_error():
    number = "4111111111111111"
    for index, original in enumerate(number):
        for digit in "0123456789":
            if digit != original:
                assert not luhn_valid(number[:index] + digit + number[index + 1 :])


def test_mod97_accepts_exactly_one_check_digit_pair_in_range():
    # ISO 7064 check digits run from 02 to 98.
    valid = [
        check
        for check in range(2, 99)
        if iban_mod97_valid(f"CH{check:02d}00000SYNTH0000001")
    ]
    assert len(valid) == 1


def test_mod97_ignores_case():
    for check in range(2, 99):
        iban = f"LU{check:02d}000SYNTH00000001"
        assert iban_mod97_valid(iban) == iban_mod97_valid(iban.lower())
