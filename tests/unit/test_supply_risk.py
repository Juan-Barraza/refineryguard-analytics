from datetime import date, timedelta

import pytest

from app.supply_risk.lead_time import Order, profile
from app.supply_risk.projection import OpenOrder, lead_paths_for_orders, shortage_probability

CUTOFF = date(2026, 6, 10)


def historical_order(received_after=115, *, supplier="supply-a", material="part-a", family="family-a"):
    issue = CUTOFF - timedelta(days=180)
    return Order(supplier, material, family, issue, issue + timedelta(days=97),
                 issue + timedelta(days=received_after))


def test_profile_uses_cutoff_and_punctuality():
    historical = [historical_order()] * 10 + [historical_order(190)]
    result = profile(historical, CUTOFF, supplier="supply-a", material="part-a", family="family-a")
    assert (result.n, result.level, result.p50, result.p90) == (10, "supplier_material", 115, 115)
    assert result.on_time_rate == 0
    assert result.median_delay_days == 18
    assert result.factors == (115 / 97,) * 10


def test_profile_falls_back_by_family_then_global_with_warning():
    historical = [historical_order()] * 10
    assert profile(historical, CUTOFF, supplier="other", family="family-a").level == "family"
    fallback = profile(historical[:2], CUTOFF, family="unknown")
    assert fallback.level == "global" and fallback.n == 2
    assert "SPARSE_LEAD_PROFILE" in fallback.warnings
    assert profile([], CUTOFF).p90 is None


def test_late_order_has_stockout_before_arrival():
    orders = [OpenOrder("order-1", 3, CUTOFF - timedelta(days=5), CUTOFF + timedelta(days=65))]
    receipt_paths, warnings = lead_paths_for_orders(orders, profile([], CUTOFF), CUTOFF, n=300, seed=8)
    assert lead_paths_for_orders(orders, profile([], CUTOFF), CUTOFF, n=300, seed=8) == (receipt_paths, warnings)
    assert set(receipt_paths) == {(2,)}
    assert shortage_probability(0, orders, [(1, 0, 0)] * 300, receipt_paths) == {
        "p": 1.0, "first_window": 1, "horizon_months": 3,
    }
    assert shortage_probability(0, orders, [(0, 0, 3)] * 300, receipt_paths)["p"] == 0


def test_overdue_residual_is_conditioned_and_sparse_is_warned():
    overdue = OpenOrder("late", 3, CUTOFF - timedelta(days=100), CUTOFF - timedelta(days=20))
    ages = [historical_order(98)] * 10 + [historical_order(145)] * 10
    observed = profile(ages, CUTOFF, supplier="supply-a", material="part-a")
    paths, warnings = lead_paths_for_orders([overdue], observed, CUTOFF, n=3)
    assert paths == ((0,),) * 3
    assert warnings == ()
    paths, warnings = lead_paths_for_orders([overdue], profile([], CUTOFF), CUTOFF, n=3)
    assert paths == ((1,),) * 3
    assert "SPARSE_OVERDUE_RESIDUAL" in warnings


def test_projection_rejects_unmatched_paths():
    with pytest.raises(ValueError, match="matching"):
        shortage_probability(0, [], [(1,)], [])
