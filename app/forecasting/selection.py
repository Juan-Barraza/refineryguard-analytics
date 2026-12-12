"""Selección de método solo con ventanas del período de desarrollo (sin mirar la prueba)."""
from __future__ import annotations

import numpy as np

from app.forecasting.baseline import mean_last, zero
from app.forecasting.intermittent import croston, sba, tsb
from app.forecasting.ses import ses

METHODS = {
    "promedio_12m": lambda y: mean_last(y, 12),
    "promedio_48m": lambda y: float(np.mean(y)),
    "ses_0.1": lambda y: ses(y, 0.1),
    "ses_0.2": lambda y: ses(y, 0.2),
    "croston": croston,
    "sba": sba,
    "tsb": tsb,
    "cero": zero,
}
CANDIDATES = [m for m in METHODS if m != "cero"]


def mae(actual: np.ndarray, forecast: float) -> float:
    return float(np.mean(np.abs(np.asarray(actual, float) - forecast)))


def select(y_dev: np.ndarray, windows: tuple[tuple[int, int], ...] = ((24, 12), (36, 12))) -> str:
    """Elige el candidato con menor MAE medio en ventanas train→validación dentro de desarrollo."""
    scores = {}
    for name in CANDIDATES:
        errs = [mae(y_dev[tr:tr + va], METHODS[name](y_dev[:tr])) for tr, va in windows if tr + va <= len(y_dev)]
        scores[name] = float(np.mean(errs))
    return min(scores, key=scores.get)
