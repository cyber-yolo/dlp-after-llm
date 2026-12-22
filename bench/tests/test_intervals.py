"""Intervals of protocol section 12."""

import pytest

from dlpbench.intervals import balanced_estimate, clopper_pearson, estimate, quartiles

DOCUMENTS = [f"d{i:02}" for i in range(40)]


@pytest.mark.parametrize(
    ("events", "n", "low", "high"),
    [
        (0, 40, 0.0, 0.0881),  # the two figures quoted in the protocol
        (0, 18, 0.0, 0.1853),
        (40, 40, 0.9119, 1.0),
        (20, 40, 0.3380, 0.6620),
        (3.7, 40, 0.0241, 0.2270),  # Beta quantiles accept a non-integer count
    ],
)
def test_clopper_pearson(events, n, low, high):
    assert clopper_pearson(events, n) == pytest.approx((low, high), abs=1e-4)


def test_no_event_does_not_give_a_null_interval():
    result = estimate([(doc, 0) for doc in DOCUMENTS for _ in range(6)], DOCUMENTS, seed=1)
    assert (result.value, result.low, result.n, result.documents) == (0, 0, 240, 40)
    assert result.high == pytest.approx(0.0881, abs=1e-4)
    assert result.widened


def test_frequent_events_use_the_bootstrap_alone():
    units = [(doc, (i + j) % 2) for i, doc in enumerate(DOCUMENTS) for j in range(5)]
    result = estimate(units, DOCUMENTS, seed=1)
    assert not result.widened
    assert result.low < result.value < result.high


def test_documents_are_the_unit_of_resampling():
    """Values that always agree within a document carry no more than one value each."""
    one_each = [(doc, i % 2) for i, doc in enumerate(DOCUMENTS)]
    repeated = [unit for unit in one_each for _ in range(50)]
    once, often = (estimate(units, DOCUMENTS, seed=1) for units in (one_each, repeated))
    assert (once.low, once.high) == pytest.approx((often.low, often.high))


def test_same_seed_same_interval():
    units = [(doc, i % 3 == 0) for i, doc in enumerate(DOCUMENTS)]
    assert estimate(units, DOCUMENTS, seed=5) == estimate(units, DOCUMENTS, seed=5)


def test_nothing_observed():
    assert estimate([], DOCUMENTS, seed=1) is None


def test_balanced_mean_gives_each_cell_the_same_weight():
    strata = {"tabular": DOCUMENTS[:20], "prose": DOCUMENTS[20:]}
    cells = {
        ("T2", "tabular"): [(doc, 1) for doc in DOCUMENTS[:20] for _ in range(30)],
        ("T1", "prose"): [(doc, 0) for doc in DOCUMENTS[20:]],
        ("T1", "tabular"): [(DOCUMENTS[0], 1)] * 9,
    }
    result = balanced_estimate(cells, strata, seed=1)
    assert result.value == 0.5
    assert result.left_out == (("T1", "tabular"),)
    assert result.n == 620


def test_paired_difference_can_be_negative():
    units = [(doc, -1 if i < 12 else 0) for i, doc in enumerate(DOCUMENTS)]
    result = estimate(units, DOCUMENTS, seed=1, paired=True)
    assert result.value == pytest.approx(-0.3)
    assert result.low < 0
    # The rare-event rule counts a negative rate as 0.
    assert result.high >= 0.088


def test_quartiles():
    assert quartiles([4, 1, 3, 2, 5]) == (2, 3, 4)
