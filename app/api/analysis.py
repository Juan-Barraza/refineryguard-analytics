"""Run stock analytics and plan reservations for an authorized Core snapshot."""

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from fastapi import APIRouter, Depends

from app.api.auth import require_token
from app.forecasting.selection import monthly_demand, select_method
from app.optimization.search import search_policy
from app.reference import reference, reorder_quantity
from app.schemas.analysis import (
    AnalysisRequest, AnalysisResponse, Material, MaterialPlan, MaterialResult, PlanActionResult,
    PolicyResult, RiskResult,
)
from app.schemas.assistant import ReasonCode
from app.simulation.engine import Snapshot, sample_scenarios
from app.supply_risk.lead_time import LeadProfile, Order, profile
from app.supply_risk.plans import Plan, PlanReceipt, allocate_plans
from app.supply_risk.projection import OpenOrder, lead_paths_for_orders, shortage_probability

router = APIRouter(prefix="/internal/v1", tags=["analysis"], dependencies=[Depends(require_token)])


@router.post("/analyze", response_model=AnalysisResponse, responses={401: {}})
def analyze(request: AnalysisRequest) -> AnalysisResponse:
    by_code = {material.code: material for material in request.materials}
    orders = [order for order in request.orders if not order.cancelled and order.issued_on <= request.as_of]
    history = [
        Order(
            order.supplier, order.material_code, by_code[order.material_code].family or "",
            order.issued_on, order.promised_on, order.received_on,
        )
        for order in orders if order.received_on is not None and order.received_on <= request.as_of
    ]
    outstanding = defaultdict(list)
    planned = defaultdict(list)
    for plan in request.plans:
        planned[plan.material_code].append(plan)
    suppliers = {}
    for order in orders:
        if order.received_on is None or order.received_on > request.as_of:
            outstanding[order.material_code].append(OpenOrder(
                order.order_id, order.quantity, order.issued_on, order.promised_on,
            ))
            suppliers[order.order_id] = order.supplier

    results = []
    for material in request.materials:
        open_orders = outstanding[material.code]
        if material.material_class in ("D", "E"):
            results.append(_planned(request, material, planned[material.code], open_orders))
            continue
        received = profile(
            history, request.as_of, supplier=material.supplier, material=material.code, family=material.family,
        )
        profiles = [
            profile(history, request.as_of, supplier=suppliers[order.order_id],
                    material=material.code, family=material.family)
            for order in open_orders
        ]
        results.append(_stocked(request, material, open_orders, profiles, received))

    return AnalysisResponse(
        **request.model_dump(include={
            "schema_version", "run_id", "as_of", "seed", "horizon_months",
            "iterations", "mode", "snapshot_hash",
        }),
        results=results,
    )


def _stocked(
    request: AnalysisRequest, material: Material, orders: list[OpenOrder],
    profiles: list[LeadProfile], lead: LeadProfile,
) -> MaterialResult:
    open_qty = sum(order.quantity for order in orders)
    ref = reference(
        material.material_class, material.new, material.installed, material.consumed36,
        material.lead_days, material.years, material.stock, open_qty,
    )
    history = monthly_demand((row.month, row.demand) for row in material.history)
    selected = select_method(history, new_rca=ref.rca if material.new else None)
    snapshot = Snapshot(
        demand_history=() if material.new else history, stock=material.stock, pending=(),
        lead_days=lead.lead_days(material.lead_days), horizon_months=request.horizon_months,
        unit_cost=material.unit_cost, material_class=material.material_class, costs=request.costs.assumptions(),
        unobserved_monthly_mean=selected.monthly_mean or 0.0,
    )
    reference_result = PolicyResult(pp=ref.pp, sm=ref.sm, qty=ref.qty)
    result = MaterialResult(
        code=material.code, forecast=selected, reference=reference_result, proposal=reference_result,
        action="BUY" if ref.qty else "NONE", priority="MEDIUM" if ref.qty else "LOW",
        due_on=request.as_of if ref.qty else None, reason_codes=[
            "REORDER_POINT_REACHED" if material.stock + open_qty <= ref.pp else "POSITION_ABOVE_PP",
        ],
    )
    if selected.monthly_mean is None:
        result.risk = RiskResult.from_profile(
            {"p": None, "first_window": None, "horizon_months": request.horizon_months}, lead, (),
        )
        result.reason_codes.append("NO_DEMAND_HISTORY")
        return result

    scenarios = sample_scenarios(snapshot, request.iterations, request.seed)
    arrivals, warnings = lead_paths_for_orders(orders, profiles, request.as_of, request.iterations, request.seed)
    projected = shortage_probability(material.stock, orders, [scenario.demand for scenario in scenarios], arrivals)
    result.risk = RiskResult.from_profile(projected, lead, warnings)
    paired = [
        replace(scenario, pending=tuple((month, order.quantity) for month, order in zip(path, orders)))
        for scenario, path in zip(scenarios, arrivals)
    ]
    result.simulation = search_policy(
        snapshot, ref, Decimal(str(selected.monthly_mean)) * 12,
        targets=request.costs.service_targets, scenarios=paired,
    )
    policy = result.simulation.optimized.policy
    result.proposal = PolicyResult(
        pp=policy.pp, sm=policy.sm,
        qty=reorder_quantity(policy.pp, policy.sm, material.stock + open_qty),
    )
    result.requires_technical = result.simulation.requires_technical
    first = projected["first_window"]
    if first is not None:
        result.reason_codes.append("PROJECTED_SHORTAGE")
    late = first is not None and any(
        month >= first and order.quantity > 0
        for path in arrivals for month, order in zip(path, orders)
    )
    if late:
        result.action, result.priority, result.due_on = "EXPEDITE", "HIGH", request.as_of
        result.reason_codes.append("OPEN_ORDER_LATE")
    elif first is not None and result.action == "BUY":
        result.priority = "HIGH"
    if not result.simulation.feasible:
        result.reason_codes.append("NO_FEASIBLE_POLICY")
    if (policy.pp, policy.sm) != (ref.pp, ref.sm):
        result.reason_codes.append("POLICY_CHANGE")
        if result.action == "NONE":
            result.action, result.priority, result.due_on = "REVIEW_POLICY", "MEDIUM", request.as_of
    elif result.action == "NONE" and first is not None:
        result.action, result.priority, result.due_on = "REVIEW_POLICY", "HIGH", request.as_of
    return result


def _planned(
    request: AnalysisRequest, material: Material, plans: list[MaterialPlan], orders: list[OpenOrder],
) -> MaterialResult:
    allocations = allocate_plans(
        [
            Plan(
                plan.plan_id, plan.quantity, plan.needed_on,
                material.lead_days if plan.lead_days is None else plan.lead_days,
                plan.cancelled, plan.linked_order_id,
            )
            for plan in plans
        ],
        material.stock,
        [PlanReceipt(order.order_id, order.quantity, order.promised_on) for order in orders],
        as_of=request.as_of, approval=request.approval_days, receipt=request.receipt_days,
    )
    actions = [
        PlanActionResult(
            plan_id=row.plan_id, action=row.action, qty=row.gap, due_on=row.latest_start or request.as_of,
            stock_reserved=row.stock, receipts_reserved=row.receipts, linked_order_id=row.linked_order_id,
        )
        for row in allocations if row.action is not None
    ]
    if not actions:
        return MaterialResult(code=material.code, reason_codes=["NO_PLAN_ACTION"])

    reasons: list[ReasonCode] = []
    if any(action.qty for action in actions):
        reasons.append("PLAN_GAP")
    escalated = any(action.action == "ESCALATE" for action in actions)
    if escalated:
        reasons.append("PLAN_DEADLINE_PASSED")
    if any(action.action == "REVIEW_LINKED_ORDER" for action in actions):
        reasons.append("CANCELLED_PLAN_LINKED_ORDER")
    return MaterialResult(
        code=material.code, action="REVIEW_PLAN", priority="HIGH" if escalated else "MEDIUM",
        due_on=min(action.due_on for action in actions), reason_codes=reasons, plan_actions=actions,
    )
