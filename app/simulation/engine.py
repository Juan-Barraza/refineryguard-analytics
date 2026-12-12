"""Simulación mensual con las reglas del instructivo (sección 10).

Al inicio del mes se reciben las órdenes que llegan; se atiende la demanda sin arrastre de faltantes,
sin recepciones parciales ni reservas; al final del mes, si posición ≤ PP, se emite una orden por SM − posición
que llega en el mes techo(plazo/30), mínimo 1. El plazo de cada orden = TE × factor muestreado del proveedor.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.policy.reference import ceil


@dataclass
class SimResult:
    demand: float
    delivered: float
    shortage_months: int
    avg_stock: float
    orders: int

    @property
    def service(self) -> float | None:
        return self.delivered / self.demand if self.demand > 0 else None


def simulate(demand: np.ndarray, stock: float, pending: list[tuple[int, float]], pp: int, sm: int,
             lead_days: float, factors: np.ndarray) -> SimResult:
    """`pending`: [(mes_llegada, cantidad)] de órdenes abiertas al inicio. `factors`: secuencia común de factores."""
    pending = list(pending)
    delivered = 0.0
    shortage_months = 0
    stock_sum = 0.0
    orders = 0
    k = 0
    for t, need in enumerate(demand):
        stock += sum(q for a, q in pending if a <= t)
        pending = [(a, q) for a, q in pending if a > t]
        used = min(stock, need)
        stock -= used
        delivered += used
        shortage_months += int(used < need)
        stock_sum += stock
        position = stock + sum(q for _, q in pending)
        if position <= pp and sm > position:
            f = factors[k % len(factors)]
            k += 1
            pending.append((t + max(1, ceil(lead_days * f / 30)), sm - position))
            orders += 1
    assert stock >= 0
    return SimResult(float(np.sum(demand)), delivered, shortage_months, stock_sum / len(demand), orders)
