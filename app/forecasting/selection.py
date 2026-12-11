"""Select a flat forecast using only windows inside development history."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import isfinite
from statistics import mean
from typing import Literal

from app.forecasting.baseline import baseline, ses
from app.forecasting.croston import croston
from app.forecasting.sba import sba
from app.forecasting.tsb import tsb

ForecastState = Literal["OK", "ZERO_OBSERVED", "NEW_CODE", "INSUFFICIENT"]
Candidate = Callable[[Sequence[float]], float]
DEFAULT_CANDIDATES: Mapping[str, Candidate] = {
    "mean_48": lambda y: baseline(y, window=48),
    "ses": ses, "croston": croston, "sba": sba, "tsb": tsb,
}
DEVELOPMENT_WINDOWS = ((24, 12), (36, 12))


@dataclass(frozen=True)
class Selection:
    method: str | None
    monthly_mean: float | None
    mae: float | None
    baseline_score: float | None
    state: ForecastState


def monthly_demand(rows: Iterable[tuple[date, int]]) -> tuple[int, ...]:
    ordered = sorted(rows, key=lambda row: row[0])
    months = [day.year * 12 + day.month for day, _ in ordered]
    if any(right - left != 1 for left, right in zip(months, months[1:])):
        raise ValueError("demand months must be unique and continuous")
    return tuple(value for _, value in ordered)


def select_method(
    y: Sequence[float],
    candidates: Mapping[str, Candidate] | None = None,
    windows: Sequence[tuple[int, int]] = DEVELOPMENT_WINDOWS,
    *,
    new_rca: float | None = None,
) -> Selection:
    if new_rca is not None:
        return Selection("reference_rca", float(new_rca) / 12, None, None, "NEW_CODE")
    if not len(y):
        return Selection(None, None, None, None, "INSUFFICIENT")
    if any(not isfinite(value) or value < 0 for value in y):
        raise ValueError("demand must be finite and nonnegative")
    if any(train < 1 or validation < 1 for train, validation in windows):
        raise ValueError("development window lengths must be positive")

    folds = [(train, train + validation) for train, validation in windows if train + validation <= len(y)]
    if not any(y):
        score = 0.0 if folds else None
        return Selection("baseline", 0.0, score, score, "ZERO_OBSERVED")
    if not folds:
        return Selection("baseline", baseline(y), None, None, "INSUFFICIENT")

    methods = {"baseline": baseline}
    for name, predict in (DEFAULT_CANDIDATES if candidates is None else candidates).items():
        if name != "baseline":
            methods[name] = predict
    scores = {}
    for name, predict in methods.items():
        errors = []
        for train, end in folds:
            forecast = predict(y[:train])
            errors.extend(abs(actual - forecast) for actual in y[train:end])
        scores[name] = mean(errors)

    best = min(scores, key=scores.__getitem__)
    return Selection(best, methods[best](y), scores[best], scores["baseline"], "OK")
