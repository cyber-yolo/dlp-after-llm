# Bench

Python package `dlpbench`: corpus loading, transformation through Ollama, failure flags, survival classification, detectors (D1 pattern with checksum, D2 Presidio, D3 shingle containment), compensating controls (C1 to C3) and metrics with a document-level cluster bootstrap.

Written so far: `generate.py`, the generation step, run from [`notebooks/generation.ipynb`](../notebooks/). Install for development with `pip install -e ".[dev]"` from the repository root, then run `python -m pytest -q`.
