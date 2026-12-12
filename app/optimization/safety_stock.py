"""M3 · demanda durante el plazo a partir de bloques consecutivos del histórico de desarrollo."""
from __future__ import annotations

import numpy as np

from app.policy.reference import ceil


def lead_time_demand(y: np.ndarray, lead_months: int) -> np.ndarray:
    y = np.asarray(y, dtype=float)
    lead_months = max(1, int(lead_months))
    if len(y) < lead_months:
        return np.array([y.sum() * lead_months / max(len(y), 1)])
    return np.convolve(y, np.ones(lead_months), "valid")


def pp_quantile(y: np.ndarray, lead_months: int, q: float) -> int:
    return max(1, ceil(float(np.quantile(lead_time_demand(y, lead_months), q))))


def prob_exceed(y: np.ndarray, months: int, stock: float) -> float:
    """M9 · probabilidad de que la demanda en `months` meses supere `stock`."""
    w = lead_time_demand(y, months)
    return float((w > stock).mean())
