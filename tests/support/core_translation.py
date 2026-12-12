"""Test-only reference for the Core worker's v1 wire adapters."""

import hashlib
import json


# Required for the integration. Only lead_days has no Analytics schema default.
REQUIRED_BY_ANALYTICS_NOT_IN_CORE_DTO = frozenset({"lead_days", "family", "consumed36"})
PRIORITY_TO_CORE = {"HIGH": "HIGH", "MEDIUM": "NORMAL", "LOW": "LOW"}


def _whole_units(value: int | float, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < float("inf"):
        raise ValueError(f"{field} must be a nonnegative whole number")
    units = int(value)
    if units != value:
        raise ValueError(f"{field} must be a nonnegative whole number")
    return units


def _material_scoped_id(source_id: str, material_code: str) -> str:
    # One Core order or plan can contain several materials. Analytics IDs are snapshot-wide.
    pair = json.dumps([source_id, material_code], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(pair.encode("utf-8")).hexdigest()


def _material(detail: dict) -> dict:
    material = {
        "code": detail["code"],
        "material_class": detail["class"],
        "new": detail["is_new"],
        "stock": _whole_units(detail["stock_on_hand"], "stock_on_hand"),
        "supplier": (detail.get("supplier") or {}).get("id"),
        "history": [
            {
                "month": f"{row['month']}-01",
                "demand": _whole_units(row["demand"], "history.demand"),
                "consumption": (
                    None if row["consumption"] is None else _whole_units(row["consumption"], "history.consumption")
                ),
            }
            for row in detail["history"]
        ],
    }
    if detail["installed_quantity"] is not None:
        material["installed"] = _whole_units(detail["installed_quantity"], "installed_quantity")
    if detail.get("unit_cost_cop") is not None:
        material["unit_cost"] = str(_whole_units(detail["unit_cost_cop"], "unit_cost_cop"))
    return material


def _open_orders(detail: dict) -> list[dict]:
    code = detail["code"]
    orders = []
    for order in detail["open_orders"]:
        if order["status"] not in {"OPEN", "PARTIALLY_RECEIVED"}:
            continue
        pending = sum(
            item["quantity_ordered"] - item["quantity_received"]
            for item in order["items"] if item["material_code"] == code
        )
        if pending == 0:
            continue
        orders.append({
            "order_id": _material_scoped_id(order["id"], code),
            "material_code": code,
            "supplier": order["supplier_id"],
            "issued_on": order["issued_on"],
            "promised_on": order.get("revised_eta") or order["promised_on"],
            "quantity": _whole_units(pending, "open_orders.quantity"),
        })
    return orders


def snapshot_from_core(details: list[dict]) -> dict:
    """Project the DTOs into snapshot collections before the caller adds required context."""
    return {
        "materials": [_material(detail) for detail in details],
        "orders": [order for detail in details for order in _open_orders(detail)],
        "plans": [
            {
                "plan_id": _material_scoped_id(plan["plan_id"], detail["code"]),
                "material_code": detail["code"],
                "quantity": _whole_units(plan["quantity"], "plans.quantity"),
                "needed_on": plan["needed_on"],
                "cancelled": plan["status"] == "CANCELLED",
            }
            for detail in details for plan in detail["plans"] if plan["status"] != "EXECUTED"
        ],
    }


def recommendation_from_result(result: dict) -> dict:
    """Project the fields Analytics owns from a JSON MaterialResult."""
    proposal = result["proposal"]
    return {
        "material_code": result["code"],
        "action": result["action"],
        "quantity": proposal["qty"] if proposal is not None else 0,
        "due_on": result["due_on"],
        "priority": PRIORITY_TO_CORE[result["priority"]],
        "reason_codes": result["reason_codes"],
        "requires_technical": result["requires_technical"],
        "simulation": result["simulation"],
    }
