"""Fixed-horizon experiment using historical inventory states at each cutoff."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from statistics import mean

from app.forecasting.baseline import baseline
from app.forecasting.selection import DEFAULT_CANDIDATES, Selection, monthly_demand, select_method
from app.optimization.search import SearchResult, p90_policy, policy_for_settings, search_policy
from app.reference import RefResult, ceil_decimal
from app.simulation.engine import Policy, SimResult, Snapshot, run_monte_carlo, sample_scenarios
from app.simulation.metrics import COST_LEVELS


@dataclass(frozen=True)
class HistoricalState:
    """Stock, open receipts and lead draws known by the end of training only."""

    snapshot: Snapshot
    reference: RefResult
    nominal_lead_days: int


@dataclass(frozen=True)
class BacktestCase:
    code: str
    demand: tuple[tuple[date, int], ...]  # Observed requested demand; delivered use is separate.
    calibration: HistoricalState
    evaluation: HistoricalState


@dataclass(frozen=True)
class ErrorMetrics:
    mae: float
    bias: float
    annual_absolute_error: float


@dataclass(frozen=True)
class Sensitivity:
    cost_level: str
    excess_lead_reduction: int
    metrics: dict[str, SimResult]


@dataclass(frozen=True)
class BacktestResult:
    code: str
    material_class: str
    trained_through: date
    policy_calibration_through: date
    test_months: int
    seed: int
    iterations: int
    selection: Selection
    development_policy: SearchResult
    policies: dict[str, Policy]
    errors: dict[str, ErrorMetrics]
    sensitivity: tuple[Sensitivity, ...]
    warnings: tuple[str, ...]


def backtest(
    case: BacktestCase, *, iterations: int = 300, seed: int = 42, test_months: int = 12,
    calibration_months: int = 12,
) -> BacktestResult:
    ordered = sorted(case.demand)
    demand = monthly_demand(ordered)
    if min(test_months, calibration_months) < 1 or len(demand) <= test_months + calibration_months:
        raise ValueError("training, calibration, and holdout must each have observed months")
    if any(value < 0 for value in demand):
        raise ValueError("requested demand must be nonnegative")
    development, actual = demand[:-test_months], demand[-test_months:]
    train, calibration = development[:-calibration_months], development[-calibration_months:]
    selection = select_method(development)
    train_selection = select_method(train)
    dev_snapshot = replace(case.calibration.snapshot, demand_history=train, horizon_months=calibration_months)
    dev_scenarios = sample_scenarios(dev_snapshot, iterations, seed, actual_demand=calibration)
    development_policy = search_policy(
        dev_snapshot, case.calibration.reference, Decimal(str(train_selection.monthly_mean)) * 12,
        scenarios=dev_scenarios,
    )
    snapshot = replace(case.evaluation.snapshot, demand_history=development, horizon_months=test_months)
    if development_policy is None or snapshot.material_class != dev_snapshot.material_class:
        raise ValueError("backtesting requires a consistent stocked material class")

    ref = case.evaluation.reference
    reference = Policy(ref.pp, ref.sm)
    logistics = p90_policy(ref, snapshot.lead_days)
    chosen = development_policy.optimized
    optimized = reference
    if chosen.settings is not None:
        optimized = policy_for_settings(
            Decimal(str(selection.monthly_mean)) * 12, snapshot.lead_days, chosen.settings,
            minimum=reference if snapshot.material_class in ("A", "B") else None,
        )
    elif chosen.policy != development_policy.reference.policy:
        optimized = logistics
    policies = {"reference": reference, "p90": logistics, "optimized": optimized}

    errors = {}
    for method, predict in {"baseline": baseline, **DEFAULT_CANDIDATES}.items():
        prediction = predict(development)
        differences = [prediction - value for value in actual]
        errors[method] = ErrorMetrics(
            mean(abs(error) for error in differences), mean(differences), abs(sum(differences)),
        )

    sensitivity = []
    nominal = case.evaluation.nominal_lead_days
    for reduction in (0, 10, 20):
        factor = Decimal(reduction) / 100
        shorter = tuple(
            ceil_decimal(Decimal(lead) - max(0, lead - nominal) * factor) for lead in snapshot.lead_days
        )
        scenarios = sample_scenarios(replace(snapshot, lead_days=shorter), iterations, seed, actual_demand=actual)
        for level, assumptions in COST_LEVELS.items():
            priced = replace(snapshot, costs=assumptions)
            comparison = {
                name: run_monte_carlo(priced, policy, scenarios=scenarios) for name, policy in policies.items()
            }
            sensitivity.append(Sensitivity(level, reduction, comparison))

    primary = next(row.metrics for row in sensitivity if row.cost_level == "medium" and not row.excess_lead_reduction)
    base, proposed = primary["reference"], primary["optimized"]
    warnings = list(development_policy.warnings)
    if proposed.service is not None and proposed.service.p50 < development_policy.service_target:
        warnings.append("OPTIMIZED_TEST_SERVICE_BELOW_TARGET")
    if proposed.shortage_months.p90 > base.shortage_months.p90:
        warnings.append("OPTIMIZED_TEST_SHORTAGES_HIGHER")
    if proposed.cost.p50 > base.cost.p50:
        warnings.append("OPTIMIZED_TEST_COST_HIGHER")
    return BacktestResult(
        case.code, snapshot.material_class, ordered[-test_months - 1][0],
        ordered[-test_months - calibration_months - 1][0], test_months, seed, iterations,
        selection, development_policy, policies, errors, tuple(sensitivity), tuple(warnings),
    )


def class_metrics(results: Sequence[BacktestResult]) -> dict:
    """Macro-averages across materials, with service denominators reported separately."""
    grouped = defaultdict(list)
    for result in results:
        grouped[result.material_class].append(result)
    summary = {}
    for cl, materials in sorted(grouped.items()):
        methods = {}
        for method in materials[0].errors:
            errors = [row.errors[method] for row in materials]
            methods[method] = {
                "n": len(errors), "mae": mean(error.mae for error in errors),
                "bias": mean(error.bias for error in errors),
                "annual_absolute_error": mean(error.annual_absolute_error for error in errors),
            }
        comparisons = []
        for index, scenario in enumerate(materials[0].sensitivity):
            for policy in scenario.metrics:
                metrics = [row.sensitivity[index].metrics[policy] for row in materials]
                service = [item.service for item in metrics if item.service is not None]
                comparisons.append({
                    "cost_level": scenario.cost_level, "excess_lead_reduction": scenario.excess_lead_reduction,
                    "policy": policy, "service_n": len(service),
                    "service": _average_intervals(service),
                    "cost": _average_intervals([item.cost for item in metrics]),
                    "shortage_months": _average_intervals([item.shortage_months for item in metrics]),
                })
        summary[cl] = {"n": len(materials), "methods": methods, "comparisons": comparisons}
    return summary


def _average_intervals(intervals: Sequence) -> dict[str, float] | None:
    if not intervals:
        return None
    return {key: mean(getattr(item, key) for item in intervals) for key in ("p10", "p50", "p90")}
