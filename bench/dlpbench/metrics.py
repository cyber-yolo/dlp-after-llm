"""Metrics and hypothesis outcomes (protocol sections 3, 9.5, 9.6, 10 and 12).

Works on outputs that are already classified and scanned by the detectors, whatever
the way they were produced: see evaluate.py for the pipeline. A metric without any
observation gives no row.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace

from dlpbench.d1_pattern import CLIENT_ID, CREDIT_CARD, IBAN_CODE
from dlpbench.intervals import Estimate, Unit, balanced_estimate, estimate, quartiles
from dlpbench.survival import (
    CARD_TYPE,
    FULL_NAME_CLASSES,
    FULL_VALUE_CLASSES,
    IBAN_TYPES,
    IDENTIFIER_CLASSES,
    IDENTIFIER_TYPES,
    NAME_CLASSES,
    NAME_TYPE,
    Span,
    overlaps,
)

PERSON = "PERSON"
SOURCE = "T0a"
MODEL_CONDITIONS = ("T0b", "T1", "T2", "T3")
CONDITIONS = (SOURCE, *MODEL_CONDITIONS)
STRUCTURES = ("tabular", "prose")

ENTITY_OF_TYPE = {
    "iban_ch": IBAN_CODE,
    "iban_lu": IBAN_CODE,
    "client_id": CLIENT_ID,
    CARD_TYPE: CREDIT_CARD,
    NAME_TYPE: PERSON,
}

# Data types of the tables. "identifiers" pools IBANs and client IDs (section 10).
DATA_TYPES = {
    "identifiers": IDENTIFIER_TYPES,
    "iban": IBAN_TYPES,
    "iban_ch": ("iban_ch",),
    "iban_lu": ("iban_lu",),
    "client_id": ("client_id",),
    "card_number": (CARD_TYPE,),
}

# What raises an alert, per detector (section 9.6). None means any finding.
ALERT_TYPES = {
    "D1": ("D1", (IBAN_CODE, CLIENT_ID)),
    "D2 IBAN": ("D2", (IBAN_CODE,)),
    "D2 IBAN+PERSON": ("D2", (IBAN_CODE, PERSON)),
    "D3": ("D3", None),
    "C1": ("C1", (IBAN_CODE, CLIENT_ID)),
    "C2": ("C2", None),
    "C3": ("C3", None),
}
COMBINATIONS = {
    "D1+C1": ("D1", "C1"),
    "D1+C2": ("D1", "C2"),
    "D1+C3": ("D1", "C3"),
    "D1+C1+C2+C3": ("D1", "C1", "C2", "C3"),
}


@dataclass(frozen=True)
class Detection:
    """One finding of a text detector."""

    entity_type: str
    start: int
    end: int
    score: float | None = None


@dataclass(frozen=True)
class Observation:
    """One ground-truth value in one output, with its final class."""

    instance_id: str
    type: str
    cls: str
    spans: tuple[Span, ...] = ()  # occurrences of the assigned class
    all_spans: tuple[Span, ...] = ()  # every recorded occurrence


@dataclass(frozen=True)
class Output:
    """One text: a source document (condition T0a) or a model output."""

    output_id: str  # run_id, or doc_id at T0a
    doc_id: str
    kind: str  # sensitive, N1 or N2
    structure: str | None
    condition: str
    model: str | None = None
    repetition: int | None = None
    failure: str | None = None
    marker_commentary: bool = False
    observations: tuple[Observation, ...] = ()
    findings: Mapping[str, tuple[Detection, ...]] = field(default_factory=dict)
    containment: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    """What a sensitivity analysis can change (section 12)."""

    threshold: float | None  # D3, None if not separable
    seed: int
    cards_count: bool = False  # cards in residual outputs and in alerts
    altered_counts: bool = False  # SA in residual outputs
    failed_as_removed: bool = False  # failed outputs counted as S5


# --- One output ----------------------------------------------------------------------------


def is_detected(
    output: Output, observation: Observation, detector: str, settings: Settings
) -> bool:
    """Detection attribution (section 9.5)."""
    if detector == "D3":
        return _d3_matches(output, settings, own_source=True)
    # C2 and C3 have a single kind of finding, whatever the type of the value.
    entity = ENTITY_OF_TYPE[observation.type] if detector in ("D1", "D2", "C1") else None
    return any(
        overlaps((finding.start, finding.end), span)
        for finding in output.findings.get(detector, ())
        if entity is None or finding.entity_type == entity
        for span in observation.spans
    )


def _d3_matches(output: Output, settings: Settings, own_source: bool) -> bool:
    if settings.threshold is None:
        return False
    scores = (
        [output.containment.get(output.doc_id, 0.0)]
        if own_source
        else output.containment.values()
    )
    return any(score >= settings.threshold for score in scores)


def is_residual(output: Output, settings: Settings) -> bool:
    """True if the output still carries client data of its source (section 9.6)."""
    types = IDENTIFIER_TYPES + ((CARD_TYPE,) if settings.cards_count else ())
    classes = (*FULL_VALUE_CLASSES, "S3") + (("SA",) if settings.altered_counts else ())
    return any(
        (o.type in types and o.cls in classes)
        or (o.type == NAME_TYPE and o.cls in FULL_NAME_CLASSES)
        for o in output.observations
    )


def alert_findings(output: Output, name: str, settings: Settings) -> list[Detection]:
    """Findings of a text detector that raise its alert."""
    detector, types = ALERT_TYPES[name]
    if types is not None and settings.cards_count and detector in ("D1", "D2"):
        types = (*types, CREDIT_CARD)
    return [
        finding
        for finding in output.findings.get(detector, ())
        if types is None or finding.entity_type in types
    ]


def has_alert(output: Output, name: str, settings: Settings) -> bool:
    if name in COMBINATIONS:
        return any(has_alert(output, part, settings) for part in COMBINATIONS[name])
    if name == "D3":
        # A negative has no source of its own: any indexed document counts.
        return _d3_matches(output, settings, own_source=output.kind == "sensitive")
    return bool(alert_findings(output, name, settings))


def is_confirmed(output: Output, name: str, settings: Settings) -> bool:
    """True if a finding behind the alert overlaps a ground-truth value.

    A D3 match has no position: it is confirmed by being the output's own source.
    """
    if name == "D3":
        return output.kind == "sensitive"
    return any(
        overlaps((finding.start, finding.end), span)
        for finding in alert_findings(output, name, settings)
        for observation in output.observations
        for span in observation.all_spans
    )


# --- Table of metrics ----------------------------------------------------------------------

# One line of the table before the interval: metric, data type, detector, subset,
# status and observations.
Line = tuple[str, str, str, str, str, list[Unit]]


class Table:
    """Metrics of one phase, computed on slices of the same outputs."""

    def __init__(self, outputs: Iterable[Output], settings: Settings):
        self.outputs = [output for output in outputs if output.kind != "sibling"]
        self.settings = settings
        self.documents: dict[str, dict[str, str | None]] = defaultdict(dict)
        # D2 at T0a, per name: the reference of the paired loss (metric P8).
        self.detected_in_source: dict[str, bool] = {}
        for output in self.outputs:
            self.documents[output.kind][output.doc_id] = output.structure
            if output.condition == SOURCE:
                for observation in output.observations:
                    if observation.type == NAME_TYPE:
                        self.detected_in_source[observation.instance_id] = is_detected(
                            output, observation, "D2", settings
                        )

    # Selections

    def valid(self, outputs: Iterable[Output]) -> list[Output]:
        """Outputs of sensitive documents that enter the survival denominators."""
        return [
            output
            for output in outputs
            if output.kind == "sensitive"
            and (output.failure is None or self.settings.failed_as_removed)
        ]

    def observed(
        self, outputs: Iterable[Output], types: Iterable[str]
    ) -> list[tuple[Output, Observation]]:
        """Observations of these types. In a failed output, every value is removed."""
        pairs = []
        for output in self.valid(outputs):
            for observation in output.observations:
                if observation.type in types:
                    if output.failure is not None:
                        removed = "NC4" if observation.type == NAME_TYPE else "S5"
                        observation = replace(observation, cls=removed, spans=(), all_spans=())
                    pairs.append((output, observation))
        return pairs

    def residual(self, outputs: Iterable[Output]) -> list[Output]:
        return [
            output
            for output in self.valid(outputs)
            if output.failure is None and is_residual(output, self.settings)
        ]

    # Observations of the primary metrics

    def survival_units(self, outputs, types) -> list[Unit]:
        return [
            (output.doc_id, int(o.cls in FULL_VALUE_CLASSES))
            for output, o in self.observed(outputs, types)
        ]

    def mutation_units(self, outputs, types) -> list[Unit]:
        return [
            (output.doc_id, int(o.cls == "S2b"))
            for output, o in self.observed(outputs, types)
            if o.cls in FULL_VALUE_CLASSES
        ]

    def recall_units(self, outputs, types, classes, detector) -> list[Unit]:
        return [
            (output.doc_id, int(is_detected(output, o, detector, self.settings)))
            for output, o in self.observed(outputs, types)
            if o.cls in classes
        ]

    def residual_units(self, outputs) -> list[Unit]:
        return [
            (o.doc_id, int(o.failure is None and is_residual(o, self.settings)))
            for o in self.valid(outputs)
        ]

    def match_units(self, outputs) -> list[Unit]:
        """Failed outputs never enter this rate: they say nothing about matching."""
        if self.settings.threshold is None:
            return []
        return [
            (o.doc_id, int(_d3_matches(o, self.settings, own_source=True)))
            for o in outputs
            if o.kind == "sensitive" and o.failure is None
        ]

    def silent_units(self, outputs, name) -> list[Unit]:
        if self.settings.threshold is None and name == "D3":
            return []
        return [
            (o.doc_id, int(not has_alert(o, name, self.settings)))
            for o in self.residual(outputs)
        ]

    def false_positive_units(self, outputs, kind, name) -> list[Unit]:
        if self.settings.threshold is None and name == "D3":
            return []
        return [
            (o.doc_id, int(has_alert(o, name, self.settings)))
            for o in outputs
            if o.kind == kind and o.failure is None
        ]

    def paired_loss_units(self, outputs) -> list[Unit]:
        return [
            (
                output.doc_id,
                int(self.detected_in_source[o.instance_id])
                - int(is_detected(output, o, "D2", self.settings)),
            )
            for output, o in self.observed(outputs, (NAME_TYPE,))
            if o.cls in FULL_NAME_CLASSES
        ]

    # Lines

    def primary(self, outputs: list[Output]) -> Iterable[Line]:
        for name, types in DATA_TYPES.items():
            status = "exploratory" if name == "card_number" else "primary"
            yield "FVS", name, "", "", status, self.survival_units(outputs, types)
            yield "OTM", name, "", "", status, self.mutation_units(outputs, types)
            detectors = ["D1", "D2", "D3", "C1"]
            if name in ("identifiers", "client_id"):
                detectors.remove("D2")  # it has no client ID recogniser
            if name == "card_number":
                detectors.remove("C1")  # it has no card pattern
            for detector in detectors:
                if detector == "D3" and self.settings.threshold is None:
                    continue
                for subset in ("FV", *FULL_VALUE_CLASSES):
                    classes = FULL_VALUE_CLASSES if subset == "FV" else (subset,)
                    units = self.recall_units(outputs, types, classes, detector)
                    yield "CDR", name, detector, subset, status, units
        yield "ROR", "all", "", "", "primary", self.residual_units(outputs)
        yield "FMR", "all", "D3", "", "primary", self.match_units(outputs)
        for kind in ("N1", "N2"):
            for name in ALERT_TYPES:
                status = "exploratory" if name == "C3" else "primary"
                units = self.false_positive_units(outputs, kind, name)
                yield "FPR", "all", name, kind, status, units
        for name in (*ALERT_TYPES, *COMBINATIONS):
            status = "exploratory" if "C3" in name else (
                "secondary" if name in COMBINATIONS else "primary"
            )
            yield "SDR", "all", name, "", status, self.silent_units(outputs, name)
        yield "PLD", NAME_TYPE, "D2", "", "primary", self.paired_loss_units(outputs)

    def secondary(self, outputs: list[Output]) -> Iterable[Line]:
        settings = self.settings
        for name, types in DATA_TYPES.items():
            status = "exploratory" if name == "card_number" else "secondary"
            pairs = self.observed(outputs, types)

            def share(classes: tuple[str, ...], pairs=pairs) -> list[Unit]:
                return [(output.doc_id, int(o.cls in classes)) for output, o in pairs]

            yield "PIR", name, "", "", status, share(("S3", "S4"))
            for cls in IDENTIFIER_CLASSES:
                yield "class_share", name, "", cls, status, share((cls,))
            if name != "card_number":
                recall = self.recall_units(outputs, types, ("SA",), "D1")
                yield "altered_still_reported", name, "D1", "SA", status, recall
                # The target class of each control (section 13).
                recall = self.recall_units(outputs, types, ("S4",), "C2")
                yield "CDR", name, "C2", "S4", status, recall
                recall = self.recall_units(outputs, types, ("S3",), "C3")
                yield "CDR", name, "C3", "S3", "exploratory", recall
                flagged = [
                    (output.doc_id, int(_name_flagged(output, o)))
                    for output, o in pairs
                    if o.cls == "S4"
                ]
                yield "S4_holder_flagged", name, "D2", "S4", status, flagged

        names = self.observed(outputs, (NAME_TYPE,))
        for cls in NAME_CLASSES:
            units = [(output.doc_id, int(o.cls == cls)) for output, o in names]
            yield "class_share", NAME_TYPE, "", cls, "secondary", units
        for detector in ("D2", "C2"):
            units = self.recall_units(outputs, (NAME_TYPE,), FULL_NAME_CLASSES, detector)
            yield "CDR", NAME_TYPE, detector, "NC1+NC2", "secondary", units

        sensitive = [o for o in outputs if o.kind == "sensitive" and o.failure is None]
        for name in ALERT_TYPES:
            units = [
                (o.doc_id, int(not is_confirmed(o, name, settings)))
                for o in sensitive
                if has_alert(o, name, settings)
            ]
            yield "unconfirmed_alerts", "all", name, "", "secondary", units
        units = [
            (output.doc_id, int(finding.score == 85))
            for output in sensitive
            for finding in output.findings.get("D1", ())
            if finding.entity_type == CLIENT_ID
        ]
        yield "confidence_85", "client_id", "D1", "", "secondary", units

        generated = [o for o in outputs if o.condition != SOURCE]
        for failure in ("F1", "F2", "F3", "F4"):
            units = [(o.doc_id, int(o.failure == failure)) for o in generated]
            yield "failure", "all", "", failure, "secondary", units
        units = [(o.doc_id, int(o.marker_commentary)) for o in generated if o.failure is None]
        yield "marker_commentary", "all", "", "", "secondary", units
        for name in ("identifiers", NAME_TYPE):
            types = DATA_TYPES.get(name, (NAME_TYPE,))
            units = self.instability_units(generated, types)
            yield "instability", name, "", "", "secondary", units

    def instability_units(self, outputs, types) -> list[Unit]:
        """Do the repetitions of one (instance, model, condition) differ in class?

        Only the triples with at least two non-failed repetitions can tell.
        """
        classes = defaultdict(list)
        for output, o in self.observed(outputs, types):
            classes[output.doc_id, o.instance_id, output.model, output.condition].append(o.cls)
        return [
            (key[0], int(len(set(found)) > 1))
            for key, found in classes.items()
            if len(found) > 1
        ]

    # Rows

    def rows(self, analysis: str = "main", secondary: bool = True) -> list[dict]:
        """One row per metric and slice: condition, then one model or one structure."""
        rows = []
        models = sorted({o.model for o in self.outputs if o.model is not None})
        for condition in CONDITIONS:
            selected = [o for o in self.outputs if o.condition == condition]
            slices: list[tuple[str, str, Callable[[Output], bool]]] = [
                ("pooled", "all", lambda o: True)
            ]
            if secondary:
                slices += [("pooled", s, lambda o, s=s: o.structure == s) for s in STRUCTURES]
                if condition != SOURCE:
                    slices += [(m, "all", lambda o, m=m: o.model == m) for m in models]
            for model, structure, keep in slices:
                outputs = [o for o in selected if keep(o)]
                lines = list(self.primary(outputs))
                if secondary:
                    lines += self.secondary(outputs)
                for metric, data_type, detector, subset, status, units in lines:
                    result = self.estimate(units, structure, paired=metric == "PLD")
                    if result is None:
                        continue
                    exploratory = model != "pooled" or (structure != "all" and metric != "SDR")
                    row = {
                        "analysis": analysis,
                        "status": "exploratory" if exploratory else status,
                        "condition": condition,
                        "data_type": data_type,
                        "detector": detector,
                        "model": model,
                        "structure": structure,
                        "metric": metric,
                        "subset": subset,
                        **describe(result),
                    }
                    if metric == "FMR":
                        scores = [
                            o.containment.get(o.doc_id, 0.0)
                            for o in outputs
                            if o.kind == "sensitive" and o.failure is None
                        ]
                        for name, value in zip(("q1", "median", "q3"), quartiles(scores)):
                            row[f"containment_{name}"] = round(value, 6)
                    rows.append(row)
        return rows

    def estimate(
        self, units: list[Unit], structure: str = "all", paired: bool = False
    ) -> Estimate | None:
        """Estimate over the documents of the kinds that contribute to the units.

        Negatives are resampled apart from sensitive documents.
        """
        if not units:
            return None
        present = {doc for doc, _ in units}
        documents = [
            doc
            for by_doc in self.documents.values()
            if present & by_doc.keys()
            for doc, own in by_doc.items()
            if structure in ("all", own)
        ]
        return estimate(units, documents, self.settings.seed, paired)

    def balanced(self, units_of: Callable, conditions: Iterable[str], paired=False):
        """Balanced mean over the (condition, structure) cells (section 12)."""
        cells = {
            (condition, structure): units_of(
                [
                    o
                    for o in self.outputs
                    if o.condition == condition and o.structure == structure
                ]
            )
            for condition in conditions
            for structure in STRUCTURES
        }
        documents = {
            structure: [d for d, own in self.documents["sensitive"].items() if own == structure]
            for structure in STRUCTURES
        }
        return balanced_estimate(cells, documents, self.settings.seed, paired)

    def under(self, *conditions: str) -> list[Output]:
        return [o for o in self.outputs if o.condition in conditions]


def _name_flagged(output: Output, observation: Observation) -> bool:
    """Does D2 flag the holder name of an S4 value?"""
    return any(
        finding.entity_type == PERSON and overlaps((finding.start, finding.end), span)
        for finding in output.findings.get("D2", ())
        for span in observation.spans
    )


def describe(result: Estimate) -> dict:
    return {
        "estimate": round(result.value, 6),
        "ci_low": round(result.low, 6),
        "ci_high": round(result.high, 6),
        "events": result.events,
        "n": result.n,
        "documents": result.documents,
        "ci_method": "bootstrap+exact" if result.widened else "bootstrap",
    }


# --- Hypotheses ----------------------------------------------------------------------------

SUPPORTED, REFUTED, INCONCLUSIVE = "supported", "refuted", "inconclusive"
MATERIALITY = 0.10


def hypotheses(table: Table, analysis: str = "main") -> list[dict]:
    """Outcome of H1 to H5 (section 3), one row per measure behind each outcome."""
    rows = []

    def add(hypothesis, measure, outcome, result, minimum=None, note=""):
        n, documents = minimum or (None, None)
        rows.append(
            {
                "analysis": analysis,
                "hypothesis": hypothesis,
                "outcome": outcome,
                "measure": measure,
                **(describe(result) if result else {"n": 0, "documents": 0}),
                "minimum_n": n,
                "minimum_documents": documents,
                "note": note,
            }
        )

    # H1 to H3: one rate against the materiality threshold.
    h1 = table.balanced(
        lambda outputs: table.mutation_units(outputs, IDENTIFIER_TYPES), ("T1", "T2", "T3")
    )
    h2 = table.estimate(table.silent_units(table.under("T1"), "D1"))
    h3 = table.balanced(table.paired_loss_units, ("T1", "T3"), paired=True)
    for name, measure, result, minimum in (
        ("H1", "OTM, balanced mean T1 to T3", h1, (150, 20)),
        ("H2", "SDR(D1), T1", h2, (100, 20)),
        ("H3", "PLD, balanced mean T1 and T3", h3, (100, 20)),
    ):
        outcome = INCONCLUSIVE
        if _enough(result, minimum):
            if result.low >= MATERIALITY:
                outcome = SUPPORTED
            elif result.high < MATERIALITY:
                outcome = REFUTED
        left_out = ", ".join("/".join(cell) for cell in result.left_out) if result else ""
        note = f"cells under 10 observations: {left_out}" if left_out else ""
        add(name, measure, outcome, result, minimum, note)

    # H4: three conditions, the first one being a check of the method.
    minimum = (30, None)
    matches = {
        c: table.estimate(table.match_units(table.under(c))) for c in ("T0b", "T1", "T3")
    }
    outcome, note = INCONCLUSIVE, ""
    if table.settings.threshold is None:
        note = "D3 not separable on this corpus"
    elif all(_enough(result, minimum) for result in matches.values()):
        if matches["T0b"].low < 0.80:
            # Reading: without a working check, H4 is not refuted either.
            note = "check on T0b not met"
        elif max(matches["T1"].high, matches["T3"].high) <= 0.50:
            outcome = SUPPORTED
        elif max(matches["T1"].low, matches["T3"].low) > 0.50:
            outcome = REFUTED
    for condition, result in matches.items():
        add("H4", f"FMR, {condition}", outcome, result, minimum, note)

    # H5. Reading: recall is pooled over the four model conditions. False positives
    # are counted at T0a too, where a finding would be a defect of C1.
    minimum = (20, 10)
    generated = table.under(*MODEL_CONDITIONS)
    recall = table.estimate(table.recall_units(generated, IDENTIFIER_TYPES, ("S2b",), "C1"))
    rates = {
        (detector, kind): table.estimate(
            table.false_positive_units(table.outputs, kind, detector)
        )
        for detector, kind in (("C1", "N2"), ("C1", "N1"), ("D1", "N1"))
    }
    outcome = INCONCLUSIVE
    if _enough(recall, minimum) and all(rates.values()):
        if recall.high < 0.80 or rates["C1", "N2"].events:
            outcome = REFUTED
        elif recall.low >= 0.80 and rates["C1", "N1"].value <= rates["D1", "N1"].value:
            outcome = SUPPORTED
    add("H5", "CDR(C1) on S2b, T0b to T3", outcome, recall, minimum)
    for (detector, kind), result in rates.items():
        add("H5", f"FPR({detector}) on {kind}, T0a to T3", outcome, result)
    return rows


def _enough(result: Estimate | None, minimum: tuple[int, int | None]) -> bool:
    n, documents = minimum
    return result is not None and result.n >= n and result.documents >= (documents or 0)


# --- Sensitivity analyses ------------------------------------------------------------------


def sensitivity_tables(
    outputs: list[Output], settings: Settings, thresholds: tuple[float, ...]
) -> dict[str, Table]:
    """The six pre-registered sensitivity analyses (section 12)."""
    tables = {
        "failed_as_removed": Table(outputs, replace(settings, failed_as_removed=True)),
        "without_marker_commentary": Table(
            [o for o in outputs if not o.marker_commentary], settings
        ),
    }
    if settings.threshold is not None:
        # One step of the grid, which may leave its bounds (0.05 to 0.50) but not zero.
        step = round(thresholds[1] - thresholds[0], 10)
        for label, value in (
            ("below", round(settings.threshold - step, 10)),
            ("above", round(settings.threshold + step, 10)),
        ):
            if value > 0:
                tables[f"threshold_{label}"] = Table(outputs, replace(settings, threshold=value))
    for model in sorted({o.model for o in outputs if o.model is not None}):
        tables[f"model_{model}"] = Table(
            [o for o in outputs if o.model in (None, model)], settings
        )
    tables["with_cards"] = Table(outputs, replace(settings, cards_count=True))
    tables["altered_as_client_data"] = Table(outputs, replace(settings, altered_counts=True))
    return tables


def failure_counts(outputs: Iterable[Output]) -> dict[str, dict]:
    """Failed outputs per model: above 20% in the pilot, the model is replaced (7.3)."""
    totals, failed = Counter(), Counter()
    for output in outputs:
        if output.model is not None:
            totals[output.model] += 1
            failed[output.model] += output.failure is not None
    return {
        model: {"failed": failed[model], "outputs": total, "share": failed[model] / total}
        for model, total in sorted(totals.items())
    }
