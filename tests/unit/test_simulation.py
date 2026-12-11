from decimal import Decimal

from app.simulation.engine import Policy, Snapshot, run_monte_carlo, sample_scenarios, simulate
from app.simulation.metrics import CostAssumptions, annual_cost, interval


def test_playbook_simulation_and_receipt_order():
    base = simulate([1, 1, 1], 1, [], 1, 1, 2)
    alternative = simulate([1, 1, 1], 1, [], 1, 2, 2)
    assert base["shortage_months"] == alternative["shortage_months"] == 1
    assert base["service"] == alternative["service"] == 2 / 3
    assert simulate([0, 1, 1], 1, [], 1, 1, 2)["service"] == 0.5
    assert simulate([0, 1, 1], 1, [], 1, 2, 2)["service"] == 1.0
    pending = [(2, 3)]
    assert simulate([1, 0, 2], 0, pending, 1, 3, 2)["service"] == 2 / 3
    assert pending == [(2, 3)]


def test_bootstrap_keeps_physical_units_and_seed_reproduces_metrics():
    snapshot = Snapshot((0, 0, 0, 2), 1, (), (30, 90), horizon_months=6)
    scenarios = sample_scenarios(snapshot, 30, 42)
    assert scenarios == sample_scenarios(snapshot, 30, 42)
    assert scenarios != sample_scenarios(snapshot, 30, 43)
    assert {unit for path in scenarios for unit in path.demand} == {0, 2}
    assert {lead for path in scenarios for lead in path.leads} == {1, 3}
    result = run_monte_carlo(snapshot, Policy(1, 3), n=30)
    assert result == run_monte_carlo(snapshot, Policy(1, 3), scenarios=scenarios)
    assert result.min_stock >= 0
    assert 0 <= result.service.p10 <= result.service.p90 <= 1


def test_zero_demand_returns_null_service():
    assert simulate([0, 0], 0, [], 1, 2, 1)["service"] is None
    result = run_monte_carlo(Snapshot((0, 0), 0, (), (0,)), Policy(1, 2), n=3)
    assert result.service is None
    assert result.shortage_months.p50 == 0
    assert result.min_stock == 0


def test_cost_prorates_holding_and_keeps_discrete_costs():
    costs = CostAssumptions(order_cost=Decimal("5"))
    amount = annual_cost(
        avg_stock=2, shortage_units=1, orders=3, unit_cost=Decimal("10"),
        material_class="B", horizon_months=6, costs=costs, expedited_units=2,
    )
    assert amount == Decimal("122.00")
    assert interval([0, 5, 10]).p50 == 5
