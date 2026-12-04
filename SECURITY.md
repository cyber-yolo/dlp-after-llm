# Security policy

## Scope

This repository contains a research protocol, benchmark code, a synthetic corpus and model outputs generated from it. It must never contain real personal data, banking data, secrets or client documents.

## Reporting

If you find real data, a secret or any content that could identify a real organisation or person:

1. Do **not** open a public issue quoting it.
2. Use GitHub private vulnerability reporting (Security tab > Report a vulnerability).
3. The maintainer will remove the content, rewrite history if needed (`git filter-repo`), rotate anything exposed and document the incident without reproducing the data.

Target response: acknowledgement within 5 working days.

## Preventive controls

| Control | Where |
| --- | --- |
| Secret scanning and push protection | GitHub repository settings |
| gitleaks on every push and PR | `.github/workflows/ci.yml`, `.gitleaks.toml` |
| Synthetic markers on every source document (`SYNTHETIC TEST DATA`, `SYNTH` in IBANs) | Generator in `banking-dlp-controls-lab` |
| PR security and method checklist | `.github/pull_request_template.md` |

## Out of scope

Techniques, prompts or phrasings designed to evade DLP detection are out of scope and will not be accepted, including under a "red team" label. Results are published as class rates and aggregated mechanism categories only.

## Upstream reporting

If a result points to a defect in an open-source component (for example a Presidio recogniser), it is reported upstream no later than publication.
