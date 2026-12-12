import json
import os
from pathlib import Path
from typing import get_args

import pytest


if not (core_dir := os.environ.get("CORE_CONTRACTS_DIR")):
    pytest.skip("Set CORE_CONTRACTS_DIR to Core's contracts/v1 directory", allow_module_level=True)


import yaml
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.analysis import Action, Material, Priority
from app.schemas.assistant import ReasonCode
from tests.support import core_translation as translation


CORE_CONTRACTS = Path(core_dir)
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def core_schemas():
    spec = yaml.safe_load((CORE_CONTRACTS / "core.openapi.yaml").read_text(encoding="utf-8"))
    return spec["components"]["schemas"]


@pytest.fixture
def core_materials():
    paths = sorted((CORE_CONTRACTS / "fixtures").glob("material-detail*.json"))
    assert paths, f"No material-detail fixtures in {CORE_CONTRACTS / 'fixtures'}"
    return [read_json(path) for path in paths]


def schema_properties(schema, components):
    if "$ref" in schema:
        schema = components[schema["$ref"].rsplit("/", 1)[-1]]
    properties = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        properties.update(schema_properties(part, components))
    return properties


def test_core_material_fixtures_and_missing_fields(core_materials, core_schemas):
    fields = translation.REQUIRED_BY_ANALYTICS_NOT_IN_CORE_DTO
    assert fields == {"lead_days", "family", "consumed36"}
    assert fields.isdisjoint(schema_properties(core_schemas["MaterialDetail"], core_schemas))
    required = set(Material.model_json_schema()["required"])
    for detail in core_materials:
        material = translation.snapshot_from_core([detail])["materials"][0]
        assert required - material.keys() == {"lead_days"}
        assert fields.isdisjoint(material)
        assert material["code"] == detail["code"]
        assert material["material_class"] == detail["class"]
        assert material["new"] is detail["is_new"]
        assert material["stock"] == detail["stock_on_hand"]
        assert type(material["stock"]) is int
        assert material.get("installed") == detail["installed_quantity"]
        assert "installed" not in material or type(material["installed"]) is int
        unit_cost = detail.get("unit_cost_cop")
        assert material.get("unit_cost") == (str(unit_cost) if unit_cost is not None else None)
        assert material["supplier"] == (detail.get("supplier") or {}).get("id")


def test_translated_core_snapshot_is_accepted(core_materials, monkeypatch):
    orders = [{
        "id": "ORDER-EXAMPLE", "status": "PARTIALLY_RECEIVED", "supplier_id": "SUP-1",
        "issued_on": "2027-04-01", "promised_on": "2027-06-01", "revised_eta": "2027-07-01",
        "items": [
            {"material_code": "PART-STOCK", "quantity_ordered": 5, "quantity_received": 2},
            {"material_code": "PART-PLAN", "quantity_ordered": 2, "quantity_received": 0},
        ],
    }]
    plans = [{"plan_id": "PLAN-EXAMPLE", "quantity": 5, "needed_on": "2027-08-01", "status": "ACTIVE"}]
    stocked = {
        "code": "PART-STOCK", "class": "B", "is_new": False, "installed_quantity": 12.0,
        "stock_on_hand": 0.0, "unit_cost_cop": 5600, "supplier": {"id": "SUP-1"},
        "history": [{"month": "2027-04", "demand": 1.0, "consumption": None}],
        "open_orders": orders, "plans": plans,
    }
    planned = {
        **stocked, "code": "PART-PLAN", "class": "D", "history": [], "installed_quantity": None,
    }
    # The fixture translations are asserted above. Use invented identifiers in the live request.
    examples = [
        {**detail, "code": f"PART-DETAIL-{index}", "open_orders": [], "plans": []}
        for index, detail in enumerate(core_materials, start=1)
    ]
    snapshot = translation.snapshot_from_core([stocked, planned, *examples])
    assert snapshot["materials"][0]["history"] == [
        {"month": "2027-04-01", "demand": 1, "consumption": None},
    ]
    assert snapshot["materials"][0]["supplier"] == "SUP-1"
    assert "installed" not in snapshot["materials"][1]
    assert len({order["order_id"] for order in snapshot["orders"]}) == 2
    assert [order["quantity"] for order in snapshot["orders"]] == [3, 2]
    assert {order["promised_on"] for order in snapshot["orders"]} == {"2027-07-01"}
    assert [plan["material_code"] for plan in snapshot["plans"]] == ["PART-STOCK", "PART-PLAN"]
    assert len({plan["plan_id"] for plan in snapshot["plans"]}) == 2
    for material in snapshot["materials"]:
        material.update(lead_days=45, family="fixture-family", consumed36=0)
    request = {
        "schema_version": "1.0", "run_id": "translation-run", "snapshot_hash": "translation-snapshot",
        "as_of": "2027-05-01", "iterations": 5, **snapshot,
    }
    monkeypatch.setenv("ANALYTICS_TOKEN", "translation-test-token")
    response = TestClient(app).post(
        "/internal/v1/analyze", json=request, headers={"Authorization": "Bearer translation-test-token"},
    )
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [row["code"] for row in results] == [item["code"] for item in snapshot["materials"]]
    assert results[0]["action"] == "EXPEDITE"
    assert results[1]["action"] == "REVIEW_PLAN"


def test_fractional_stock_is_rejected(core_materials):
    with pytest.raises(ValueError, match="stock_on_hand.*whole"):
        translation.snapshot_from_core([{**core_materials[0], "stock_on_hand": 0.5}])


def test_core_recommendations_fixture_round_trips_shared_fields():
    fixture = read_json(CORE_CONTRACTS / "fixtures" / "recommendations.json")
    assert fixture["items"]
    assert "POLICY_WITHIN_TARGET" not in get_args(ReasonCode)
    for item in fixture["items"]:
        # Core can supply reasons of its own, so exercise the wire adapter directly.
        analytics_result = {
            "code": item["material_code"],
            "proposal": {"qty": item["quantity"]},
            "priority": {"HIGH": "HIGH", "NORMAL": "MEDIUM", "LOW": "LOW"}[item["priority"]],
            **{key: item[key] for key in ("action", "due_on", "reason_codes", "requires_technical", "simulation")},
        }
        mapped = translation.recommendation_from_result(analytics_result)
        assert mapped == {key: item[key] for key in (
            "material_code", "quantity", "priority", "action", "due_on", "reason_codes",
            "requires_technical", "simulation",
        )}


def test_result_uses_proposed_quantity_and_passes_through_simulation():
    results = read_json(FIXTURES / "response-analysis.json")["results"]
    by_code = {row["code"]: row for row in results}
    stocked = {**by_code["PART-A"], "reference": {"qty": 2}, "proposal": {"qty": 7}}
    mapped = translation.recommendation_from_result(stocked)
    assert mapped["quantity"] == 7
    assert mapped["simulation"] is stocked["simulation"] and mapped["simulation"] is not None
    assert translation.recommendation_from_result(by_code["PART-D"])["quantity"] == 0


def test_emitted_enums_are_supported_by_core(core_schemas):
    properties = core_schemas["Recommendation"]["properties"]
    action_enum = core_schemas[properties["action"]["$ref"].rsplit("/", 1)[-1]]["enum"]
    priority_enum = core_schemas[properties["priority"]["$ref"].rsplit("/", 1)[-1]]["enum"]
    base = {"code": "PART-ENUM", "proposal": None, "due_on": None, "reason_codes": [],
            "requires_technical": False, "simulation": None}
    for action in get_args(Action):
        for priority in get_args(Priority):
            mapped = translation.recommendation_from_result({**base, "action": action, "priority": priority})
            assert mapped["action"] == action and mapped["action"] in action_enum
            expected_priority = {"HIGH": "HIGH", "MEDIUM": "NORMAL", "LOW": "LOW"}[priority]
            assert mapped["priority"] == expected_priority and mapped["priority"] in priority_enum


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Core and Analytics declare different simulation shapes")
def test_non_null_simulation_pass_through_meets_core_schema(core_schemas):
    with_simulation = next(
        row for row in read_json(FIXTURES / "response-analysis.json")["results"] if row["simulation"]
    )
    mapped = translation.recommendation_from_result(with_simulation)
    required = set(core_schemas["Recommendation"]["properties"]["simulation"]["required"])
    assert required <= mapped["simulation"].keys()
