"""Generate the request and response examples with the local Analytics app."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


def invented_request() -> dict:
    return {
        "schema_version": "1.0",
        "run_id": "fixture-run-001",
        "as_of": "2027-05-01",
        "seed": 42,
        "iterations": 50,
        "horizon_months": 12,
        "mode": "operational",
        "snapshot_hash": "fixture-snapshot-001",
        "costs": {"order_cost": "250000"},
        "materials": [
            {
                "code": "PART-A", "material_class": "A", "family": "bearings", "supplier": "SUP-1",
                "installed": 20, "consumed36": 24, "lead_days": 60, "stock": 2, "unit_cost": "250000",
                "history": [
                    {"month": "2027-03-01", "demand": 1, "consumption": 1},
                    {"month": "2027-04-01", "demand": 2, "consumption": 2},
                ],
            },
            {
                "code": "PART-B", "material_class": "B", "family": "fittings", "supplier": "SUP-1",
                "installed": 10, "consumed36": 0, "lead_days": 90, "stock": 0, "unit_cost": "120000",
                "history": [
                    {"month": "2027-03-01", "demand": 1, "consumption": 0},
                    {"month": "2027-04-01", "demand": 1, "consumption": 0},
                ],
            },
            {"code": "PART-C", "material_class": "C", "lead_days": 30, "stock": 5, "unit_cost": "25000"},
            {
                "code": "PART-NEW", "material_class": "C", "new": True, "installed": 30,
                "lead_days": 30, "stock": 0, "unit_cost": "40000", "history": [],
            },
            {"code": "PART-D", "material_class": "D", "lead_days": 60, "stock": 2, "unit_cost": "500000"},
            {"code": "PART-E", "material_class": "E", "lead_days": 45, "stock": 0, "unit_cost": "78000"},
        ],
        "orders": [{
            "order_id": "ORDER-FIXTURE-1", "material_code": "PART-B", "supplier": "SUP-1",
            "issued_on": "2027-04-01", "promised_on": "2027-07-15", "quantity": 3,
        }],
        "plans": [{
            "plan_id": "PLAN-FIXTURE-1", "material_code": "PART-D", "needed_on": "2027-08-31", "quantity": 5,
        }],
    }


def main() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    request = invented_request()
    token = "fixture-test-token"
    with patch.dict(os.environ, {"ANALYTICS_TOKEN": token}), TestClient(app) as client:
        response = client.post("/internal/v1/analyze", json=request, headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        result = response.json()

    FIXTURES.mkdir(parents=True, exist_ok=True)
    for filename, payload in (("request-analysis.json", request), ("response-analysis.json", result)):
        data = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        (FIXTURES / filename).write_text(f"{data}\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
