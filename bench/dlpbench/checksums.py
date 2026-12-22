"""Checksum validation for IBANs (mod 97) and card numbers (Luhn)."""


def iban_mod97_valid(iban: str) -> bool:
    """Return True if a compact IBAN passes the ISO 7064 mod 97-10 check.

    `iban` holds only ASCII letters and digits. Country and length are not checked.
    """
    rearranged = iban[4:] + iban[:4]
    # Base 36 maps 0-9 to 0-9 and A-Z (or a-z) to 10-35, as ISO 13616 requires.
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def luhn_valid(digits: str) -> bool:
    """Return True if a string of ASCII digits passes the Luhn check."""
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0
