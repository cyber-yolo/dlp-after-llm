# Profile `banking-ch-lu`

Swiss and Luxembourg banking data: IBAN CH and LU, client ID `CLT-########`, holder name; card numbers exploratory only. Source documents in French, tabular extracts and prose client notes.

## Generator

| Item | Value |
| --- | --- |
| Repository | [`banking-dlp-controls-lab`](https://github.com/cyber-yolo/banking-dlp-controls-lab), folder `synthetic-data-generator/` |
| Commit | `1c9d835d36068fc13df3b3d4d49d98546a5181ef` (`dlpgen` 0.6.0) |
| Configuration | `config.bench.yaml` at that commit: seed and sizes of the pilot. Its confirmatory sizes are outdated since protocol v0.1.2 |

## Phases

| Phase | Seed | Sensitive | Negatives | Siblings | State |
| --- | --- | --- | --- | --- | --- |
| PILOT | 1042 | 6 (3 tabular, 3 prose) | 3 (2 N1, 1 N2) | 3 (1 tabular, 2 prose) | Generated, in [`pilot/`](pilot/). Pilot data are never published as results |
| Confirmatory | 7919 | 40 (16 tabular, 24 prose) | 9 (5 N1, 4 N2) | 6 (3 tabular, 3 prose) | Not generated: not before the freeze. These sizes need a new generator configuration, pinned to its own commit |

`pilot/` holds `documents.jsonl`, `instances.jsonl` (111 values) and `manifest.json`, with the SHA-256 of every file. The documents themselves are rebuilt from the generator:

```bash
git clone https://github.com/cyber-yolo/banking-dlp-controls-lab
cd banking-dlp-controls-lab
git checkout 1c9d835d36068fc13df3b3d4d49d98546a5181ef
cd synthetic-data-generator
pip install -r requirements.txt
python -m dlpgen corpus --config config.bench.yaml --phase pilot
python -m dlpgen validate-corpus --corpus output-corpus/pilot
```

The rebuilt `manifest.json` must be identical to the one in `pilot/`.

## Reading the ground truth

- `char_start` and `char_end` count Unicode characters in the decoded file, banner included.
- `kyc_date_of_birth`, `kyc_address` and `kyc_id_document` are descriptive only (protocol section 5.3) and stay out of the metrics.
- `country` and `iban_format` are `null` for N1 documents, which hold no banking value.
