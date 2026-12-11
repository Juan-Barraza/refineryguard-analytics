"""Simulation summaries and explicitly assumed costs."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

import numpy as np


@dataclass(frozen=True)
class CostAssumptions:
    # Playbook sensitivity assumptions, not observed purchase costs.
    holding_rate: Decimal = Decimal("0.20")
    shortage_a: Decimal = Decimal(5)
    shortage_b: Decimal = Decimal(10)
    shortage_c: Decimal = Decimal(2)
    order_cost: Decimal = Decimal(250_000)
    urgency_rate: Decimal = Decimal("0.25")


COST_LEVELS = {
    "low": CostAssumptions(Decimal("0.10"), Decimal(3), Decimal(5), Decimal(1),
                           Decimal(100_000), Decimal("0.10")),
    "medium": CostAssumptions(),
    "high": CostAssumptions(Decimal("0.30"), Decimal(10), Decimal(20), Decimal(3),
                            Decimal(500_000), Decimal("0.40")),
}


@dataclass(frozen=True)
class Interval:
    p10: float
    p50: float
    p90: float


def interval(values: Sequence[float]) -> Interval:
    low, median, high = np.percentile(values, [10, 50, 90])
    return Interval(float(low), float(median), float(high))


def annual_cost(
    *,
    avg_stock: float,
    shortage_units: int,
    orders: int,
    unit_cost: Decimal,
    material_class: str,
    horizon_months: int,
    costs: CostAssumptions,
    expedited_units: int = 0,
) -> Decimal:
    multiplier = {"A": costs.shortage_a, "B": costs.shortage_b, "C": costs.shortage_c}[material_class]
    holding = costs.holding_rate * Decimal(str(avg_stock)) * unit_cost * horizon_months / 12
    shortage = shortage_units * unit_cost * multiplier
    processing = orders * costs.order_cost
    urgency = expedited_units * unit_cost * costs.urgency_rate
    return (holding + shortage + processing + urgency).quantize(Decimal("0.01"))
