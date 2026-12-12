"""Política de referencia del instructivo (secciones 5–7). No se modifica: es la línea base."""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil as _ceil

EPS = 1e-9


def ceil(x: float) -> int:
    return int(_ceil(x - EPS))


def rca_rule(cls: str, new: bool, installed: float, quantity36: float) -> float:
    """RCA del instructivo. `quantity36` es consumo (referencia) o demanda (M1) de 36 meses."""
    if new:
        return installed * 0.10
    used = quantity36 / 3
    floor = installed * 0.20
    if cls in ("A", "B"):
        return max(used, floor)
    return used if used > 0 else floor


@dataclass(frozen=True)
class Policy:
    rca: float
    pp_theoretical: float
    pp: int
    sm: int


def policy_from_rca(rca: float, lead_days: float, years: int) -> Policy:
    if years not in (1, 2):
        raise ValueError("years debe ser 1 o 2")
    pp_t = lead_days * rca / 360
    pp = max(1, ceil(pp_t))
    sm = max(pp, ceil(rca * years))
    return Policy(rca, pp_t, pp, sm)


def suggested_quantity(position: float, pp: int, sm: int) -> int:
    """Compra si posición ≤ PP; cantidad = máx(0, SM − posición)."""
    return int(max(0, sm - position)) if position <= pp else 0


def reference(cls: str, new: bool, installed: float, consumed36: float, lead_days: float, years: int) -> Policy | None:
    if cls not in ("A", "B", "C"):
        return None  # D/E: sin PP/SM permanente
    return policy_from_rca(rca_rule(cls, new, installed, consumed36), lead_days, years)
