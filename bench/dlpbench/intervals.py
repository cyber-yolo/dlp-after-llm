"""Rates with their 95% confidence interval (protocol section 12).

The source document is the unit of resampling: values of one document, its
repetitions and its two models are not independent. A percentile bootstrap alone
is too narrow when few documents contribute an event, so a rare-event rule widens
it with a Clopper-Pearson interval that counts each document once.
"""

import math
import random
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache

RESAMPLES = 2000
LEVEL = 0.95
RARE_EVENT_DOCUMENTS = 10
MIN_CELL_OBSERVATIONS = 10

# One observation: its source document, and 1 for an event or 0 otherwise. A paired
# difference (metric PLD) can also be -1.
Unit = tuple[str, int]


@dataclass(frozen=True)
class Estimate:
    """A rate. `documents` counts those with at least one observation."""

    value: float
    low: float
    high: float
    events: int
    n: int
    documents: int
    widened: bool  # by the rare-event rule
    left_out: tuple[Hashable, ...] = ()  # cells under 10 observations


def estimate(
    units: Iterable[Unit], documents: Iterable[str], seed: int, paired: bool = False
) -> Estimate | None:
    """Ratio of sums over all observations. None without any observation.

    `documents` are all the source documents of the design, including those that
    contribute no observation: they are resampled too.
    """
    return _estimate({None: list(units)}, {None: list(documents)}, seed, paired, 1)


def balanced_estimate(
    cells: Mapping[tuple[str, str], Iterable[Unit]],
    documents: Mapping[str, Iterable[str]],
    seed: int,
    paired: bool = False,
) -> Estimate | None:
    """Unweighted mean of the rates of the (condition, structure) cells.

    `documents` maps each structure to its documents, resampled separately. Cells
    under 10 observations are left out and listed in the result.
    """
    return _estimate(
        {cell: list(units) for cell, units in cells.items()},
        {structure: list(ids) for structure, ids in documents.items()},
        seed,
        paired,
        MIN_CELL_OBSERVATIONS,
    )


def _estimate(cells, strata, seed, paired, minimum) -> Estimate | None:
    kept = {cell: units for cell, units in cells.items() if len(units) >= minimum}
    if not kept:
        return None
    order = [doc for stratum in sorted(strata, key=str) for doc in sorted(strata[stratum])]
    position = {doc: index for index, doc in enumerate(order)}
    if len(position) != len(order):
        raise ValueError("a document appears twice in the design")

    totals = []
    for units in kept.values():
        events, counts = [0] * len(order), [0] * len(order)
        for doc, value in units:
            events[position[doc]] += value
            counts[position[doc]] += 1
        totals.append((events, counts))
    everything = [unit for units in kept.values() for unit in units]
    value = _mean_rate([(sum(events), sum(counts)) for events, counts in totals])

    replicates = []
    sizes = tuple(len(list(strata[stratum])) for stratum in sorted(strata, key=str))
    for sample in _resamples(sizes, seed):
        rate = _mean_rate(
            [
                (sum(map(events.__getitem__, sample)), sum(map(counts.__getitem__, sample)))
                for events, counts in totals
            ]
        )
        if rate is not None:
            replicates.append(rate)
    replicates.sort()
    low = _percentile(replicates, (1 - LEVEL) / 2)
    high = _percentile(replicates, (1 + LEVEL) / 2)

    documents = len({doc for doc, _ in everything})
    with_event = len({doc for doc, event in everything if event == 1})
    with_non_event = len({doc for doc, event in everything if event != 1})
    rare = with_event < RARE_EVENT_DOCUMENTS or (
        not paired and with_non_event < RARE_EVENT_DOCUMENTS
    )
    if rare:
        exact_low, exact_high = clopper_pearson(max(value, 0.0) * documents, documents)
        low, high = min(low, exact_low), max(high, exact_high)
    return Estimate(
        value,
        low,
        high,
        events=sum(event for _, event in everything),
        n=len(everything),
        documents=documents,
        widened=rare,
        left_out=tuple(cell for cell in cells if cell not in kept),
    )


def _mean_rate(totals: Sequence[tuple[int, int]]) -> float | None:
    """Mean of the rates of the cells that hold an observation."""
    rates = [events / count for events, count in totals if count]
    return math.fsum(rates) / len(rates) if rates else None


@lru_cache(maxsize=16)
def _resamples(sizes: tuple[int, ...], seed: int) -> list[list[int]]:
    """Positions drawn with replacement within each stratum.

    The same draws serve every metric with the same design, which keeps the metrics
    comparable and the run reproducible in any order.
    """
    generator = random.Random(seed)
    samples = []
    for _ in range(RESAMPLES):
        sample, offset = [], 0
        for size in sizes:
            sample += generator.choices(range(offset, offset + size), k=size)
            offset += size
        samples.append(sample)
    return samples


def _percentile(ordered: Sequence[float], share: float) -> float:
    rank = share * (len(ordered) - 1)
    below = math.floor(rank)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (rank - below) * (ordered[above] - ordered[below])


def quartiles(values: Iterable[float]) -> tuple[float, float, float]:
    """First quartile, median and third quartile."""
    ordered = sorted(values)
    return tuple(_percentile(ordered, share) for share in (0.25, 0.5, 0.75))


def clopper_pearson(events: float, n: int) -> tuple[float, float]:
    """Clopper-Pearson 95% interval. `events` does not have to be an integer."""
    tail = (1 - LEVEL) / 2
    # Rounding of rate x n must not turn "every document" into slightly less.
    if math.isclose(events, n):
        events = n
    low = 0.0 if events <= 0 else _beta_quantile(tail, events, n - events + 1)
    high = 1.0 if events >= n else _beta_quantile(1 - tail, events + 1, n - events)
    return low, high


def _beta_quantile(share: float, a: float, b: float) -> float:
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if _beta_cdf(middle, a, b) < share:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _beta_cdf(x: float, a: float, b: float) -> float:
    """Regularised incomplete beta function, by its continued fraction."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    # The fraction converges quickly on this side only.
    if x > (a + 1) / (a + b + 2):
        return 1 - _beta_cdf(1 - x, b, a)
    front = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log1p(-x)
    ) / a
    tiny = 1e-300
    c, d = 1.0, 1 / (1 - (a + b) * x / (a + 1) or tiny)
    fraction = d
    for m in range(1, 1000):
        for term in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 / (1 + term * d or tiny)
            c = 1 + term / c or tiny
            fraction *= c * d
        if abs(c * d - 1) < 1e-14:
            break
    return front * fraction
