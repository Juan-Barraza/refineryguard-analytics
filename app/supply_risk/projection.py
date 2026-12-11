"""Forecast shortages from physical balances and dated open receipts."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import TypedDict

import numpy as np

from app.supply_risk.lead_time import LeadProfile


@dataclass(frozen=True)
class OpenOrder:
    order_id: str
    quantity: int
    issued_on: date
    promised_on: date


class ShortageRisk(TypedDict):
    p: float
    first_window: int | None
    horizon_months: int


def receipt_window(days: int) -> int:
    """Convert days remaining to a zero-indexed 30-day arrival bucket."""
    return max(0, (days - 1) // 30)


def lead_paths_for_orders(
    orders: Sequence[OpenOrder], lead_profile: LeadProfile | Sequence[LeadProfile],
    as_of: date, n: int = 300, seed: int = 42,
) -> tuple[tuple[tuple[int, ...], ...], tuple[str, ...]]:
    if n < 1:
        raise ValueError("iterations must be positive")
    profiles = [lead_profile] * len(orders) if isinstance(lead_profile, LeadProfile) else lead_profile
    if len(profiles) != len(orders):
        raise ValueError("each open order needs its own profile")
    rng = np.random.default_rng(seed)
    columns = []
    warnings = set()
    for order, order_profile in zip(orders, profiles):
        age = (as_of - order.issued_on).days
        nominal = (order.promised_on - order.issued_on).days
        promised_remaining = (order.promised_on - as_of).days
        possible_leads = order_profile.lead_days(nominal)
        residuals = [lead - age for lead in possible_leads if lead > age]
        warnings.update(order_profile.warnings)
        if promised_remaining <= 0 and len(residuals) < order_profile.min_samples:
            # Assumption: defer to at least the next projected month if evidence is sparse.
            warnings.add("SPARSE_OVERDUE_RESIDUAL")
            draws = [max(31, int(np.ceil(np.percentile(possible_leads, 90))) - age)] * n
        else:
            draws = rng.choice(residuals or [promised_remaining], size=n).tolist()
        columns.append([receipt_window(max(remaining, promised_remaining)) for remaining in draws])
    paths = tuple(zip(*columns)) if columns else ((),) * n
    return paths, tuple(sorted(warnings))


def shortage_probability(
    stock: int, open_orders: Sequence[OpenOrder],
    demand_paths: Sequence[Sequence[int]], lead_paths: Sequence[Sequence[int]],
) -> ShortageRisk:
    if not len(demand_paths) or len(demand_paths) != len(lead_paths):
        raise ValueError("demand and receipt paths must have matching positive counts")
    horizon = len(demand_paths[0])
    if horizon == 0 or stock < 0 or any(order.quantity < 0 for order in open_orders):
        raise ValueError("positive horizon and nonnegative inventory are required")
    shortages = []
    for demand, arrivals in zip(demand_paths, lead_paths):
        if len(arrivals) != len(open_orders) or len(demand) != horizon:
            raise ValueError("each path must cover the demand horizon and all open orders")
        receipts: dict[int, int] = {}
        for order, arrival in zip(open_orders, arrivals):
            month = max(0, arrival)
            receipts[month] = receipts.get(month, 0) + order.quantity
        remaining = stock
        for month, need in enumerate(demand):
            remaining += receipts.get(month, 0) - need
            if remaining < 0:
                shortages.append(month + 1)
                break
    return {
        "p": len(shortages) / len(demand_paths),
        "first_window": min(shortages, default=None),
        "horizon_months": horizon,
    }
