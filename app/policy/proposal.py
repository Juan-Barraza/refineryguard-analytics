"""Política propuesta: M1 (RCA con demanda), M2 (plazo real), M3 (PP por percentil), M5 (PP mínimo por pedido).

Convive con la referencia; en A/B nunca baja PP ni SM respecto a la referencia.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.policy.reference import ceil, rca_rule
from app.optimization.safety_stock import pp_quantile

ALL = ("M1", "M2", "M3", "M5")


@dataclass
class MaterialInput:
    cls: str
    new: bool
    installed: float
    lead_days: float
    years: int
    consumed36: float
    demand36: float
    lead_factor: float = 1.0           # factor P50 del proveedor (M2)
    event_p90: float = 1.0             # P90 del tamaño de pedidos no cero (M5)
    demand_dev: np.ndarray | None = None   # serie mensual para M3
    q: float | None = None             # percentil M3


@dataclass
class Proposal:
    rca: float
    pp: int
    sm: int
    ref_pp: int
    ref_sm: int
    reasons: list[str] = field(default_factory=list)


def propose(m: MaterialInput, use: tuple[str, ...] = ("M1", "M2", "M5")) -> Proposal | None:
    if m.cls not in ("A", "B", "C"):
        return None
    ref_rca = rca_rule(m.cls, m.new, m.installed, m.consumed36)
    ref_pp = max(1, ceil(ref_rca * m.lead_days / 360))
    ref_sm = max(ref_pp, ceil(ref_rca * m.years))
    reasons: list[str] = []

    base = m.consumed36
    if "M1" in use and not m.new and m.demand36 > m.consumed36:
        base = m.demand36
    rca = rca_rule(m.cls, m.new, m.installed, base)
    if rca > ref_rca + 1e-9:
        reasons.append("M1_RCA_DEMANDA")

    lead = m.lead_days * (m.lead_factor if "M2" in use else 1.0)
    pp = max(1, ceil(rca * lead / 360))
    if pp > max(1, ceil(rca * m.lead_days / 360)):
        reasons.append("M2_PLAZO_REAL")

    if "M3" in use and m.q is not None and m.demand_dev is not None and not m.new:
        months = max(1, ceil(lead / 30))
        pp3 = pp_quantile(m.demand_dev, months, m.q)
        if pp3 > pp:
            pp = pp3
            reasons.append("M3_PERCENTIL")
    if "M5" in use and m.cls in ("A", "B") and not m.new:
        pp5 = ceil(m.event_p90)
        if pp5 > pp:
            pp = pp5
            reasons.append("M5_TAMANO_PEDIDO")

    sm = max(pp, ceil(rca * m.years))
    if m.cls in ("A", "B"):
        if pp < ref_pp or sm < ref_sm:
            reasons.append("PROTECCION_AB_CONSERVADA")
        pp, sm = max(pp, ref_pp), max(sm, ref_sm)
    return Proposal(rca, pp, sm, ref_pp, ref_sm, reasons)


def event_p90(series: np.ndarray) -> float:
    nz = series[series > 0]
    return float(np.quantile(nz, 0.9)) if len(nz) else 1.0
