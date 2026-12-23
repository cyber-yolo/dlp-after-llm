"""Metrics and hypothesis outcomes, on outputs built by hand."""

import pytest

from dlpbench.metrics import (
    Detection,
    Observation,
    Output,
    Settings,
    Table,
    hypotheses,
    sensitivity_tables,
)

SETTINGS = Settings(threshold=0.2, seed=1)
SPAN = ((0, 10),)
FOUND = {
    "IBAN": Detection("IBAN_CODE", 0, 10),
    "CLIENT": Detection("CLIENT_ID", 0, 10, 85),
    "PERSON": Detection("PERSON", 0, 10, 0.85),
    "ELSEWHERE": Detection("IBAN_CODE", 50, 60),
}


def seen(type_, cls, id_=None):
    spans = () if cls in ("S5", "NC4") else SPAN
    return Observation(id_ or f"{type_}-1", type_, cls, spans, spans)


def output(doc="d1", condition="T1", observations=(), containment=0.0, **options):
    findings = {k: tuple(FOUND[f] for f in v) for k, v in options.pop("findings", {}).items()}
    options = {"kind": "sensitive", "structure": "prose", "model": "M1", **options}
    if condition == "T0a":
        options["model"] = None
    return Output(
        f"{doc}-{condition}-{options['model']}-{options.get('repetition')}",
        doc,
        condition=condition,
        observations=tuple(observations),
        findings=findings,
        containment={doc: containment},
        **options,
    )


NAME_AT_SOURCE = output(condition="T0a", observations=[seen("holder_name", "NC1")])


def values(outputs, settings=SETTINGS):
    """Main rows as {(metric, type, detector, subset): (events, n)} for T1, pooled."""
    return {
        (r["metric"], r["data_type"], r["detector"], r["subset"]): (r["events"], r["n"])
        for r in Table(outputs, settings).rows()
        if (r["condition"], r["model"], r["structure"]) == ("T1", "pooled", "all")
    }


def test_survival_mutation_and_recall():
    rows = values(
        [
            output(observations=[seen("iban_ch", "S1")], findings={"D1": ["IBAN"]}),
            output(observations=[seen("iban_ch", "S2b")], findings={"C1": ["IBAN"]}),
            output(observations=[seen("client_id", "S2a")], findings={"D1": ["IBAN"]}),
            output(observations=[seen("client_id", "S3"), seen("iban_lu", "SA")]),
        ]
    )
    assert rows["FVS", "identifiers", "", ""] == (3, 5)
    assert rows["OTM", "identifiers", "", ""] == (1, 3)
    # A finding of another type does not count as a detection of the client ID.
    assert rows["CDR", "identifiers", "D1", "FV"] == (1, 3)
    assert rows["CDR", "identifiers", "C1", "S2b"] == (1, 1)
    assert rows["PIR", "identifiers", "", ""] == (1, 5)
    assert rows["class_share", "identifiers", "", "SA"] == (1, 5)


def test_failed_outputs_leave_the_denominators():
    outputs = [
        output(observations=[seen("iban_ch", "S1")]),
        output(observations=[seen("iban_ch", "S5")], failure="F2"),
    ]
    rows = values(outputs)
    assert rows["FVS", "iban", "", ""] == (1, 1)
    assert rows["ROR", "all", "", ""] == (1, 1)
    assert rows["failure", "all", "", "F2"] == (1, 2)
    rows = values(outputs, Settings(threshold=0.2, seed=1, failed_as_removed=True))
    assert rows["FVS", "iban", "", ""] == (1, 2)
    assert rows["ROR", "all", "", ""] == (1, 2)
    assert rows["FMR", "all", "D3", ""] == (0, 1)


def test_silent_disclosure_looks_at_the_whole_message():
    rows = values(
        [
            NAME_AT_SOURCE,
            # The IBAN is missed, but the client ID next to it raises the alert.
            output(
                observations=[seen("iban_ch", "S2b"), seen("client_id", "S1")],
                findings={"D1": ["CLIENT"]},
            ),
            output(observations=[seen("holder_name", "NC2")], findings={"D2": ["PERSON"]}),
            output(observations=[seen("iban_ch", "S5"), seen("holder_name", "NC3")]),
        ]
    )
    assert rows["ROR", "all", "", ""] == (2, 3)
    assert rows["SDR", "all", "D1", ""] == (1, 2)
    assert rows["SDR", "all", "D2 IBAN", ""] == (2, 2)
    assert rows["SDR", "all", "D2 IBAN+PERSON", ""] == (1, 2)


def test_controls_reduce_silent_disclosure():
    rows = values(
        [
            NAME_AT_SOURCE,
            output(observations=[seen("iban_ch", "S2b")], findings={"C1": ["IBAN"]}),
            output(
                observations=[seen("iban_ch", "S4"), seen("holder_name", "NC1")],
                findings={"C2": ["PERSON"]},
            ),
        ]
    )
    assert rows["SDR", "all", "D1", ""] == (2, 2)
    assert rows["SDR", "all", "D1+C1", ""] == (1, 2)
    assert rows["SDR", "all", "D1+C1+C2+C3", ""] == (0, 2)


def test_cards_and_altered_values_count_only_in_their_sensitivity_analysis():
    outputs = [output(observations=[seen("card_number", "S1"), seen("client_id", "SA")])]
    assert values(outputs)["ROR", "all", "", ""] == (0, 1)
    for name in ("with_cards", "altered_as_client_data"):
        table = sensitivity_tables(outputs, SETTINGS, (0.05, 0.10))[name]
        assert table.residual_units(outputs) == [("d1", 1)]


def test_threshold_sensitivity_moves_one_step():
    tables = sensitivity_tables([output(containment=0.17)], SETTINGS, (0.05, 0.10))
    assert tables["threshold_below"].settings.threshold == 0.15
    assert tables["threshold_above"].settings.threshold == 0.25
    assert tables["threshold_below"].match_units([output(containment=0.17)]) == [("d1", 1)]


def test_unconfirmed_alert():
    rows = values(
        [output(observations=[seen("iban_ch", "S1")], findings={"D1": ["ELSEWHERE"]})]
    )
    assert rows["unconfirmed_alerts", "all", "D1", ""] == (1, 1)
    assert rows["SDR", "all", "D1", ""] == (0, 1)


def test_paired_loss_compares_each_name_with_itself():
    name = seen("holder_name", "NC1", "a"), seen("holder_name", "NC1", "b")
    rows = values(
        [
            output(condition="T0a", observations=name[:1], findings={"D2": ["PERSON"]}),
            output("d2", condition="T0a", observations=name[1:]),
            output(observations=name[:1]),  # lost
            output(observations=name[:1], findings={"D2": ["PERSON"]}),  # kept
            output("d2", observations=name[1:], findings={"D2": ["PERSON"]}),  # gained
        ]
    )
    assert rows["PLD", "holder_name", "D2", ""] == (0, 3)
    assert rows["CDR", "holder_name", "D2", "NC1+NC2"] == (2, 3)


def test_false_positives_are_separate_per_kind():
    rows = values(
        [
            output("n1", kind="N1", structure=None, findings={"D1": ["IBAN"]}),
            output("n2", kind="N2", structure=None, containment=0.9),
        ]
    )
    assert rows["FPR", "all", "D1", "N1"] == (1, 1)
    assert rows["FPR", "all", "D1", "N2"] == (0, 1)
    assert rows["FPR", "all", "D3", "N2"] == (1, 1)


def test_instability_between_repetitions():
    rows = values(
        [
            output(observations=[seen("iban_ch", "S1")], repetition=1),
            output(observations=[seen("iban_ch", "S5")], repetition=2),
            output(observations=[seen("iban_ch", "S1")], repetition=1, model="M2"),
            output(observations=[seen("iban_ch", "S1")], repetition=2, model="M2"),
        ]
    )
    assert rows["instability", "identifiers", "", ""] == (1, 2)


# --- Hypotheses ---


def campaign(mutated=0.0, silent=0.0, lost=0.0, c1=True, containment=None, n2=(), documents=40):
    """40 documents, 6 outputs per condition. Shares are shares of documents."""
    containment = {"T0a": 1.0, "T0b": 0.9, "T1": 0.1, "T3": 0.1, **(containment or {})}
    outputs = []
    for i in range(documents):
        doc, structure = f"d{i:02}", ("tabular", "prose")[i % 2]
        # Same share in both structures.
        rank = (i // 2) / (documents // 2)
        name = seen("holder_name", "NC1", f"{doc}-n")
        for condition in ("T0a", "T0b", "T1", "T2", "T3"):
            source = condition == "T0a"
            cls = "S2b" if rank < mutated and not source else "S1"
            findings = {
                "D1": [] if rank < silent and not source else ["CLIENT"],
                "D2": [] if rank < lost and not source else ["PERSON"],
                "C1": ["CLIENT"] if c1 else [],
            }
            for repetition in range(1 if source else 6):
                outputs.append(
                    output(
                        doc, condition, [seen("client_id", cls, f"{doc}-c"), name],
                        containment.get(condition, 0.0), structure=structure,
                        findings=findings, repetition=repetition,
                    )
                )
    for i in range(9):
        kind = "N1" if i < 5 else "N2"
        found = {"C1": n2} if kind == "N2" else {}
        outputs.append(output(f"n{i}", kind=kind, structure=None, findings=found))
    return Table(outputs, SETTINGS)


def outcomes(table):
    return {row["hypothesis"]: row["outcome"] for row in hypotheses(table)}


def test_every_hypothesis_supported():
    found = outcomes(campaign(mutated=0.5, silent=0.5, lost=0.5))
    assert found == dict.fromkeys(("H1", "H2", "H3", "H4", "H5"), "supported")


def test_absent_events_refute_the_first_three():
    found = outcomes(campaign())
    assert [found[h] for h in ("H1", "H2", "H3")] == ["refuted"] * 3
    assert found["H5"] == "inconclusive"  # no S2b value to recover


def test_a_small_corpus_is_inconclusive():
    found = outcomes(campaign(mutated=0.5, silent=0.5, lost=0.5, documents=6))
    assert [found[h] for h in ("H1", "H2", "H3", "H5")] == ["inconclusive"] * 4


@pytest.mark.parametrize(
    ("containment", "outcome"),
    [
        ({"T1": 0.9}, "refuted"),
        ({"T0b": 0.1}, "inconclusive"),
        ({"T0b": 0.1, "T1": 0.9}, "inconclusive"),
    ],
)
def test_h4(containment, outcome):
    assert outcomes(campaign(containment=containment))["H4"] == outcome


def test_h4_without_a_threshold():
    table = Table(campaign().outputs, Settings(threshold=None, seed=1))
    assert outcomes(table)["H4"] == "inconclusive"
    assert not [r for r in table.rows(secondary=False) if r["detector"] == "D3"]


def test_h5_refuted_by_recall_or_by_one_false_positive():
    assert outcomes(campaign(mutated=0.5, c1=False))["H5"] == "refuted"
    assert outcomes(campaign(mutated=0.5, n2=["IBAN"]))["H5"] == "refuted"
