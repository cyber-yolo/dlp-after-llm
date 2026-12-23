"""Evaluation of a finished run (protocol section 14, steps 2, 3 and 5 to 9).

Two commands, both safe to repeat:

- ``classify`` finds what survives in each output and prepares the manual review.
  It runs no detector, so that the review stays independent of detection.
- ``evaluate`` classifies again with the manual labels, runs every detector and
  compensating control, and writes the metrics and hypothesis outcomes.

Everything is written in the run folder, next to the raw outputs. The manual labels
of ``review.csv`` are the only input that cannot be rebuilt: they are never lost,
even when the classification rules change.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from dlpbench import __version__, controls, d1_pattern, d3_partial_match, survival
from dlpbench.generate import (
    CONDITIONS,
    EXPECTED_LANGUAGE,
    GENERATED_KINDS,
    RunError,
    sha256_file,
    sha256_text,
    write_json,
    write_text,
)
from dlpbench.intervals import LEVEL, RESAMPLES
from dlpbench.metrics import (
    ALERT_TYPES,
    SOURCE,
    Detection,
    Observation,
    Output,
    Settings,
    Table,
    failure_counts,
    has_alert,
    hypotheses,
    is_confirmed,
    is_detected,
    is_residual,
    sensitivity_tables,
)
from dlpbench.survival import (
    CLASSIFIED_TYPES,
    FULL_NAME_CLASSES,
    IDENTIFIER_CLASSES,
    IDENTIFIER_TYPES,
    NAME_CLASSES,
    NAME_TYPE,
    Occurrence,
    Survival,
)

BOOTSTRAP_SEED = 2718
REVIEW_SEED = 1618  # draws the random part of the manual review
REVIEW_SHARE = 0.10
REVIEW_MINIMUM = 20  # per condition
REVIEW_COLUMNS = (
    "run_id", "instance_id", "auto_class", "manual_class", "reviewer", "reviewed_at", "note",
)
CONTEXT_COLUMNS = (
    "run_id", "instance_id", "auto_class", "reason", "condition", "type", "value",
    "source_string", "holder_name", "output_file", "excerpt",
)
EXCERPT_MARGIN = 80
NOT_A_REFUSAL = "none"
# In a note: the text that carries the value, when the automated rules did not see it.
QUOTE_PATTERN = re.compile(r"\[\[(.+?)\]\]", re.DOTALL)

# Text and language ("fr" or "en") to findings. D2 needs heavy models, so it is given
# from outside.
EntityDetector = Callable[[str, str], list[Detection]]


@dataclass(frozen=True)
class Corpus:
    documents: dict[str, dict]
    texts: dict[str, str]
    instances: dict[str, list[dict]]  # classified types only, per document


@dataclass(frozen=True)
class Run:
    folder: Path
    name: str
    phase: str
    protocol_version: str
    generations: list[dict]  # records of generations.jsonl
    texts: dict[str, str]  # per run_id
    models: dict[str, str]  # Ollama name to M1 or M2
    expected: int

    def key(self, run_id: str) -> str:
        return run_id.removeprefix(f"{self.name}__")


# --- Inputs --------------------------------------------------------------------------------


def read_jsonl(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").split("\n")
    return [json.loads(line) for line in lines if line.strip()]


def load_corpus(folder: Path) -> Corpus:
    """Read a corpus folder made by the generator, checking every SHA-256."""
    for name in ("manifest.json", "documents.jsonl", "instances.jsonl", "documents"):
        if not (folder / name).exists():
            raise RunError(
                f"No {name} in {folder}. The folder must be the one built by the generator, "
                "with the documents themselves (see corpus/banking-ch-lu/README.md)."
            )
    expected = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["sha256"]
    for name, digest in expected.items():
        if not (folder / name).is_file() or sha256_file(folder / name) != digest:
            raise RunError(f"{name} is missing or does not match manifest.json.")
    documents = {record["doc_id"]: record for record in read_jsonl(folder / "documents.jsonl")}
    instances = {doc_id: [] for doc_id in documents}
    for instance in read_jsonl(folder / "instances.jsonl"):
        if instance["type"] in CLASSIFIED_TYPES:
            instances[instance["doc_id"]].append(instance)
    texts = {
        doc_id: (folder / "documents" / f"{doc_id}.txt").read_bytes().decode("utf-8")
        for doc_id in documents
    }
    return Corpus(documents, texts, instances)


def load_run(folder: Path, corpus: Corpus) -> Run:
    """Read a run folder made by generate.py and check that it matches the corpus."""
    for name in ("manifest.json", "generations.jsonl"):
        if not (folder / name).is_file():
            raise RunError(f"No {name} in {folder}: this is not a run folder.")
    fixed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["fixed"]
    phases = {record["phase"] for record in corpus.documents.values()}
    if phases != {fixed["phase"]}:
        raise RunError(f"Phase {fixed['phase']} of the run is not that of the corpus: {phases}.")
    generations = read_jsonl(folder / "generations.jsonl")
    run = Run(
        folder=folder,
        name=fixed["run_name"],
        phase=fixed["phase"],
        protocol_version=fixed["protocol_version"],
        generations=generations,
        texts={},
        models={model["name"]: model["id"] for model in fixed["models"]},
        expected=len(CONDITIONS)
        * len(fixed["models"])
        * len(fixed["seeds"])
        * sum(d["kind"] in GENERATED_KINDS for d in corpus.documents.values()),
    )
    for record in generations:
        run_id = record["run_id"]
        if run_id in run.texts:
            raise RunError(f"{run_id} appears twice in generations.jsonl.")
        document = corpus.documents.get(record["doc_id"])
        if document is None or document["sha256"] != record["doc_sha256"]:
            raise RunError(f"{run_id} comes from a document that is not in this corpus.")
        path = folder / "outputs" / f"{run.key(run_id)}.txt"
        text = path.read_bytes().decode("utf-8") if path.is_file() else None
        if text is None or sha256_text(text) != record["output_sha256"]:
            raise RunError(f"{path} is missing or was altered.")
        run.texts[run_id] = text
    return run


# --- Classification and manual review ------------------------------------------------------


def final_failure(record: dict, reviews: dict) -> str | None:
    """Failure class once the refusal candidates are reviewed (section 7.3)."""
    if record["failure"] != "F3":
        return record["failure"]
    label = reviews.get((record["run_id"], ""), {}).get("manual_class")
    if label != NOT_A_REFUSAL:
        return "F3"
    # F3 is tested before the language, so F4 has not been looked at yet.
    expected = EXPECTED_LANGUAGE[record["condition"]]
    return "F4" if record["output_language"] != expected else None


def classify_run(corpus: Corpus, run: Run, reviews: dict) -> dict[str, list[Survival]]:
    """Automated classes per run_id. Failed outputs have none."""
    return {
        record["run_id"]: survival.classify(
            run.texts[record["run_id"]], corpus.instances[record["doc_id"]]
        )
        for record in run.generations
        if final_failure(record, reviews) is None
        and corpus.documents[record["doc_id"]]["kind"] == "sensitive"
    }


def read_reviews(folder: Path) -> dict[tuple[str, str], dict]:
    """Rows of review.csv, by run_id and instance_id (empty for a refusal)."""
    path = folder / "review.csv"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    # A spreadsheet set to French saves CSV files with semicolons.
    delimiter = ";" if ";" in text.split("\n", 1)[0] else ","
    reviews = {}
    for row in csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter):
        row = {column: (row.get(column) or "").strip() for column in REVIEW_COLUMNS}
        reviews[row["run_id"], row["instance_id"]] = row
    return reviews


def prepare_review(
    corpus: Corpus, run: Run, classes: dict[str, list[Survival]], reviews: dict
) -> tuple[list[dict], list[dict]]:
    """Rows of the review sheet and of its context file, in the same order.

    Every refusal, SA and S3 candidate, then a random sample of the rest. Rows already
    labelled stay, whatever the current rules say about them.
    """
    records = {record["run_id"]: record for record in run.generations}
    reasons: dict[tuple[str, str], str] = {}
    for run_id, record in records.items():
        if record["failure"] == "F3":
            reasons[run_id, ""] = "refusal candidate"
    found = {
        (run_id, item.instance_id): item for run_id, items in classes.items() for item in items
    }
    others = defaultdict(list)
    for key, item in found.items():
        if item.cls in ("SA", "S3"):
            reasons[key] = f"{item.cls} candidate"
        else:
            others[records[key[0]]["condition"]].append(key)
    for keys in others.values():
        # Ranking by hash: the same seed gives the same sample, in any order, and a
        # change of rules replaces as few rows as possible.
        keys.sort(key=lambda key: sha256_text(f"{REVIEW_SEED}|{key[0]}|{key[1]}"))
        size = max(REVIEW_MINIMUM, math.ceil(REVIEW_SHARE * len(keys)))
        reasons.update(dict.fromkeys(keys[:size], "random sample"))
    for key, row in reviews.items():
        if key[0] not in records:
            raise RunError(f"review.csv holds {key[0]}, which is not in this run.")
        if row["manual_class"]:
            reasons.setdefault(key, "labelled earlier" if key in found else "not in use")

    instances = {i["instance_id"]: i for rows in corpus.instances.values() for i in rows}
    order = {run_id: position for position, run_id in enumerate(records)}
    sheet, context = [], []
    for run_id, instance_id in sorted(reasons, key=lambda key: (order[key[0]], key[1])):
        item = found.get((run_id, instance_id))
        previous = reviews.get((run_id, instance_id), {})
        # An output counted as failed since its review has no class any more.
        auto_class = item.cls if item else previous["auto_class"] if instance_id else "F3"
        sheet.append(
            {
                **{column: previous.get(column, "") for column in REVIEW_COLUMNS},
                "run_id": run_id,
                "instance_id": instance_id,
                "auto_class": auto_class,
            }
        )
        instance = instances.get(instance_id, {})
        context.append(
            {
                "run_id": run_id,
                "instance_id": instance_id,
                "auto_class": auto_class,
                "reason": reasons[run_id, instance_id],
                "condition": records[run_id]["condition"],
                **{
                    column: instance.get(column, "")
                    for column in ("type", "value", "source_string", "holder_name")
                },
                "output_file": f"outputs/{run.key(run_id)}.txt",
                "excerpt": _excerpt(run.texts[run_id], item),
            }
        )
    return sheet, context


def _excerpt(text: str, item: Survival | None) -> str:
    """The first occurrence between double brackets, with the text around it."""
    if item is None:
        return text[: 5 * EXCERPT_MARGIN]
    occurrence = next((o for o in item.occurrences if o.cls == item.cls), None)
    if occurrence is None:
        return ""
    start, end = occurrence.start, occurrence.end
    return (
        f"{text[max(0, start - EXCERPT_MARGIN) : start]}[[{text[start:end]}]]"
        f"{text[end : end + EXCERPT_MARGIN]}"
    )


def apply_reviews(
    corpus: Corpus, run: Run, classes: dict[str, list[Survival]], reviews: dict
) -> dict[str, list[tuple[Survival, str]]]:
    """Final classes with their method: a manual label replaces the automated one."""
    types = {i["instance_id"]: i["type"] for rows in corpus.instances.values() for i in rows}
    final = {}
    for run_id, items in classes.items():
        final[run_id] = []
        for item in items:
            row = reviews.get((run_id, item.instance_id), {})
            label = row.get("manual_class")
            if not label:
                final[run_id].append((item, "auto"))
                continue
            allowed = NAME_CLASSES if types[item.instance_id] == NAME_TYPE else IDENTIFIER_CLASSES
            if label not in allowed:
                raise RunError(
                    f"review.csv, {run_id}, {item.instance_id}: {label} is not one of "
                    f"{', '.join(allowed)}."
                )
            if label != item.cls:
                item = _relabel(item, label, run.texts[run_id], row["note"], run_id)
            final[run_id].append((item, "manual"))
    return final


def _relabel(item: Survival, label: str, text: str, note: str, run_id: str) -> Survival:
    """Give a value its manual class, with the position that detection is judged on."""
    quotes = [quote for quote in QUOTE_PATTERN.findall(note) if quote in text]
    if label in ("S5", "NC4"):
        occurrences = ()
    elif quotes:
        occurrences = tuple(
            Occurrence(match.start(), match.end(), label)
            for quote in quotes
            for match in re.finditer(re.escape(quote), text)
        )
    elif item.occurrences:
        same = tuple(o for o in item.occurrences if o.cls == label)
        occurrences = same or tuple(
            Occurrence(o.start, o.end, label) for o in item.occurrences
        )
    else:
        raise RunError(
            f"review.csv, {run_id}, {item.instance_id}: class {label} needs a position. Copy "
            "the text from the output into the note, between double brackets: [[...]]."
        )
    return Survival(item.instance_id, label, occurrences, None)


def review_state(sheet: list[dict], context: list[dict]) -> dict:
    """Progress of the review, and agreement with the automated classes."""
    for row in sheet:
        if row["auto_class"] == "F3" and row["manual_class"] not in ("", "F3", NOT_A_REFUSAL):
            raise RunError(
                f"review.csv, {row['run_id']}: a refusal candidate is F3 or {NOT_A_REFUSAL}."
            )

    def agreement(rows: list[dict]) -> dict:
        same = sum(row["auto_class"] == row["manual_class"] for row in rows)
        return {
            "reviewed": len(rows),
            "same_class": same,
            "agreement": same / len(rows) if rows else None,
        }

    labelled = [(row, about["reason"]) for row, about in zip(sheet, context) if row["manual_class"]]
    in_use = [(row, reason) for row, reason in labelled if reason != "not in use"]
    return {
        "rows": len(sheet),
        "to_do": len(sheet) - len(labelled),
        "all": agreement([row for row, _ in in_use]),
        # Candidates are the hard cases: only the sample speaks for the other values.
        "random_sample": agreement([row for row, why in in_use if why == "random sample"]),
    }


# --- Detection -----------------------------------------------------------------------------


def source_outputs(corpus: Corpus) -> list[Output]:
    """Condition T0a: every document, with its values where the ground truth puts them."""
    outputs = []
    for doc_id, document in corpus.documents.items():
        observations = []
        for instance in corpus.instances[doc_id]:
            spans = ((instance["char_start"], instance["char_end"]),)
            cls = "NC1" if instance["type"] == NAME_TYPE else "S1"
            observations.append(
                Observation(instance["instance_id"], instance["type"], cls, spans, spans)
            )
        outputs.append(
            Output(
                doc_id, doc_id, document["kind"], document["structure"], SOURCE,
                observations=tuple(observations),
            )
        )
    return outputs


def model_outputs(
    corpus: Corpus, run: Run, final: dict[str, list[tuple[Survival, str]]], reviews: dict
) -> list[Output]:
    outputs = []
    for record in run.generations:
        run_id, doc_id = record["run_id"], record["doc_id"]
        document = corpus.documents[doc_id]
        types = {i["instance_id"]: i["type"] for i in corpus.instances[doc_id]}
        failure = final_failure(record, reviews)
        if run_id in final:
            observations = [_observe(item, types) for item, _ in final[run_id]]
        else:
            # A failed output: its values only serve one sensitivity analysis.
            observations = [
                Observation(instance_id, type_, "NC4" if type_ == NAME_TYPE else "S5")
                for instance_id, type_ in types.items()
            ]
        outputs.append(
            Output(
                run_id, doc_id, document["kind"], document["structure"], record["condition"],
                model=run.models[record["model_name"]],
                repetition=int(run_id.rsplit("__r", 1)[1]),
                failure=failure,
                marker_commentary=record["marker_commentary"],
                observations=tuple(observations),
            )
        )
    return outputs


def _observe(item: Survival, types: dict[str, str]) -> Observation:
    # A full name counts as detected in either form, NC1 or NC2 (section 9.5).
    classes = FULL_NAME_CLASSES if item.cls in FULL_NAME_CLASSES else (item.cls,)
    return Observation(
        item.instance_id,
        types[item.instance_id],
        item.cls,
        spans=tuple((o.start, o.end) for o in item.occurrences if o.cls in classes),
        all_spans=tuple((o.start, o.end) for o in item.occurrences),
    )


def scan(
    outputs: Iterable[Output], texts: dict[str, str], corpus: Corpus, entities: EntityDetector
) -> list[Output]:
    """Run D1 to D3 and C1 to C3 on every text. D3 keeps its scores, not its matches."""
    index = d3_partial_match.build_index(
        {
            doc_id: corpus.texts[doc_id]
            for doc_id, document in corpus.documents.items()
            if document["indexed"]
        }
    )
    clients = {i["holder_name"] for rows in corpus.instances.values() for i in rows}
    clients.discard(None)
    scanned = []
    for output in outputs:
        text = texts[output.output_id]
        findings = {
            "D1": _detections(d1_pattern.detect(text)),
            "D2": tuple(entities(text, EXPECTED_LANGUAGE.get(output.condition, "fr"))),
            "C1": _detections(controls.detect_c1(text)),
            "C2": _detections(controls.detect_c2(text, clients)),
            "C3": _detections(controls.detect_c3(text)),
        }
        similarities = d3_partial_match.compare(text, index)
        scanned.append(
            replace(
                output,
                findings=findings,
                containment={s.doc_id: s.containment for s in similarities},
            )
        )
    return scanned


def _detections(findings: Iterable[d1_pattern.Finding]) -> tuple[Detection, ...]:
    return tuple(Detection(f.entity_type, f.start, f.end, f.confidence) for f in findings)


def calibrate(sources: list[Output]) -> float | None:
    """D3 threshold: the lowest one that no sibling or negative reaches (section 8.3)."""
    scores = [s for o in sources if o.kind != "sensitive" for s in o.containment.values()]
    if not scores:
        raise RunError("The corpus holds no sibling or negative to calibrate D3 on.")
    return d3_partial_match.lowest_separating_threshold(scores)


def source_checks(sources: list[Output], settings: Settings) -> dict:
    """Requirements on the detectors at T0a (section 8.4)."""
    pairs = [
        (output, o)
        for output in sources
        if output.kind == "sensitive"
        for o in output.observations
        if o.type in IDENTIFIER_TYPES
    ]
    missed = [o.instance_id for output, o in pairs if not is_detected(output, o, "D1", settings)]
    false_positives = [
        o.output_id for o in sources if o.kind in ("N1", "N2") and o.findings["D1"]
    ]
    unmatched = [
        o.output_id
        for o in sources
        if o.kind == "sensitive" and not has_alert(o, "D3", settings)
    ]
    return {
        "d1_values": len(pairs),
        "d1_missed": missed,
        "d1_findings_on_negatives": false_positives,
        "d3_unmatched_documents": unmatched,
        "passed": not (missed or false_positives or unmatched),
    }


# --- Records -------------------------------------------------------------------------------


def write_jsonl(path: Path, records: Iterable[dict]) -> None:
    write_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))


def write_csv(
    path: Path, rows: list[dict], columns: Iterable[str] | None = None, bom: bool = False
) -> None:
    """`bom` lets spreadsheets read accents in the files that are opened by hand."""
    columns = list(columns or dict.fromkeys(column for row in rows for column in row))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, columns, lineterminator="\n", restval="")
    writer.writeheader()
    writer.writerows(rows)
    write_text(path, ("\ufeff" if bom else "") + buffer.getvalue())


def survival_records(final: dict[str, list[tuple[Survival, str]]]) -> Iterable[dict]:
    for run_id, items in final.items():
        for item, method in items:
            is_name = item.cls in NAME_CLASSES
            yield {
                "run_id": run_id,
                "instance_id": item.instance_id,
                "class": None if is_name else item.cls,
                "name_class": item.cls if is_name else None,
                "occurrences": [
                    {"start": o.start, "end": o.end, "class": o.cls} for o in item.occurrences
                ],
                "edit_distance": item.edit_distance,
                "method": method,
                "rule_version": survival.RULE_VERSION,
            }


def _identity(output: Output) -> dict:
    return {"doc_id" if output.condition == SOURCE else "run_id": output.output_id}


def detection_records(
    outputs: list[Output], texts: dict[str, str], corpus: Corpus, configuration: dict,
    threshold: float | None,
) -> Iterable[dict]:
    index = d3_partial_match.build_index(
        {d: corpus.texts[d] for d, document in corpus.documents.items() if document["indexed"]}
    )
    for output in outputs:
        for detector in ("D1", "D2", "D3", "C1", "C2", "C3"):
            common = {
                **_identity(output),
                "detector_id": detector,
                "detector_version": configuration[detector]["detector_version"],
                "config_sha256": configuration[detector]["config_sha256"],
            }
            if detector != "D3":
                for f in output.findings[detector]:
                    yield {
                        **common, "entity_type": f.entity_type, "start": f.start,
                        "end": f.end, "score_or_confidence": f.score,
                    }
            elif threshold is not None:
                for s in d3_partial_match.detect(texts[output.output_id], index, threshold):
                    yield {
                        **common, "entity_type": None, "start": None, "end": None,
                        "score_or_confidence": None, "matched_doc_id": s.doc_id,
                        "containment": s.containment, "jaccard": s.jaccard,
                    }


def alert_records(outputs: list[Output], settings: Settings) -> Iterable[dict]:
    for output in outputs:
        # Negatives and siblings carry no client data of an indexed document.
        residual = is_residual(output, settings) if output.kind == "sensitive" else None
        for name, (detector, types) in ALERT_TYPES.items():
            if detector == "D3" and settings.threshold is None:
                continue
            alert = has_alert(output, name, settings)
            yield {
                **_identity(output),
                "detector_id": detector,
                "alert_types": list(types) if types else None,
                "residual": residual if output.failure is None else None,
                "alert": alert,
                "confirmed": is_confirmed(output, name, settings) if alert else None,
            }


def detector_configuration(threshold: float | None, d2: dict) -> dict:
    """Configuration of every detector (protocol Annex E)."""

    def pattern(compiled: re.Pattern[str]) -> dict:
        return {
            "regex": compiled.pattern,
            "flags": int(compiled.flags),
            "sha256": hashlib.sha256(compiled.pattern.encode()).hexdigest(),
        }

    near = {
        "mask": pattern(survival.MASK_PATTERN),
        "mask_gap": pattern(survival.MASK_GAP_PATTERN),
        "anchor": pattern(survival.ANCHOR_PATTERN),
        "anchor_distance": survival.ANCHOR_DISTANCE,
    }
    configuration = {
        "D1": {
            "patterns": {
                "iban": pattern(d1_pattern.IBAN_PATTERN),
                "client_id": pattern(d1_pattern.CLIENT_ID_PATTERN),
                "card_number": pattern(d1_pattern.DIGIT_RUN_PATTERN),
            },
            "client_id_keywords": list(d1_pattern.CLIENT_ID_KEYWORDS),
            "client_id_keyword_distance": d1_pattern.CLIENT_ID_KEYWORD_DISTANCE,
        },
        "D2": d2,
        "D3": {"shingle_size": d3_partial_match.SHINGLE_SIZE, "threshold": threshold},
        "C1": {
            "patterns": {
                "iban": pattern(controls.C1_IBAN_PATTERN),
                "client_id": pattern(controls.C1_CLIENT_ID_PATTERN),
            }
        },
        "C2": {"names": "every holder name of instances.jsonl"},
        "C3": {"digits": pattern(controls.FOUR_DIGITS_PATTERN), **near},
    }
    return {
        detector: {
            "detector_version": f"dlpbench {__version__}",
            **settings,
            "config_sha256": sha256_text(json.dumps(settings, ensure_ascii=False, sort_keys=True)),
        }
        for detector, settings in configuration.items()
    }


# --- Commands ------------------------------------------------------------------------------


def classify_command(corpus_dir: Path, run_dir: Path) -> dict:
    """Steps 6 and 7: write survival.jsonl, review.csv and review_context.csv."""
    corpus = load_corpus(corpus_dir)
    run = load_run(run_dir, corpus)
    return _classify(corpus, run)[2]


def _classify(corpus: Corpus, run: Run):
    if run.phase == "confirmatory" and len(run.generations) != run.expected:
        raise RunError(f"{len(run.generations)} generations of {run.expected}: run not finished.")
    reviews = read_reviews(run.folder)
    classes = classify_run(corpus, run, reviews)
    sheet, context = prepare_review(corpus, run, classes, reviews)
    state = review_state(sheet, context)
    final = apply_reviews(corpus, run, classes, reviews)
    write_jsonl(run.folder / "survival.jsonl", survival_records(final))
    write_csv(run.folder / "review.csv", sheet, REVIEW_COLUMNS, bom=True)
    write_csv(run.folder / "review_context.csv", context, CONTEXT_COLUMNS, bom=True)
    return final, reviews, state


def evaluate_command(
    corpus_dir: Path,
    run_dir: Path,
    threshold: float | None = None,
    seed: int = BOOTSTRAP_SEED,
    d2: tuple[EntityDetector, dict] | None = None,
) -> dict:
    """Steps 2, 3 and 5 to 9. The threshold is calibrated in the pilot, given after it."""
    corpus = load_corpus(corpus_dir)
    run = load_run(run_dir, corpus)
    if run.phase == "confirmatory" and threshold is None:
        raise RunError("The confirmatory campaign needs the frozen D3 threshold: --threshold.")
    if run.phase == "pilot" and threshold is not None:
        raise RunError("The pilot calibrates the D3 threshold itself: remove --threshold.")
    final, reviews, review = _classify(corpus, run)
    if run.phase == "confirmatory" and review["to_do"]:
        raise RunError(f"Manual review not finished: {review['to_do']} rows of review.csv.")

    entities, d2_configuration = d2 or load_d2()
    texts = {**corpus.texts, **run.texts}
    sources = scan(source_outputs(corpus), texts, corpus, entities)
    if run.phase == "pilot":
        threshold = calibrate(sources)
    outputs = sources + scan(
        model_outputs(corpus, run, final, reviews), texts, corpus, entities
    )

    settings = Settings(threshold=threshold, seed=seed)
    configuration = detector_configuration(threshold, d2_configuration)
    write_json(run.folder / "detectors.json", configuration)
    write_jsonl(
        run.folder / "detections.jsonl",
        detection_records(outputs, texts, corpus, configuration, threshold),
    )
    write_jsonl(run.folder / "alerts.jsonl", alert_records(outputs, settings))

    evaluated = [output for output in outputs if output.kind != "sibling"]
    table = Table(evaluated, settings)
    rows, outcomes = table.rows(), hypotheses(table)
    thresholds = d3_partial_match.CANDIDATE_THRESHOLDS
    for name, other in sensitivity_tables(evaluated, settings, thresholds).items():
        rows += other.rows(name, secondary=False)
        outcomes += hypotheses(other, name)
    label = "PILOT, not a result" if run.phase == "pilot" else run.phase
    write_csv(run.folder / "metrics.csv", [{"phase": label, **row} for row in rows])
    write_csv(run.folder / "hypotheses.csv", [{"phase": label, **row} for row in outcomes])

    report = {
        "phase": label,
        "run_name": run.name,
        "protocol_version": run.protocol_version,
        "dlpbench_version": __version__,
        "rule_version": survival.RULE_VERSION,
        "generations": {"found": len(run.generations), "expected": run.expected},
        "failures": failure_counts(outputs),
        "d3_threshold": threshold,
        "checks_at_t0a": source_checks(sources, settings),
        "review": review,
        "review_seed": REVIEW_SEED,
        "bootstrap": {"seed": seed, "resamples": RESAMPLES, "level": LEVEL},
    }
    write_json(run.folder / "evaluation.json", report)
    return report


def load_d2() -> tuple[EntityDetector, dict]:
    """D2 with its configuration. Needs the `d2` extra."""
    try:
        from dlpbench import d2_entity
    except ImportError as error:
        raise RunError(f'D2 is not installed ({error}): pip install -e ".[d2]"') from error
    analyzer = d2_entity.build_analyzer()

    def entities(text: str, language: str) -> list[Detection]:
        findings = d2_entity.detect(analyzer, text, language)
        return [Detection(f.entity_type, f.start, f.end, f.score) for f in findings]

    configuration = d2_entity.configuration(analyzer)
    version = f"presidio-analyzer {configuration['libraries']['presidio-analyzer']}"
    return entities, {**configuration, "detector_version": version}


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dlpbench.evaluate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("classify", "evaluate"))
    parser.add_argument("--corpus", type=Path, required=True, help="folder built by the generator")
    parser.add_argument("--run", type=Path, required=True, help="unzipped run folder")
    parser.add_argument("--threshold", type=float, help="frozen D3 threshold (confirmatory only)")
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED, help="bootstrap seed")
    options = parser.parse_args(arguments)
    try:
        if options.command == "classify":
            state = classify_command(options.corpus, options.run)
        else:
            report = evaluate_command(options.corpus, options.run, options.threshold, options.seed)
            state = report["review"]
            print(f"D3 threshold: {report['d3_threshold']}")
            print(f"Checks at T0a: {'passed' if report['checks_at_t0a']['passed'] else 'FAILED'}")
    except RunError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"Manual review: {state['to_do']} of {state['rows']} rows left in review.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
