"""Estimate lead time using only receipts known at the snapshot cutoff."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from math import ceil
from statistics import median
from typing import Literal

import numpy as np

ProfileLevel = Literal["supplier_material", "family", "global", "unavailable"]


@dataclass(frozen=True)
class Order:
    supplier: str
    material: str
    family: str
    issued_on: date
    promised_on: date
    received_on: date | None


@dataclass(frozen=True)
class LeadProfile:
    p50: float | None
    p90: float | None
    n: int
    level: ProfileLevel
    on_time_rate: float | None
    median_delay_days: float | None
    factors: tuple[float, ...]
    warnings: tuple[str, ...] = ()
    min_samples: int = 10  # Playbook assumption for a usable local profile.

    def lead_days(self, nominal_days: int) -> tuple[int, ...]:
        return tuple(ceil(nominal_days * factor) for factor in self.factors) or (nominal_days,)


def profile(
    orders: Iterable[Order], cutoff: date, *, supplier: str | None = None,
    material: str | None = None, family: str | None = None, min_samples: int = 10,
) -> LeadProfile:
    if min_samples < 1:
        raise ValueError("min_samples must be positive")
    receipts = [
        order for order in orders
        if order.received_on is not None
        and order.issued_on <= order.received_on <= cutoff
        and order.issued_on < order.promised_on
    ]
    local = [
        order for order in receipts
        if supplier is not None and material is not None
        and order.supplier == supplier and order.material == material
    ]
    family_receipts = [order for order in receipts if family is not None and order.family == family]
    if len(local) >= min_samples:
        selected, level = local, "supplier_material"
    elif len(family_receipts) >= min_samples:
        selected, level = family_receipts, "family"
    elif receipts:
        selected, level = receipts, "global"
    else:
        return LeadProfile(None, None, 0, "unavailable", None, None, (), ("NO_LEAD_PROFILE",), min_samples)

    actual = [(order.received_on - order.issued_on).days for order in selected]
    nominal = [(order.promised_on - order.issued_on).days for order in selected]
    delays = [lead - promised for lead, promised in zip(actual, nominal)]
    n = len(selected)
    warnings = ("SPARSE_LEAD_PROFILE",) if n < min_samples else ()
    return LeadProfile(
        float(np.percentile(actual, 50)), float(np.percentile(actual, 90)),
        n, level, sum(delay <= 0 for delay in delays) / n, median(delays),
        tuple(lead / promised for lead, promised in zip(actual, nominal)), warnings, min_samples,
    )
