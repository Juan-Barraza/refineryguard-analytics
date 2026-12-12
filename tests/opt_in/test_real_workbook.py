"""Opt-in checks against the private challenge workbook (backlog items 2 and 3).

The workbook is private and must never be committed. Point RETO_XLSX at a local
copy to run these checks; without it, or without openpyxl, they are skipped:

    RETO_XLSX=/path/to/workbook.xlsx python -m pytest -q tests/opt_in

The workbook is the oracle for the reference policy (A01). The forecast
benchmark (A03) compares against figures kept in a git-ignored local file,
expected_benchmark.local.json, next to this module (or RETO_EXPECTED). No
figure derived from the challenge data is stored in the repository.
"""

import json
import os
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

import pytest

from app.forecasting.baseline import baseline, ses
from app.forecasting.selection import monthly_demand
from app.reference import reference

WORKBOOK = os.environ.get("RETO_XLSX")
if not WORKBOOK:
    pytest.skip("RETO_XLSX is not set", allow_module_level=True)
openpyxl = pytest.importorskip("openpyxl", reason="openpyxl is needed to read the workbook")

EXPECTED = Path(os.environ.get("RETO_EXPECTED") or Path(__file__).with_name("expected_benchmark.local.json"))
DEVELOPMENT_MONTHS = 48
TEST_MONTHS = 12


def _rows(book, sheet: str) -> list[dict]:
    rows = book[sheet].iter_rows(values_only=True)
    header = next(rows)
    return [dict(zip(header, row)) for row in rows if any(value is not None for value in row)]


@pytest.fixture(scope="module")
def book():
    workbook = openpyxl.load_workbook(WORKBOOK, read_only=True, data_only=True)
    try:
        yield {name: _rows(workbook, name) for name in ("Parametros", "Historico_mensual")}
    finally:
        workbook.close()


def test_reference_policy_matches_every_parameter_row(book):
    """A01: RCA within 1e-8; PP, SM and quantity exact; D/E have no policy."""
    checked = 0
    mismatches = []
    for row in book["Parametros"]:
        if row["clase"] in ("D", "E"):
            # Planned-demand classes have no reorder policy and empty policy columns.
            assert reference(row["clase"], False, 0, 0, 0, 1, 0, 0) is None, row["id_material"]
            continue
        result = reference(
            row["clase"],
            row["tipo_codigo"] == "Nuevo",
            int(row["cantidad_instalada"]),
            int(row["consumo_3_anios"]),
            int(row["tiempo_entrega_dias"]),
            int(row["horizonte_anios"]),
            int(row["stock_fisico"]),
            int(row["compras_pendientes"]),
        )
        checked += 1
        expected = (row["rata_anual"], row["punto_pedido"], row["stock_maximo"], row["cantidad_sugerida"])
        actual = (float(result.rca), result.pp, result.sm, result.qty)
        if abs(actual[0] - expected[0]) > 1e-8 or actual[1:] != tuple(int(v) for v in expected[1:]):
            mismatches.append((row["id_material"], actual, expected))
    assert checked > 0
    assert not mismatches, mismatches[:5]


def _fixed_horizon_errors(book) -> dict[str, dict]:
    """Per existing A/B/C material: MAE of both methods trained once on 48 months."""
    classes = {
        row["id_material"]: row["clase"]
        for row in book["Parametros"]
        if row["clase"] in ("A", "B", "C") and row["tipo_codigo"] == "Existente"
    }
    history = defaultdict(list)
    for row in book["Historico_mensual"]:
        if row["id_material"] in classes:
            # Forecast requested demand ("demanda"), not delivered consumption.
            history[row["id_material"]].append((date.fromisoformat(str(row["mes"])[:10]), int(row["demanda"])))

    errors = {}
    for material, rows in history.items():
        series = monthly_demand(rows)
        assert len(series) == DEVELOPMENT_MONTHS + TEST_MONTHS, material
        train, test = series[:DEVELOPMENT_MONTHS], series[DEVELOPMENT_MONTHS:]
        errors[material] = {
            "class": classes[material],
            "baseline": mean(abs(x - baseline(train)) for x in test),
            "ses": mean(abs(x - ses(train, 0.1)) for x in test),
        }
    return errors


@pytest.fixture(scope="module")
def expected():
    if not EXPECTED.exists():
        pytest.skip(f"No expected benchmark file at {EXPECTED.name}")
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def test_class_mae_benchmark(book, expected):
    """A03: mean of the per-material MAE by class, tolerance 1e-6."""
    errors = _fixed_horizon_errors(book)
    for material_class, targets in expected["class_mae"].items():
        members = [e for e in errors.values() if e["class"] == material_class]
        assert len(members) == targets["n"], material_class
        assert mean(e["baseline"] for e in members) == pytest.approx(targets["baseline"], abs=1e-6)
        assert mean(e["ses"] for e in members) == pytest.approx(targets["ses"], abs=1e-6)


def test_material_cases(book, expected):
    """A03: the individual materials named in the local expected file."""
    errors = _fixed_horizon_errors(book)
    for material, targets in expected["materials"].items():
        assert errors[material]["baseline"] == pytest.approx(targets["baseline"], abs=1e-9), material
