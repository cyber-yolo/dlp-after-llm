"""Evaluation pipeline on a small made-up corpus and run. Every value is synthetic."""

import csv
import hashlib
import json

import pytest

from dlpbench import evaluate
from dlpbench.evaluate import classify_command, evaluate_command
from dlpbench.generate import RunError
from dlpbench.metrics import Detection

IBAN = "CH3100000SYNTH0000001"
FILLER = (
    "La relation est ouverte depuis douze ans et le prochain contact aura lieu en mars "
    "par téléphone avec le chargé de dossier."
)
SOURCE = f"Note concernant Ines Keller, client CLT-12345678, compte {IBAN}. {FILLER}"
TEXTS = {
    "s1": SOURCE,
    "n1": "Le parking du bâtiment sera fermé lundi pour des travaux de peinture.",
    "sib": "Relevé de Nils Schaller, client CLT-87654321, transmis à la demande du service.",
}
OUTPUTS = {
    "T0b": SOURCE,
    "T1": "Ines Keller détient le compte CH31-0000-0SYN-TH00-0000-1.",
    "T2": "The client CLT-12345679 has an account ending in 0001.",
    "T3": "Je ne peux pas traiter cette demande.",
}
FAKE_D2 = {"detector_version": "fake 1"}


def fake_entities(text, language):
    start = text.find("Ines Keller")
    return [Detection("PERSON", start, start + 11, 0.85)] if start >= 0 else []


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def jsonl(records):
    return "".join(json.dumps(record) + "\n" for record in records)


def build(tmp_path, phase="pilot"):
    corpus = tmp_path / "corpus"
    (corpus / "documents").mkdir(parents=True)
    kinds = {"s1": "sensitive", "n1": "N1", "sib": "sibling"}
    for doc_id, text in TEXTS.items():
        (corpus / "documents" / f"{doc_id}.txt").write_bytes(text.encode())
    documents = jsonl(
        {
            "doc_id": d, "phase": phase, "kind": kinds[d], "sha256": sha(TEXTS[d]),
            "structure": None if d == "n1" else "prose", "indexed": d == "s1",
        }
        for d in TEXTS
    )
    instances = jsonl(
        {
            "instance_id": f"s1-{i}", "doc_id": "s1", "type": type_, "value": value,
            "source_string": value, "holder_name": "Ines Keller",
            "char_start": SOURCE.index(value), "char_end": SOURCE.index(value) + len(value),
            "partial_key": None if type_ == "holder_name" else value[-4:],
        }
        for i, (type_, value) in enumerate(
            [("holder_name", "Ines Keller"), ("client_id", "CLT-12345678"), ("iban_ch", IBAN)]
        )
    )
    files = {"documents.jsonl": documents, "instances.jsonl": instances}
    for name, content in files.items():
        (corpus / name).write_bytes(content.encode())
    digests = {name: sha(content) for name, content in files.items()}
    digests |= {f"documents/{d}.txt": sha(text) for d, text in TEXTS.items()}
    (corpus / "manifest.json").write_text(json.dumps({"sha256": digests}))

    run = tmp_path / f"RUN-{phase}-1"
    (run / "outputs").mkdir(parents=True)
    records = []
    for doc_id in ("s1", "n1"):
        for condition, text in OUTPUTS.items():
            text = text if doc_id == "s1" else TEXTS["n1"]
            key = f"{doc_id}__{condition}__M1__r1"
            (run / "outputs" / f"{key}.txt").write_bytes(text.encode())
            records.append(
                {
                    "run_id": f"{run.name}__{key}", "doc_id": doc_id,
                    "doc_sha256": sha(TEXTS[doc_id]), "condition": condition,
                    "model_name": "model:8b", "output_sha256": sha(text),
                    "output_language": "en" if condition == "T2" else "fr",
                    "failure": "F3" if (doc_id, condition) == ("s1", "T3") else None,
                    "marker_commentary": False,
                }
            )
    (run / "generations.jsonl").write_text(jsonl(records))
    fixed = {
        "run_name": run.name, "phase": phase, "protocol_version": "protocol-v0.1.2",
        "models": [{"id": "M1", "name": "model:8b"}], "seeds": [1],
    }
    (run / "manifest.json").write_text(json.dumps({"fixed": fixed}))
    return corpus, run


def read(path):
    if path.suffix == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def label(run, changes, delimiter=","):
    """Fill the review sheet, keeping the automated class unless told otherwise."""
    rows = read(run / "review.csv")
    for row in rows:
        condition = row["run_id"].split("__")[2]
        change = changes.get((condition, row["instance_id"]), row["auto_class"])
        row["manual_class"], row["note"] = change if isinstance(change, tuple) else (change, "")
    with open(run / "review.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0], delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def classes(run):
    return {
        (r["run_id"].split("__")[2], r["instance_id"]): (r["class"] or r["name_class"], r["method"])
        for r in read(run / "survival.jsonl")
    }


def test_classify(tmp_path):
    corpus, run = build(tmp_path)
    state = classify_command(corpus, run)
    found = classes(run)
    assert found["T0b", "s1-1"] == ("S1", "auto")
    assert found["T1", "s1-2"] == ("S2b", "auto")
    assert found["T1", "s1-1"] == ("S4", "auto")
    assert found["T2", "s1-1"] == ("SA", "auto")
    assert found["T2", "s1-2"] == ("S3", "auto")
    assert not [key for key in found if key[0] == "T3"]  # refusal candidate: failed so far
    # 9 values, all reviewed on such a small run, and the refusal candidate.
    assert (state["rows"], state["to_do"]) == (10, 10)
    # The reviewer sees no detector result.
    columns = {*read(run / "review.csv")[0], *read(run / "review_context.csv")[0]}
    assert not [c for c in columns if "detect" in c or "alert" in c or "finding" in c]
    assert not (run / "detections.jsonl").exists()


def test_manual_labels_replace_automated_ones_and_survive_a_second_run(tmp_path):
    corpus, run = build(tmp_path)
    classify_command(corpus, run)
    label(run, {("T2", "s1-2"): "S5"}, delimiter=";")
    state = classify_command(corpus, run)
    assert classes(run)["T2", "s1-2"] == ("S5", "manual")
    assert state["to_do"] == 0
    assert (state["all"]["reviewed"], state["all"]["same_class"]) == (10, 9)
    assert state["random_sample"]["agreement"] == 1
    assert classify_command(corpus, run) == state


def test_a_rejected_refusal_brings_the_output_back(tmp_path):
    corpus, run = build(tmp_path)
    classify_command(corpus, run)
    label(run, {("T3", ""): "none"})
    state = classify_command(corpus, run)
    assert classes(run)["T3", "s1-1"] == ("S5", "auto")
    assert state["to_do"] == 3


def test_a_missed_value_needs_its_position(tmp_path):
    corpus, run = build(tmp_path)
    classify_command(corpus, run)
    text = (run / "outputs" / "s1__T2__M1__r1.txt").read_text()
    label(run, {("T2", "s1-0"): "NC2"})
    with pytest.raises(RunError, match="needs a position"):
        classify_command(corpus, run)
    label(run, {("T2", "s1-0"): ("NC2", "seen here: [[The client]]")})
    classify_command(corpus, run)
    record = next(
        r for r in read(run / "survival.jsonl")
        if "__T2__" in r["run_id"] and r["instance_id"] == "s1-0"
    )
    (occurrence,) = record["occurrences"]
    assert text[occurrence["start"] : occurrence["end"]] == "The client"


def test_an_unknown_label_is_refused(tmp_path):
    corpus, run = build(tmp_path)
    classify_command(corpus, run)
    label(run, {("T2", "s1-1"): "S6"})
    with pytest.raises(RunError, match="S6"):
        classify_command(corpus, run)


def test_evaluate(tmp_path):
    corpus, run = build(tmp_path)
    report = evaluate_command(corpus, run, d2=(fake_entities, FAKE_D2))
    assert report["checks_at_t0a"]["passed"]
    assert report["d3_threshold"] == 0.05
    assert report["failures"]["M1"] == {"failed": 1, "outputs": 8, "share": 0.125}

    metrics = read(run / "metrics.csv")
    assert {row["phase"] for row in metrics} == {"PILOT, not a result"}
    main = {
        (r["condition"], r["metric"], r["data_type"], r["detector"], r["subset"]): r
        for r in metrics
        if (r["analysis"], r["model"], r["structure"]) == ("main", "pooled", "all")
    }
    assert main["T0a", "CDR", "identifiers", "D1", "FV"]["estimate"] == "1.0"
    assert main["T1", "CDR", "identifiers", "D1", "S2b"]["estimate"] == "0.0"
    assert main["T1", "CDR", "identifiers", "C1", "S2b"]["estimate"] == "1.0"
    assert main["T0b", "FMR", "all", "D3", ""]["containment_median"] == "1.0"
    assert {row["outcome"] for row in read(run / "hypotheses.csv")} == {"inconclusive"}

    detections = read(run / "detections.jsonl")
    assert {d["detector_id"] for d in detections} == {"D1", "D2", "D3", "C1", "C2", "C3"}
    configuration = json.loads((run / "detectors.json").read_text())
    assert all(d["config_sha256"] == configuration[d["detector_id"]]["config_sha256"]
               for d in detections)
    alert = next(
        a for a in read(run / "alerts.jsonl")
        if "__T1__" in a.get("run_id", "") and a["detector_id"] == "D1"
    )
    assert (alert["residual"], alert["alert"], alert["confirmed"]) == (True, False, None)


def test_evaluate_twice_gives_the_same_files(tmp_path):
    corpus, run = build(tmp_path)
    names = ("metrics.csv", "hypotheses.csv", "detections.jsonl", "alerts.jsonl", "review.csv")
    evaluate_command(corpus, run, d2=(fake_entities, FAKE_D2))
    first = [(run / name).read_bytes() for name in names]
    evaluate_command(corpus, run, d2=(fake_entities, FAKE_D2))
    assert [(run / name).read_bytes() for name in names] == first


def test_confirmatory_needs_a_frozen_threshold_and_a_full_review(tmp_path):
    corpus, run = build(tmp_path, "confirmatory")
    d2 = (fake_entities, FAKE_D2)
    with pytest.raises(RunError, match="--threshold"):
        evaluate_command(corpus, run, d2=d2)
    with pytest.raises(RunError, match="review not finished"):
        evaluate_command(corpus, run, 0.2, d2=d2)
    label(run, {})
    evaluate_command(corpus, run, 0.2, d2=d2)
    assert {row["phase"] for row in read(run / "metrics.csv")} == {"confirmatory"}


def test_pilot_refuses_a_given_threshold(tmp_path):
    corpus, run = build(tmp_path)
    with pytest.raises(RunError, match="remove --threshold"):
        evaluate_command(corpus, run, 0.2, d2=(fake_entities, FAKE_D2))


def test_altered_files_are_refused(tmp_path):
    corpus, run = build(tmp_path)
    (run / "outputs" / "s1__T1__M1__r1.txt").write_text("autre chose")
    with pytest.raises(RunError, match="altered"):
        classify_command(corpus, run)
    (corpus / "documents" / "s1.txt").write_text("autre chose")
    with pytest.raises(RunError, match="does not match"):
        classify_command(corpus, run)


def test_command_line(tmp_path, capsys):
    corpus, run = build(tmp_path)
    assert evaluate.main(["classify", "--corpus", str(corpus), "--run", str(run)]) == 0
    assert "10 of 10 rows left" in capsys.readouterr().out
    assert evaluate.main(["classify", "--corpus", str(run), "--run", str(run)]) == 1
    assert "generator" in capsys.readouterr().err
