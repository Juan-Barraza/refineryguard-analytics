import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
ECHO_FIELDS = (
    "schema_version", "run_id", "as_of", "seed", "horizon_months", "iterations", "mode",
    "snapshot_hash",
)


@pytest.fixture
def request_body():
    return json.loads((FIXTURES / "request-analysis.json").read_text(encoding="utf-8"))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ANALYTICS_TOKEN", "fixture-test-token")
    return TestClient(app, headers={"Authorization": "Bearer fixture-test-token"})


def test_analysis_fixture_matches_response_and_echoes_request(client, request_body):
    response = client.post("/internal/v1/analyze", json=request_body)
    assert response.status_code == 200, response.text
    body = response.json()
    expected = json.loads((FIXTURES / "response-analysis.json").read_text(encoding="utf-8"))
    assert body == expected
    # Core must reject and discard responses with a different run_id or snapshot_hash.
    assert {key: body[key] for key in ECHO_FIELDS} == {
        key: request_body[key] for key in ECHO_FIELDS
    }

    results = {result["code"]: result for result in body["results"]}
    assert results["PART-B"]["action"] == "EXPEDITE"
    assert "OPEN_ORDER_LATE" in results["PART-B"]["reason_codes"]
    assert results["PART-NEW"]["forecast"]["state"] == "NEW_CODE"
    assert results["PART-D"]["action"] == "REVIEW_PLAN"


def test_analysis_fixture_is_deterministic(client, request_body):
    first = client.post("/internal/v1/analyze", json=request_body)
    second = client.post("/internal/v1/analyze", json=request_body)
    assert first.status_code == second.status_code == 200
    assert first.content == second.content


def test_analysis_fixture_rejects_unknown_schema_version(client, request_body):
    response = client.post("/internal/v1/analyze", json={**request_body, "schema_version": "2.0"})
    assert response.status_code == 422
    assert ["body", "schema_version"] in [error["loc"] for error in response.json()["detail"]]


def test_analysis_fixture_requires_bearer_token(client, request_body):
    response = TestClient(app).post("/internal/v1/analyze", json=request_body)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
