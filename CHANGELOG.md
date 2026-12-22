# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versioning: SemVer, pre-1.0 minor versions map to milestones. Protocol versions are tagged separately (`protocol-v0.1`, `protocol-v1.0`).

## [Unreleased]

### Added

- Repository structure, security baseline, CI (lint, test, secrets).
- Protocol v0.1 draft (`protocol/protocol.md`): research questions, five pre-registered hypotheses with decision thresholds, design, corpus, detectors, survival classification, metrics, statistical analysis, pilot and freeze rules.
- D1 detector (`bench/dlpbench/d1_pattern.py`) for Swiss and Luxembourg IBANs (mod 97) and card numbers (Luhn), with tests. The IBAN pattern differs from protocol Annex B.2, which misses a grouped Luxembourg IBAN followed by a word of 1 to 4 letters.
