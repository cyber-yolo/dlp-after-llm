# Bench

Python package `dlpbench`: corpus loading, transformation through Ollama, failure flags, survival classification, detectors (D1 pattern with checksum, D2 Presidio, D3 shingle containment), compensating controls (C1 to C3) and metrics with a document-level cluster bootstrap.

| Module | Content | State |
| --- | --- | --- |
| `d3_partial_match.py` | D3 partial document matching (protocol section 8.3) | Written; threshold to calibrate during the pilot |
| `checksums.py` | Mod 97 (IBAN) and Luhn (card number) checks | Written |
| `d1_pattern.py` | D1 for CH and LU IBANs and card numbers (protocol section 8.1) | Written; client ID target pending |

Everything else is pending. Install for development with `pip install -e ".[dev]"` from the repository root, then run `python -m pytest -q`.
