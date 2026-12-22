# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versioning: SemVer, pre-1.0 minor versions map to milestones. Protocol versions are tagged separately (`protocol-v0.1`, `protocol-v1.0`).

## [Unreleased]

### Added

- PILOT corpus of profile `banking-ch-lu`: document records, ground truth and SHA-256 manifest, with the generator pinned to a commit.
- Repository structure, security baseline, CI (lint, test, secrets).
- D3 detector (`bench/dlpbench/d3_partial_match.py`): partial document matching by containment of 5-token shingles, with the threshold calibration rule and tests. The threshold itself is not calibrated yet.
- Protocol v0.1 draft (`protocol/protocol.md`): research questions, five pre-registered hypotheses with decision thresholds, design, corpus, detectors, survival classification, metrics, statistical analysis, pilot and freeze rules.
- D1 detector (`bench/dlpbench/d1_pattern.py`) for Swiss and Luxembourg IBANs (mod 97), client IDs (`CLT-` and 8 digits, confidence 85 or 65) and card numbers (Luhn), with tests. The IBAN pattern is the reference pattern of protocol Annex B.2.
- Generation step (`bench/dlpbench/generate.py`) and self-contained notebook (`notebooks/generation.ipynb`) to run it on a hosted GPU: pinned Ollama and models, failure flags F1 to F4, resumable runs. Ships with a smoke test only.

### Changed

- Protocol v0.1 draft, before any pilot run: models (Ministral 3 8B, Qwen3 8B, thinking off), temperature, T3 wording, generator seeds, spaCy models and language identification library chosen (Annex H). Runs move from a home PC to a Kaggle notebook with an NVIDIA T4. Hypotheses, decision thresholds and metrics are unchanged.
- Protocol, before any pilot run: the synthetic data banner stays in the corpus files but is no longer sent to the models (section 5.4). The dated default system prompt of Ministral is added to the threats to validity.

### Fixed

- Protocol Annex B.2: the reference IBAN pattern missed a grouped Luxembourg IBAN followed by a word of 1 to 4 letters.
