"""Copy bench/dlpbench/generate.py into the notebook cell that embeds it.

The notebook has to work alone on a hosted GPU, without access to this repository.
Run after every change to generate.py; the test suite fails if the two differ.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "bench" / "dlpbench" / "generate.py"
NOTEBOOK = ROOT / "notebooks" / "generation.ipynb"
MAGIC = "%%writefile /tmp/dlpbench-cache/generate.py\n"


def main():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    (cell,) = [c for c in notebook["cells"] if "".join(c["source"]).startswith(MAGIC.rstrip())]
    cell["source"] = (MAGIC + MODULE.read_text(encoding="utf-8")).splitlines(keepends=True)
    text = json.dumps(notebook, ensure_ascii=False, indent=1) + "\n"
    NOTEBOOK.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
