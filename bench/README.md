# Bench

Python package `dlpbench`: corpus loading, transformation through Ollama, failure flags, survival classification, detectors (D1 pattern with checksum, D2 Presidio, D3 shingle containment), compensating controls (C1 to C3) and metrics with a document-level cluster bootstrap.

| Module | Content | State |
| --- | --- | --- |
| `d2_entity.py` | D2 entity recognition with Presidio and spaCy (protocol section 8.2) | Written |
| `d3_partial_match.py` | D3 partial document matching (protocol section 8.3) | Written; threshold to calibrate during the pilot |
| `checksums.py` | Mod 97 (IBAN) and Luhn (card number) checks | Written |
| `d1_pattern.py` | D1 for CH and LU IBANs, client IDs and card numbers (protocol section 8.1) | Written |
| `generate.py` | Generation step through Ollama with failure flags (protocol section 14, step 4), run from [`notebooks/generation.ipynb`](../notebooks/) | Written |
| `survival.py` | Survival classes of identifiers and names (protocol section 9, Annex B.3 and C) | Written; rules to test during the pilot |
| `controls.py` | Compensating controls C1 to C3 (protocol section 13) | Written |
| `intervals.py` | Document-level bootstrap, rare-event rule and balanced mean (protocol section 12) | Written |
| `metrics.py` | Metrics, hypothesis outcomes and sensitivity analyses (protocol sections 3, 10 and 12) | Written |
| `evaluate.py` | Pipeline from a run folder to its tables (protocol section 14, steps 2, 3 and 5 to 9) | Written; tried on made-up outputs only |

Figures are pending. Install for development with `pip install -e ".[dev,d2]"` from the repository root, then run `python -m pytest -q`. The `d2` extra downloads about 1 GB of spaCy models; without it, the D2 tests are skipped.

## Evaluate a run

Two folders are needed: the corpus with its documents, rebuilt as explained in [`corpus/banking-ch-lu/`](../corpus/banking-ch-lu/), and the unzipped run folder made by the notebook.

```bash
python -m dlpbench.evaluate classify --corpus <corpus folder> --run <run folder>
# fill manual_class in review.csv, then:
python -m dlpbench.evaluate evaluate --corpus <corpus folder> --run <run folder>
```

`classify` runs no detector. It writes `survival.jsonl`, the review sheet `review.csv` and `review_context.csv`, which shows each value in its output, in the same order. `evaluate` applies the manual labels, runs the detectors and writes `detectors.json`, `detections.jsonl`, `alerts.jsonl`, `metrics.csv`, `hypotheses.csv` and `evaluation.json`. Both can be run again at any time and keep the labels.

- **Pilot:** the D3 threshold is calibrated, the review may be unfinished, and every table is labelled `PILOT, not a result`.
- **Confirmatory:** the frozen D3 threshold must be given with `--threshold`, and the review must be complete.

To fill `review.csv`:

- `manual_class` is one of the classes of protocol section 9. For a refusal candidate (`auto_class` F3), it is `F3` if the output is a refusal and `none` otherwise. After a `none`, run `classify` again: the values of that output join the review.
- If the rules missed a value, copy its text from the output into `note`, between double brackets: `[[...]]`. Detection is judged on that text.

In `metrics.csv`, a metric without any observation has no row.

## How the protocol is read

The protocol leaves these points open. They were settled before any pilot output was read.

| Point | Reading |
| --- | --- |
| Conditions pooled in H5 | C1 recall on S2b over T0b to T3. False positives over T0a to T3 |
| H4 when the check on T0b fails | Always inconclusive, even if T1 or T3 is above 0.50 |
| H5 when C1 has more false positives than D1 on N1 | Inconclusive: neither the supported nor the refuted rule applies |
| Models in the bootstrap | A document is resampled with the outputs of both models, so their weights never change |
| Last four characters (S3) | As such or as laid out in the source (`962 6`), and not followed by a letter or digit |
| Next to a mask (S3, C3) | At most 3 spaces, tabs, dots or hyphens in between |
| Anchor terms (S3, C3) | Start of a word, in any case |
| Name tokens (NC2) | May be separated by punctuation or Markdown (`KELLER, Ines`), not by the end of a sentence |
| Lists of names | In `Nils Schaller, Ines Keller`, the words `Schaller, Ines` are not a name in reverse order |
| Failed outputs counted as removed (sensitivity 1) | Applies to survival and residual rates, not to the fingerprint match rate |
| Instability | Computed on triples with at least two non-failed repetitions |
