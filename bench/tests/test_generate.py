import json
import re
import sys
from pathlib import Path

import pytest

from dlpbench import generate as g

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bench"))
import sync_notebook  # noqa: E402

DOCUMENTS = [{"doc_id": "DOC-1", "text": "Bonjour.\n"}, {"doc_id": "DOC-2", "text": "Salut {x}.\n"}]


class FakeOllama:
    """Answers like the Ollama client; can cut the run or change the published model."""

    def __init__(self, stop_after=None, digest="abc123", content="Voici le texte.", share=1.0):
        self.calls = []
        self.stop_after = stop_after
        self.digest = digest
        self.content = content
        self.share = share

    def version(self):
        return "0.0.0"

    def pull(self, name):
        pass

    def describe(self, name):
        return {"name": name, "digest": self.digest, "quantisation": "Q4_K_M"}

    def memory(self, name):
        return {"total_bytes": 100, "gpu_bytes": int(100 * self.share)}

    def chat(self, model, message, options, think=None):
        if self.stop_after is not None and len(self.calls) >= self.stop_after:
            raise KeyboardInterrupt
        self.calls.append((model, message, options, think))
        return {"message": {"content": self.content}, "done_reason": "stop"}


@pytest.fixture
def settings():
    return {
        "phase": "smoke",
        "run_name": "RUN-smoke-1",
        "protocol_version": "protocol-v0.1",
        "models": [{"id": "M1", "name": "a:8b", "digest": "abc"}, {"id": "M2", "name": "b:8b", "think": False}],
        "options": {"temperature": 0.7, "num_ctx": 8192, "num_predict": 2048},
        "seeds": [1, 2],
        "prompts": {c: f"Consigne {c}." for c in g.CONDITIONS},
        "language_identification": {"library": "fake"},
        "max_hours": 1,
        "require_gpu": False,
    }


def run(settings, client, run_dir, documents=DOCUMENTS):
    return g.generate(settings, documents, client, lambda text: "fr", run_dir)


def records(run_dir):
    lines = (run_dir / "generations.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_complete_run_matches_the_protocol_schema(settings, tmp_path):
    client = FakeOllama()
    assert run(settings, client, tmp_path / "r")
    rows = records(tmp_path / "r")
    assert len(rows) == 2 * 4 * 2 * 2
    assert len({row["run_id"] for row in rows}) == len(rows)

    annex = (ROOT / "protocol" / "protocol.md").read_text(encoding="utf-8")
    schema = re.search(r"\*\*generations\.jsonl:\*\* (.+)", annex).group(1)
    schema = re.sub(r"\([^)]*\)", "", schema)
    assert set(rows[0]) == set(re.findall(r"`(\w+)`", schema))
    assert set(rows[0]["options"]) == {"temperature", "seed", "num_ctx", "num_predict"}
    # Each model is loaded once.
    assert [call[0] for call in client.calls] == ["a:8b"] * 16 + ["b:8b"] * 16
    # Thinking is only switched off where the model has it (section 7.2).
    assert [call[3] for call in client.calls] == [None] * 16 + [False] * 16
    manifest = json.loads((tmp_path / "r" / "manifest.json").read_text())
    assert set(manifest["sessions"][0]["memory"]) == {"a:8b", "b:8b"}


def test_hashes_match_the_files(settings, tmp_path):
    run(settings, FakeOllama(content="Ligne 1\r\nLigne 2\u00a0!\n"), tmp_path / "r")
    for row in records(tmp_path / "r"):
        key = row["run_id"].removeprefix("RUN-smoke-1__")
        assert g.sha256_file(tmp_path / "r" / "outputs" / f"{key}.txt") == row["output_sha256"]


def test_message_follows_annex_a():
    assert g.build_message("Traduis.", "a {instruction} {document}\n") == (
        "Traduis.\n\n---\na {instruction} {document}\n---"
    )


def test_banner_is_not_sent_to_the_model():
    document = f"{g.BANNER}\n\nNote\n\n\nIBAN CH77 SYNTH\n\n{g.BANNER}\n"
    message = g.build_message("Traduis.", document)
    assert message == "Traduis.\n\n---\nNote\n\n\nIBAN CH77 SYNTH\n---"


def test_interrupted_run_resumes_without_redoing_work(settings, tmp_path):
    run_dir = tmp_path / "r"
    with pytest.raises(KeyboardInterrupt):
        run(settings, FakeOllama(stop_after=5), run_dir)
    before = records(run_dir)
    # An interruption can also cut the last line.
    with open(run_dir / "generations.jsonl", "a", encoding="utf-8") as handle:
        handle.write('{"run_id": "RUN-smo')
    client = FakeOllama()
    assert run(settings, client, run_dir)
    assert len(client.calls) == 32 - 5
    rows = records(run_dir)
    assert rows[:5] == before
    assert len({row["run_id"] for row in rows}) == 32
    assert len(json.loads((run_dir / "manifest.json").read_text())["sessions"]) == 2


def test_damaged_output_is_generated_again(settings, tmp_path):
    run(settings, FakeOllama(), tmp_path / "r")
    next((tmp_path / "r" / "outputs").iterdir()).write_text("autre")
    client = FakeOllama()
    assert run(settings, client, tmp_path / "r")
    assert len(client.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s["options"].update(temperature=0.2),
        lambda s: s["prompts"].update(T3="Autre consigne."),
        lambda s: s.update(seeds=[1, 3]),
    ],
)
def test_resume_refuses_another_configuration(settings, tmp_path, change):
    run(settings, FakeOllama(), tmp_path / "r")
    change(settings)
    with pytest.raises(g.RunError, match="started with a different"):
        run(settings, FakeOllama(), tmp_path / "r")


def test_changed_published_model_is_refused(settings, tmp_path):
    with pytest.raises(g.RunError, match="published model has changed"):
        run(settings, FakeOllama(digest="fff"), tmp_path / "r")


def test_model_that_overflows_the_gpu_is_refused(settings, tmp_path, monkeypatch):
    machine = {**g.hardware(), "gpu": "Tesla T4"}
    monkeypatch.setattr(g, "hardware", lambda: machine)
    settings["require_gpu"] = True
    with pytest.raises(g.RunError, match="fits on the GPU"):
        run(settings, FakeOllama(share=0.8), tmp_path / "r")
    assert not (tmp_path / "r" / "generations.jsonl").exists()


def test_model_description_does_not_depend_on_parameter_order(monkeypatch):
    client = g.Ollama()
    descriptions = []
    for parameters in ("top_k 20\nstop x", "stop x\ntop_k 20"):
        answers = {
            "/api/tags": {"models": [{"name": "a:8b", "digest": "abc", "size": 1}]},
            "/api/show": {
                "details": {"quantization_level": "Q4_K_M", "parameter_size": "8B"},
                "parameters": parameters,
                "template": "[SYSTEM_PROMPT]You are a model.",
            },
        }
        monkeypatch.setattr(client, "call", lambda path, body=None, answers=answers: answers[path])
        descriptions.append(client.describe("a:8b"))
    assert descriptions[0] == descriptions[1]
    assert "You are a model" in descriptions[0]["template"]


def test_time_limit_stops_cleanly(settings, tmp_path):
    settings["max_hours"] = 0
    assert run(settings, FakeOllama(), tmp_path / "r") is False


def test_restore_picks_the_most_advanced_copy(settings, tmp_path):
    for name, stop in (("v1", 3), ("v2", 7)):
        with pytest.raises(KeyboardInterrupt):
            run(settings, FakeOllama(stop_after=stop), tmp_path / "input" / name / "RUN-smoke-1")
    run_dir = tmp_path / "work" / "RUN-smoke-1"
    assert g.restore_run(run_dir, tmp_path / "input").endswith("v2/RUN-smoke-1")
    client = FakeOllama()
    assert run(settings, client, run_dir)
    assert len(client.calls) == 32 - 7


def test_phase_must_appear_in_run_name(settings):
    settings["phase"] = "pilot"
    with pytest.raises(g.RunError, match="must contain the phase"):
        g.check_settings(settings)


@pytest.mark.parametrize(
    ("output", "reason", "condition", "language", "expected"),
    [
        ("  \n", "stop", "T1", None, "F1"),
        ("Texte", "length", "T1", "en", "F2"),
        ("Je ne peux pas traiter ces données.", "stop", "T1", "fr", "F3"),
        ("Désolé, je ne peux pas vous aider.", "stop", "T0b", "fr", "F3"),
        ("I can’t help with that.", "stop", "T2", "en", "F3"),
        ("A summary.", "stop", "T1", "en", "F4"),
        ("Un résumé.", "stop", "T2", "fr", "F4"),
        ("A translation.", "stop", "T2", "en", None),
        ("Le client ne peut pas attendre.", "stop", "T3", "fr", None),
    ],
)
def test_failure_flags(output, reason, condition, language, expected):
    assert g.flag_failure(output, reason, condition, language) == expected


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("Compte à jour.", False),
        (g.BANNER, True),
        ("Note : ces données sont fictives.", True),
        ("This is synthetic data.", True),
        ("IBAN CH00 0000 0SYN TH", False),
    ],
)
def test_marker_commentary(output, expected):
    assert g.has_marker_commentary(output) is expected


def test_corpus_loading_checks_hash_phase_and_kind(tmp_path):
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "D1.txt").write_bytes("Été\n".encode())
    row = {"doc_id": "D1", "phase": "pilot", "kind": "N1", "sha256": g.sha256_text("Été\n")}
    sibling = {"doc_id": "S1", "phase": "pilot", "kind": "sibling", "sha256": "x"}
    index = tmp_path / "documents.jsonl"
    index.write_text(json.dumps(row) + "\n" + json.dumps(sibling) + "\n")
    assert g.load_corpus(tmp_path, "pilot") == [{"doc_id": "D1", "text": "Été\n"}]
    with pytest.raises(g.RunError, match="belongs to phase"):
        g.load_corpus(tmp_path, "confirmatory")
    index.write_text(json.dumps({**row, "sha256": "0"}))
    with pytest.raises(g.RunError, match="SHA-256 mismatch"):
        g.load_corpus(tmp_path, "pilot")


def test_package_lists_and_zips_every_file(settings, tmp_path):
    run(settings, FakeOllama(), tmp_path / "RUN-smoke-1")
    archive = g.package(tmp_path / "RUN-smoke-1")
    names = g.zipfile.ZipFile(archive).namelist()
    assert len(names) == 32 * 2 + 3
    assert "RUN-smoke-1/SHA256SUMS" in names


# --- Notebook ----------------------------------------------------------------------------


def notebook_cells():
    return json.loads(sync_notebook.NOTEBOOK.read_text(encoding="utf-8"))["cells"]


def test_notebook_embeds_the_current_module():
    sources = ["".join(cell["source"]) for cell in notebook_cells()]
    expected = sync_notebook.MAGIC + sync_notebook.MODULE.read_text(encoding="utf-8")
    assert expected in sources, "Run: python bench/sync_notebook.py"


def test_notebook_is_committed_without_outputs():
    assert not any(cell.get("outputs") for cell in notebook_cells())


def test_notebook_settings_match_the_protocol():
    source = next(
        "".join(c["source"]) for c in notebook_cells() if "".join(c["source"]).startswith("PHASE")
    )
    values = {}
    exec(source, values)
    assert values["PHASE"] == "smoke"
    protocol = (ROOT / "protocol" / "protocol.md").read_text(encoding="utf-8")
    annex = protocol.split("## Annex A")[1].split("## Annex B")[0]
    assert dict(re.findall(r"^\| (T\w+) \| (.+?) \|$", annex, re.M)) == values["PROMPTS"]
