from datetime import date

import pytest

from app.forecasting.baseline import baseline, ses
from app.forecasting.classify import adi_cv2
from app.forecasting.croston import croston
from app.forecasting.sba import sba
from app.forecasting.selection import monthly_demand, select_method
from app.forecasting.tsb import tsb


def test_flat_forecasts():
    assert baseline([48] + [2] * 12) == 2
    assert baseline([1, 3], window=2) == 2
    assert ses([2, 0, 4], 0.5) == 2.5


def test_intermittent_forecasts():
    demand = [0, 3, 0, 0, 0, 3, 0]
    assert croston(demand, 0.25) == pytest.approx(3 / 2.5)
    assert sba(demand, 0.25) == pytest.approx((3 / 2.5) * 0.875)
    assert 0 < tsb(demand + [0] * 12) < tsb(demand)
    assert all(method([0] * 48) == 0 for method in (baseline, ses, croston, sba, tsb))


def test_classification_math_and_insufficient_samples():
    assert adi_cv2([0, 2, 0, 6]) == {"adi": 2.0, "cv2": 0.25, "kind": "intermittent"}
    assert adi_cv2([1, 1, 1])["kind"] == "smooth"
    assert adi_cv2([0, 4, 0]) == {"adi": None, "cv2": None, "kind": "insufficient"}
    assert adi_cv2([0] * 48)["kind"] == "insufficient"


def test_selects_only_on_development_windows_and_keeps_baseline_score():
    development = [3] * 12 + [0] * 12 + [3] * 24
    frozen = []
    for holdout in ([3] * 12, [99] * 12):
        full_series = development + holdout
        frozen.append(select_method(full_series[:48], {"constant": lambda _: 3.0}))
    assert frozen[0] == frozen[1]
    assert frozen[0].method == "constant"
    assert frozen[0].monthly_mean == 3
    assert frozen[0].baseline_score > frozen[0].mae


def test_empty_and_zero_are_distinct_and_new_codes_have_no_mae():
    zero = select_method([0] * 48)
    assert (zero.state, zero.monthly_mean, zero.baseline_score) == ("ZERO_OBSERVED", 0, 0)
    assert select_method([]).state == "INSUFFICIENT"
    assert select_method([4, 0]).state == "INSUFFICIENT"
    new = select_method([], new_rca=6)
    assert (new.state, new.monthly_mean, new.mae, new.baseline_score) == ("NEW_CODE", 0.5, None, None)


def test_months_are_sorted_and_continuous_and_zero_is_observed():
    november = (date(2025, 11, 1), 1)
    december = (date(2025, 12, 1), 0)
    january = (date(2026, 1, 1), 2)
    assert monthly_demand([january, november, december]) == (1, 0, 2)
    for invalid in ([november, january], [november, december, december]):
        with pytest.raises(ValueError, match="unique and continuous"):
            monthly_demand(invalid)
