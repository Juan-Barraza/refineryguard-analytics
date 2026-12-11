"""Monthly lost-sales simulation with common demand and per-order lead draws."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import ceil

import numpy as np

from app.simulation.metrics import CostAssumptions, Interval, annual_cost, interval

Pending = tuple[int, int]


def lead_to_months(days: int | float) -> int:
    """Approximate calendar lead time as 30-day months, with at least one month."""
    return max(1, ceil(days / 30))


@dataclass(frozen=True)
class Policy:
    pp: int
    sm: int


@dataclass(frozen=True)
class Snapshot:
    demand_history: tuple[int, ...]
    stock: int
    pending: tuple[Pending, ...]
    lead_days: tuple[int, ...]
    horizon_months: int = 12
    unit_cost: Decimal = Decimal(0)
    material_class: str = "C"
    costs: CostAssumptions = CostAssumptions()
    unobserved_monthly_mean: float = 0.0
    expedited_units: int = 0


@dataclass(frozen=True)
class Scenario:
    demand: tuple[int, ...]
    leads: tuple[int, ...]
    pending: tuple[Pending, ...] | None = None


@dataclass(frozen=True)
class SimResult:
    service: Interval | None
    shortage_months: Interval
    avg_stock: Interval
    inventory_value: Interval
    orders: Interval
    cost: Interval
    min_stock: int
    iterations: int


@dataclass(frozen=True)
class _Trial:
    service: float | None
    shortage_months: int
    avg_stock: float
    orders: int
    shortage_units: int
    min_stock: int


def _simulate(
    demand: Sequence[int], stock: int, pending: Sequence[Pending],
    policy: Policy, lead_for_order: Callable[[int], int],
) -> _Trial:
    pending = list(pending)
    delivered = shortage_months = order_count = 0
    balances = []
    for month, need in enumerate(demand):
        stock += sum(qty for arrival, qty in pending if arrival <= month)
        pending = [(arrival, qty) for arrival, qty in pending if arrival > month]
        used = min(stock, need)
        stock -= used
        delivered += used
        shortage_months += int(used < need)
        balances.append(stock)
        position = stock + sum(qty for _, qty in pending)
        if position <= policy.pp and policy.sm > position:
            pending.append((month + lead_for_order(order_count), policy.sm - position))
            order_count += 1

    total = sum(demand)
    return _Trial(
        delivered / total if total else None, shortage_months,
        sum(balances) / len(balances) if balances else 0.0, order_count,
        total - delivered, min(balances, default=stock),
    )


def _validate_inventory(stock: int, pending: Sequence[Pending], policy: Policy) -> None:
    if stock < 0 or any(qty < 0 for _, qty in pending):
        raise ValueError("stock and order quantities must be nonnegative")
    if not 1 <= policy.pp <= policy.sm:
        raise ValueError("policy must satisfy 1 <= pp <= sm")


def simulate(
    demand: Sequence[int], stock: int, pending: Sequence[Pending], pp: int, sm: int, lead_months: int,
) -> dict[str, float | int | None]:
    """Receive, serve demand, record balances, and then make the reorder decision."""
    policy = Policy(pp, sm)
    _validate_inventory(stock, pending, policy)
    if lead_months < 1 or any(need < 0 for need in demand):
        raise ValueError("lead must be positive and demand nonnegative")
    trial = _simulate(demand, stock, pending, policy, lambda _: lead_months)
    return {
        "service": trial.service, "shortage_months": trial.shortage_months,
        "avg_stock": trial.avg_stock, "orders": trial.orders,
    }


def sample_scenarios(
    snapshot: Snapshot, n: int = 300, seed: int = 42, *,
    actual_demand: Sequence[int] | None = None,
) -> tuple[Scenario, ...]:
    horizon = snapshot.horizon_months
    if n < 1 or horizon < 1 or not snapshot.lead_days:
        raise ValueError("positive iteration count, horizon, and a lead-time profile are required")
    if any(days < 0 for days in snapshot.lead_days):
        raise ValueError("lead days must be nonnegative")
    if actual_demand is not None and len(actual_demand) != horizon:
        raise ValueError("actual demand must cover the entire horizon")

    rng = np.random.default_rng(seed)
    shape = (n, horizon)
    if actual_demand is not None:
        demands = [tuple(actual_demand)] * n
    elif snapshot.demand_history:
        demands = rng.choice(snapshot.demand_history, size=shape).tolist()
    else:
        # Assumption for a new code: randomized rounding preserves the reference mean.
        average = snapshot.unobserved_monthly_mean
        whole = int(average)
        demands = (whole + rng.binomial(1, average - whole, size=shape)).tolist()

    month_leads = [lead_to_months(days) for days in snapshot.lead_days]
    leads = rng.choice(month_leads, size=shape).tolist()
    return tuple(Scenario(tuple(demand), tuple(order_leads)) for demand, order_leads in zip(demands, leads))


def run_monte_carlo(
    snapshot: Snapshot, policy: Policy, n: int = 300, seed: int = 42, *,
    scenarios: Sequence[Scenario] | None = None,
) -> SimResult:
    _validate_inventory(snapshot.stock, snapshot.pending, policy)
    if scenarios is None:
        scenarios = sample_scenarios(snapshot, n, seed)
    if not len(scenarios):
        raise ValueError("at least one scenario is required")

    trials = []
    values = []
    costs = []
    for scenario in scenarios:
        horizon = snapshot.horizon_months
        if len(scenario.demand) != horizon or len(scenario.leads) < horizon:
            raise ValueError("scenario must cover the entire horizon")
        if any(need < 0 for need in scenario.demand) or any(lead < 1 for lead in scenario.leads):
            raise ValueError("scenario leads must be positive and demand nonnegative")
        pending = snapshot.pending if scenario.pending is None else scenario.pending
        if scenario.pending is not None:
            _validate_inventory(snapshot.stock, pending, policy)
        trial = _simulate(scenario.demand, snapshot.stock, pending, policy, scenario.leads.__getitem__)
        trials.append(trial)
        values.append(float(Decimal(str(trial.avg_stock)) * snapshot.unit_cost))
        costs.append(float(annual_cost(
            avg_stock=trial.avg_stock, shortage_units=trial.shortage_units, orders=trial.orders,
            unit_cost=snapshot.unit_cost, material_class=snapshot.material_class,
            horizon_months=horizon, costs=snapshot.costs, expedited_units=snapshot.expedited_units,
        )))

    services = [trial.service for trial in trials if trial.service is not None]
    return SimResult(
        interval(services) if services else None,
        interval([trial.shortage_months for trial in trials]),
        interval([trial.avg_stock for trial in trials]),
        interval(values),
        interval([trial.orders for trial in trials]),
        interval(costs),
        min(trial.min_stock for trial in trials),
        len(trials),
    )
