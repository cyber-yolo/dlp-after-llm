# Notebooks

`generation.ipynb` runs the generation step of the protocol (section 14, step 4) on a hosted GPU, from a browser. It is self-contained: it does not need access to this repository.

It installs a pinned Ollama (version and SHA-256 checked), pulls the two models (digest checked), runs conditions T0b to T3, flags failures F1 to F4 and marker commentary, and writes `generations.jsonl` in the format of protocol Annex D.

As delivered it runs a **smoke test** on two tiny made-up documents (16 generations). It is not the pilot, and its outputs are not results.

## Run it on Kaggle

1. Create an account under a pseudonym and verify the phone number, which Kaggle requires for GPU and internet access.
2. **Create > New Notebook**, then **File > Import Notebook** and choose `generation.ipynb`.
3. In the right-hand panel: Accelerator `GPU T4 x2`, Internet on, Persistence `Files only`. Keep the notebook private.
4. **Run All**. The last cell must follow `RUN COMPLETE`.
5. Download the ZIP file from the **Output** section.

If the session stops, open the notebook and **Run All** again. Finished generations are kept.

To close the browser during a long run, use **Save Version > Save & Run All** instead. Each saved version starts from an empty folder, so to continue an unfinished one, first attach it with **Add Input > Your Work**: the notebook finds the earlier outputs by itself. `MAX_HOURS` stops the run before Kaggle's session limit, so that outputs are saved.

The notebook never exposes the model server outside the machine. Do not add a tunnel to it.

## Run it on Google Colab

1. On [colab.research.google.com](https://colab.research.google.com), **File > Upload notebook** and choose `generation.ipynb`.
2. **Runtime > Change runtime type**: `T4 GPU`.
3. **Runtime > Run all**. Keep the tab open and the computer awake: Colab stops idle sessions.
4. The ZIP file downloads at the end. It is also in the file browser, under `runs`.

If the connection drops, reconnect and **Run all** again: finished generations are kept as long as Colab has not deleted the machine. Outputs live in `/content/runs` and disappear with it.

## Run it elsewhere

Any Linux x86-64 machine with an NVIDIA GPU works. Use the same GPU model for a whole run, and for the pilot and the confirmatory campaign. The notebook refuses to resume a run on another GPU.

## Settings

Models, sampling values, prompts and seeds are in the first code cell. They must match the protocol; the test suite compares the prompts with Annex A. Changing one of them needs a new `RUN_NAME`.

For a real corpus, set `PHASE`, `RUN_NAME` and `CORPUS_DIR`. The folder must hold `documents.jsonl` (Annex D) and one `documents/<doc_id>.txt` per document. Siblings are skipped, since they are only used without a model.

## Output

| File | Content |
| --- | --- |
| `manifest.json` | Settings, model digests, default parameters and chat templates, Ollama version, hardware, memory used by each model, sessions |
| `generations.jsonl` | One record per generation |
| `outputs/` | Raw model outputs, exactly as returned |
| `raw/` | Full Ollama responses, token counts and the message sent |
| `SHA256SUMS` | Hash of every file above |

`prompt_sha256` is the hash of the whole message template: the instruction, the separators and the `{document}` placeholder. The Ministral template adds its own default system prompt, which contains the current date. The benchmark leaves it in place, as section 6 requires, and records the template in `manifest.json` and the date in `started_at`.

The banner of each document is removed from the text sent to the models (protocol section 5.4). `doc_sha256` is the hash of the source file, banner included; `raw/` holds the exact message sent.

An `F3` flag is a keyword match, to be confirmed by hand.

## Change the code

The generation code lives in `bench/dlpbench/generate.py` and the notebook holds a copy. After a change, run `python bench/sync_notebook.py`; the tests fail if the two differ.
