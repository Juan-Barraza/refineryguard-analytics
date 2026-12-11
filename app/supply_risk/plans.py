"""Allocate virtual reserves for D/E plans without consuming inventory twice."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

PlanAction = Literal["ORDER", "ESCALATE", "REVIEW_LINKED_ORDER"]


@dataclass(frozen=True)
class Plan:
    plan_id: str
    quantity: int
    needed_on: date
    lead_days: int
    cancelled: bool = False
    linked_order_id: str | None = None


@dataclass(frozen=True)
class PlanReceipt:
    order_id: str
    quantity: int
    expected_on: date


@dataclass(frozen=True)
class PlanAllocation:
    plan_id: str
    stock: int
    receipts: int
    gap: int
    latest_start: date | None
    action: PlanAction | None
    linked_order_id: str | None = None


def latest_start(needed: date, lead_days: int, approval: int = 15, receipt: int = 5) -> date:
    """Offset by external lead and assumed internal SLAs, supplied independently."""
    if min(lead_days, approval, receipt) < 0:
        raise ValueError("lead and SLA days must be nonnegative")
    return needed - timedelta(days=lead_days + approval + receipt)


def allocate_plans(
    plans: Sequence[Plan], stock: int, receipts: Sequence[PlanReceipt], *,
    as_of: date | None = None, approval: int = 15, receipt: int = 5,
) -> tuple[PlanAllocation, ...]:
    if stock < 0 or any(item.quantity < 0 for item in [*plans, *receipts]):
        raise ValueError("inventory and plan quantities must be nonnegative")
    if len({order.order_id for order in receipts}) != len(receipts):
        raise ValueError("receipt order IDs must be unique")

    future_receipts = sorted(
        (order for order in receipts if as_of is None or order.expected_on >= as_of),
        key=lambda order: (order.expected_on, order.order_id),
    )
    remaining = [order.quantity for order in future_receipts]
    allocations = []
    for plan in sorted(plans, key=lambda item: (item.needed_on, item.plan_id)):
        if plan.cancelled:
            action = "REVIEW_LINKED_ORDER" if plan.linked_order_id else None
            allocations.append(PlanAllocation(plan.plan_id, 0, 0, 0, None, action, plan.linked_order_id))
            continue

        from_stock = min(plan.quantity, stock)
        stock -= from_stock
        gap = plan.quantity - from_stock
        for index, order in enumerate(future_receipts):
            if not gap or order.expected_on > plan.needed_on:
                break
            used = min(gap, remaining[index])
            remaining[index] -= used
            gap -= used
        from_receipts = plan.quantity - from_stock - gap

        deadline = latest_start(plan.needed_on, plan.lead_days, approval, receipt)
        expired = as_of is not None and (plan.needed_on < as_of or bool(gap and deadline < as_of))
        action = "ESCALATE" if expired else "ORDER" if gap else None
        allocations.append(PlanAllocation(
            plan.plan_id, from_stock, from_receipts, gap, deadline, action, plan.linked_order_id,
        ))
    return tuple(allocations)
