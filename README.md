# dlp-after-llm

> **Independent lab. Synthetic data only. Representative detectors, not DLP products.** Not affiliated with any bank, financial institution, vendor, employer or client. No result in this repository measures Microsoft Purview, Symantec DLP or any other commercial product. Every identity, account and document is fictitious and marked `SYNTHETIC TEST DATA`.

**Open benchmark of DLP detection resilience after LLM transformations.**

When an employee asks an approved AI assistant to summarise, translate or rewrite a client file, do detectors representative of DLP detection families still see the IBANs, client IDs and client names that come out? This benchmark measures it on a synthetic Swiss and Luxembourg banking corpus, with open-weight models run through Ollama, and separates two questions: does the sensitive value survive the rewrite, and if it does, is it still detected?

## Status

| Item | State |
| --- | --- |
| Protocol | v0.1 draft committed in [`protocol/protocol.md`](protocol/protocol.md), before any pilot run. Frozen as `protocol-v1.0` after the pilot |
| Corpus (`banking-ch-lu`) | PILOT corpus generated with [`banking-dlp-controls-lab`](https://github.com/cyber-yolo/banking-dlp-controls-lab), records in [`corpus/banking-ch-lu/`](corpus/banking-ch-lu/). Confirmatory corpus not generated before the freeze |
| Bench | In progress: generation step (tested with a smoke test only), detectors D1 (patterns), D2 (entity recognition) and D3 (partial document matching), compensating controls, survival classification and metrics (tried on made-up outputs only). Figures not written yet |
| Pilot | NOT RUN. Pilot figures are never published as results |
| Confirmatory campaign | NOT RUN |

## Layout

| Folder | Content |
| --- | --- |
| [`protocol/`](protocol/) | Protocol, hypotheses, metrics, prompt templates; `DEVIATIONS.md` after the freeze |
| [`corpus/`](corpus/) | One folder per sector profile: configuration, manifests, hashes, ground truth |
| [`bench/`](bench/) | Transformation, survival classification, detection and metrics code |
| [`notebooks/`](notebooks/) | Notebook that runs the generation step on a hosted GPU |
| [`results/`](results/) | Timestamped raw outputs, JSONL records, aggregated tables, one folder per run |
| [`analysis/`](analysis/) | Analyses and recommendations |

## Related repositories

- [`banking-dlp-controls-lab`](https://github.com/cyber-yolo/banking-dlp-controls-lab): DLP controls tested against reproducible synthetic files. Source of the synthetic data generator.
- [`banking-grc-controls-lab`](https://github.com/cyber-yolo/banking-grc-controls-lab): control assurance for a fictitious Swiss and Luxembourg bank.

## Licence

Code under MIT, documentation, results and raw outputs under CC BY 4.0. See [`LICENSE`](LICENSE).
