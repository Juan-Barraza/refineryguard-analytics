from fastapi.testclient import TestClient
import pytest

from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANALYTICS_TOKEN", "api-test-bearer")
    return TestClient(app, headers={"Authorization": "Bearer api-test-bearer"})


def request_body():
    return {
        "schema_version": "1.0", "run_id": "run-demo", "as_of": "2027-05-01",
        "seed": 42, "horizon_months": 3, "iterations": 20, "mode": "operational",
        "snapshot_hash": "invented-fixture",
        "costs": {"order_cost": "10", "service_targets": {"B": 0.94}},
        "materials": [{
            "code": "PART-B", "material_class": "B", "family": "fittings", "supplier": "supply-demo",
            "installed": 10, "consumed36": 0, "lead_days": 90, "stock": 0,
            "history": [{"month": "2027-04-01", "demand": 1, "consumption": 0}],
        }],
        "orders": [{
            "order_id": "open-demo", "material_code": "PART-B", "supplier": "supply-demo",
            "issued_on": "2027-04-01", "promised_on": "2027-07-15", "quantity": 3,
            "received_on": "2027-08-01",
        }],
        "plans": [],
    }


def test_analyze_uses_requested_demand_and_dated_receipts_and_is_idempotent(client):
    body = request_body()
    response = client.post("/internal/v1/analyze", json=body)
    assert response.status_code == 200, response.json()
    payload = response.json()
    assert payload["schema_version"] == "1.0"
    assert payload["snapshot_hash"] == body["snapshot_hash"]
    assert payload["run_id"] == body["run_id"]
    result = payload["results"][0]
    assert result["forecast"]["monthly_mean"] == 1.0
    assert result["risk"]["p"] == 1.0 and result["risk"]["first_window"] == 1
    assert result["reference"]["qty"] == 0
    assert result["action"] == "EXPEDITE"
    assert result["due_on"] == body["as_of"]
    assert "OPEN_ORDER_LATE" in result["reason_codes"]
    assert result["proposal"]["sm"] >= result["proposal"]["pp"] >= 1
    assert result["simulation"]["service_target"] == 0.94
    assert result["plan_actions"] == []
    assert payload == client.post("/internal/v1/analyze", json=body).json()


@pytest.mark.parametrize("variation", ["version", "gap", "duplicate_order", "future_history", "unknown_material"])
def test_analyze_rejects_incompatible_snapshots(client, variation):
    body = request_body()
    if variation == "version":
        body["schema_version"] = "2.0"
    elif variation == "gap":
        body["materials"][0]["history"].append({"month": "2027-02-01", "demand": 0})
    elif variation == "duplicate_order":
        body["orders"].append(body["orders"][0])
    elif variation == "future_history":
        body["materials"][0]["history"][0]["month"] = "2027-06-01"
    else:
        body["orders"][0]["material_code"] = "unknown"
    assert client.post("/internal/v1/analyze", json=body).status_code == 422


def test_analyze_requires_private_bearer(client):
    response = client.post("/internal/v1/analyze", json=request_body(), headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401


def test_new_and_unknown_demand_are_distinct(client):
    body = request_body()
    new = {**body["materials"][0], "new": True, "history": [], "installed": 72}
    body["materials"] = [new, {**new, "code": "PART-X", "new": False}]
    first, second = client.post("/internal/v1/analyze", json=body).json()["results"]
    assert first["forecast"]["state"] == "NEW_CODE"
    assert first["forecast"]["monthly_mean"] == 0.6 and first["forecast"]["mae"] is None
    assert second["forecast"]["state"] == "INSUFFICIENT"
    assert second["risk"]["p"] is None and second["simulation"] is None


def test_analyze_when_reference_calls_for_purchase(client):
    body = request_body()
    body["orders"] = []
    result = client.post("/internal/v1/analyze", json=body).json()["results"][0]
    assert result["action"] == "BUY"
    assert result["reference"]["qty"] > 0
