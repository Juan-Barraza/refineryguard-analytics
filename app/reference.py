"""Reference reorder policy for stocked materials."""

from decimal import ROUND_CEILING, Decimal
from typing import NamedTuple


class RefResult(NamedTuple):
    rca: Decimal
    pp: int
    sm: int
    qty: int


def ceil_decimal(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def reorder_quantity(pp: int, sm: int, position: int) -> int:
    return max(0, sm - position) if position <= pp else 0


def reference(
    cl: str,
    new: bool,
    installed: int,
    consumed36: int,
    lead: int,
    years: int,
    stock: int,
    open_qty: int,
) -> RefResult | None:
    if cl not in ("A", "B", "C"):
        return None
    if years not in (1, 2):
        raise ValueError("years must be 1 or 2")

    installed_base = Decimal(str(installed))
    annual_use = Decimal(str(consumed36)) / 3
    floor = installed_base * Decimal("0.20")
    if new:
        rca = installed_base * Decimal("0.10")
    elif cl in ("A", "B"):
        rca = max(annual_use, floor)
    else:
        rca = annual_use if annual_use > 0 else floor

    pp = max(1, ceil_decimal(rca * Decimal(str(lead)) / 360))
    sm = max(pp, ceil_decimal(rca * years))
    position = stock + open_qty
    quantity = reorder_quantity(pp, sm, position)
    return RefResult(rca, pp, sm, quantity)
