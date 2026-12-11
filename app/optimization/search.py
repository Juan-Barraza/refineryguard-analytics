"""Compare reorder policies under shared scenarios and explicit constraints."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

import numpy as np

from app.reference import RefResult, ceil_decimal
from app.simulation.engine import Policy, Scenario, SimResult, Snapshot, run_monte_carlo, sample_scenarios

# Experimental service targets, supplied by configuration when available.
SERVICE_TARGETS = {"A": 0.90, "B": 0.95, "C": 0.90}


@dataclass(frozen=True)
class Settings:
    years: int
    lead_percentile: int
    extra_units: int


@dataclass(frozen=True)
class Evaluation:
    policy: Policy
    metrics: SimResult
    settings: Settings | None = None


@dataclass(frozen=True)
class SearchResult:
    reference: Evaluation
    p90: Evaluation
    optimized: Evaluation
    frontier: tuple[Evaluation, ...]
    feasible: bool
    tradeoff: Evaluation | None
    service_target: float
    requires_technical: bool
    warnings: tuple[str, ...]


def _service(item: Evaluation) -> float:
    return -1.0 if item.metrics.service is None else item.metrics.service.p50


def _frontier(evaluations: Sequence[Evaluation]) -> tuple[Evaluation, ...]:
    ordered = sorted(evaluations, key=lambda item: (item.metrics.cost.p50, -_service(item)))
    frontier = []
    best_service = -2.0
    for item in ordered:
        if _service(item) > best_service:
            frontier.append(item)
            best_service = _service(item)
    return tuple(frontier)


def p90_policy(ref: RefResult, lead_days: Sequence[int]) -> Policy:
    lead = Decimal(str(np.percentile(lead_days, 90)))
    pp = max(ref.pp, ceil_decimal(ref.rca * lead / 360))
    return Policy(pp, max(pp, ref.sm))


def policy_for_settings(
    annual_demand: Decimal, lead_days: Sequence[int], settings: Settings, *,
    minimum: Policy | None = None,
) -> Policy:
    lead = Decimal(str(np.percentile(lead_days, settings.lead_percentile)))
    pp = max(minimum.pp if minimum else 1, ceil_decimal(annual_demand * lead / 360) + settings.extra_units)
    sm = max(pp, minimum.sm if minimum else 1, ceil_decimal(annual_demand * settings.years) + settings.extra_units)
    return Policy(pp, sm)


def search_policy(
    snapshot: Snapshot, ref: RefResult | None, annual_demand: Decimal, *,
    targets: Mapping[str, float] | None = None,
    n: int = 300, seed: int = 42, scenarios: Sequence[Scenario] | None = None,
) -> SearchResult | None:
    if ref is None or snapshot.material_class not in SERVICE_TARGETS:
        return None
    if not annual_demand.is_finite() or annual_demand < 0:
        raise ValueError("annual demand must be finite and nonnegative")
    target = targets.get(snapshot.material_class) if targets else None
    if target is None:
        target = SERVICE_TARGETS[snapshot.material_class]
    if not 0 <= target <= 1:
        raise ValueError("service target must be in [0, 1]")
    if scenarios is None:
        scenarios = sample_scenarios(snapshot, n, seed)
    preserve_protection = snapshot.material_class in ("A", "B")
    comparisons: dict[Policy, Evaluation] = {}

    def evaluate(policy: Policy, settings: Settings | None = None) -> Evaluation:
        if policy not in comparisons:
            comparisons[policy] = Evaluation(
                policy, run_monte_carlo(snapshot, policy, scenarios=scenarios), settings,
            )
        return comparisons[policy]

    reference = evaluate(Policy(ref.pp, ref.sm))
    logistics = evaluate(p90_policy(ref, snapshot.lead_days))
    for years, percentage, extra in product((1, 2), (50, 75, 90, 95), range(4)):
        settings = Settings(years, percentage, extra)
        policy = policy_for_settings(annual_demand, snapshot.lead_days, settings)
        if preserve_protection and (policy.pp < ref.pp or policy.sm < ref.sm):
            continue
        evaluate(policy, settings)

    eligible = [
        item for item in comparisons.values()
        if not preserve_protection or item.metrics.shortage_months.p90 <= reference.metrics.shortage_months.p90
    ]
    feasible = [item for item in eligible if _service(item) >= target]
    best = min(feasible, key=lambda item: (item.metrics.cost.p50, -_service(item)), default=reference)
    tradeoff = None if feasible else min(
        eligible, key=lambda item: (-_service(item), item.metrics.cost.p50),
    )
    return SearchResult(
        reference, logistics, best, _frontier(eligible), bool(feasible), tradeoff, target,
        preserve_protection and best.policy != reference.policy,
        () if feasible else ("NO_FEASIBLE_POLICY",),
    )
