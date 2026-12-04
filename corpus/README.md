# Corpus

One folder per sector profile. v0.1 has one profile, `banking-ch-lu`; `horlogerie` is planned for v0.2.

Each profile holds the generator configuration (generator commit, seed, sizes) and, per phase, `documents.jsonl`, `instances.jsonl` and a SHA-256 manifest. All data is synthetic and produced by `dlpgen` from [`banking-dlp-controls-lab`](https://github.com/cyber-yolo/banking-dlp-controls-lab), pinned to a commit.
