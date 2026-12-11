from decimal import Decimal

from app.optimization.search import search_policy
from app.reference import RefResult
from app.simulation.engine import Policy, Scenario, Snapshot, run_monte_carlo


def test_search_compares_reference_p90_and_optimized_on_identical_paths():
    snapshot = Snapshot((0, 1), 1, (), (30, 90), horizon_months=4, material_class="B")
    scenario = Scenario((0, 1, 1, 0), (2, 1, 3, 1))
    ref = RefResult(Decimal(6), 1, 1, 0)
    result = search_policy(snapshot, ref, Decimal(6), scenarios=(scenario,))
    assert result.reference.policy == Policy(1, 1)
    assert result.p90.policy == Policy(2, 2)
    assert result.reference.metrics.service.p50 == 0.5
    assert result.optimized.metrics.service.p50 == 1.0
    assert result.optimized.metrics == run_monte_carlo(snapshot, result.optimized.policy, scenarios=(scenario,))
    assert result.requires_technical
    assert result.frontier
    assert all(item.policy.pp >= 1 and item.policy.sm >= item.policy.pp for item in result.frontier)


def test_infeasible_service_keeps_reference_with_tradeoff():
    ref = RefResult(Decimal(12), 2, 4, 4)
    snapshot = Snapshot((3,), 0, (), (30,), horizon_months=2, material_class="A")
    result = search_policy(snapshot, ref, Decimal(12), scenarios=(Scenario((10, 10), (1, 1)),))
    assert not result.feasible
    assert result.optimized == result.reference
    assert result.tradeoff is not None
    assert result.tradeoff.policy.pp >= 2 and result.tradeoff.policy.sm >= 4
    assert "NO_FEASIBLE_POLICY" in result.warnings


def test_empty_demand_keeps_ab_protection_and_de_has_no_policy():
    reference = RefResult(Decimal(3), 2, 3, 0)
    snapshot = Snapshot((0,), 3, (), (30,), horizon_months=1, material_class="A")
    result = search_policy(snapshot, reference, Decimal(0), n=2)
    assert result.optimized.policy == Policy(2, 3)
    assert not result.requires_technical
    assert search_policy(snapshot, None, Decimal(0)) is None
