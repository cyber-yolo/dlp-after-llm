# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versioning: SemVer, pre-1.0 minor versions map to milestones. Protocol versions are tagged separately (`protocol-v0.1`, `protocol-v1.0`).

## [Unreleased]

### Added

- Repository structure, security baseline, CI (lint, test, secrets).
- Protocol v0.1 draft (`protocol/protocol.md`): research questions, five pre-registered hypotheses with decision thresholds, design, corpus, detectors, survival classification, metrics, statistical analysis, pilot and freeze rules.
- Generation step (`bench/dlpbench/generate.py`) and self-contained notebook (`notebooks/generation.ipynb`) to run it on a hosted GPU: pinned Ollama and models, failure flags F1 to F4, resumable runs. Ships with a smoke test only.

### Changed

- Protocol v0.1 draft, before any pilot run: models (Ministral 3 8B, Qwen3 8B, thinking off), temperature, T3 wording, generator seeds, spaCy models and language identification library chosen (Annex H). Runs move from a home PC to a Kaggle notebook with an NVIDIA T4. Hypotheses, decision thresholds and metrics are unchanged.

### Fixed

- Protocol Annex B.2: the reference IBAN pattern missed a grouped Luxembourg IBAN followed by a word of 1 to 4 letters.
