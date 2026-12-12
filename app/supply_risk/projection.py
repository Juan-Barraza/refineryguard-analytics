"""M4 (alerta sin stock físico) y M9 (probabilidad de necesidad antes de la siguiente llegada)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.optimization.safety_stock import prob_exceed
from app.policy.reference import ceil


@dataclass
class Risk:
    days_to_arrival: float
    expected_demand: float
    p_need: float
    alert: bool
    reason: str


def assess(stock: float, demand36: np.ndarray, next_arrival_days: float | None,
           lead_p90_days: float, oc_label: str | None = None) -> Risk:
    """`next_arrival_days`: días hasta la llegada estimada de la orden abierta más próxima (None si no hay)."""
    has_po = next_arrival_days is not None
    days = max(1.0, next_arrival_days if has_po else lead_p90_days)
    rate = float(np.mean(demand36)) if len(demand36) else 0.0
    expected = rate * days / 30
    p_need = prob_exceed(demand36, max(1, ceil(days / 30)), stock) if len(demand36) else 0.0
    alert = bool(has_po and stock < expected)
    reason = ""
    if alert:
        reason = (f"stock físico {stock:g}; la orden {oc_label} llegaría en ~{days:.0f} días; "
                  f"se esperan {expected:.1f} unidades antes")
    return Risk(days, expected, p_need, alert, reason)


def next_arrival(orders_open: pd.DataFrame, delay_p90: pd.Series, as_of: pd.Timestamp) -> pd.DataFrame:
    """Llegada estimada por orden abierta = fecha prometida + retraso P90 del proveedor (nunca antes de mañana)."""
    o = orders_open.copy()
    o["llegada_estimada"] = o["fecha_prometida"] + pd.to_timedelta(o["id_proveedor"].map(delay_p90).clip(lower=0), unit="D")
    o["llegada_estimada"] = o["llegada_estimada"].where(o["llegada_estimada"] > as_of, as_of + pd.Timedelta(days=1))
    o["dias_a_llegada"] = (o["llegada_estimada"] - as_of).dt.days
    return o
