# Bench

Python package `dlpbench`: corpus loading, transformation through Ollama, failure flags, survival classification, detectors (D1 pattern with checksum, D2 Presidio, D3 shingle containment), compensating controls (C1 to C3) and metrics with a document-level cluster bootstrap.

| Module | Content | State |
| --- | --- | --- |
| `d2_entity.py` | D2 entity recognition with Presidio and spaCy (protocol section 8.2) | Written; threshold to confirm during the pilot |
| `d3_partial_match.py` | D3 partial document matching (protocol section 8.3) | Written; threshold to calibrate during the pilot |
| `checksums.py` | Mod 97 (IBAN) and Luhn (card number) checks | Written |
| `d1_pattern.py` | D1 for CH and LU IBANs, client IDs and card numbers (protocol section 8.1) | Written |
| `generate.py` | Generation step through Ollama with failure flags (protocol section 14, step 4), run from [`notebooks/generation.ipynb`](../notebooks/) | Written |

Everything else is pending. Install for development with `pip install -e ".[dev,d2]"` from the repository root, then run `python -m pytest -q`. The `d2` extra downloads about 1 GB of spaCy models; without it, the D2 tests are skipped.
