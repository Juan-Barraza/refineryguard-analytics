import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from app.reference import RefResult
from app.simulation.engine import Snapshot
from experiments.backtest import BacktestCase, HistoricalState, backtest, class_metrics
from experiments.report import REPORT_DIR, forecast_errors_path, write_report


def case(holdout):
    months = [date(2020 + i // 12, i % 12 + 1, 1) for i in range(60)]
    development = [0, 1, 0, 0] * 12
    reference = RefResult(Decimal(3), 1, 3, 0)
    snapshot = Snapshot((), 1, (), (30, 60), unit_cost=Decimal(12), material_class="B")
    state = HistoricalState(snapshot, reference, nominal_lead_days=30)
    return BacktestCase("demo-fastener", tuple(zip(months, development + holdout)), state, state)


def test_backtest_freezes_models_and_policy_before_holdout_and_reports_bad_results():
    normal = backtest(case([1, 0, 0, 0] * 3), iterations=4, seed=9)
    stress = backtest(case([20] * 12), iterations=4, seed=9)
    assert normal.selection == stress.selection
    assert normal.development_policy == stress.development_policy
    assert normal.policies == stress.policies
    assert stress.errors["baseline"].mae == 19.75
    assert stress.errors["baseline"].bias == -19.75
    assert stress.errors["baseline"].annual_absolute_error == 237
    assert "OPTIMIZED_TEST_SERVICE_BELOW_TARGET" in stress.warnings
    assert "baseline" in stress.errors and "ses" in stress.errors
    assert {(row.cost_level, row.excess_lead_reduction) for row in stress.sensitivity} == {
        (cost, reduction) for cost in ("low", "medium", "high") for reduction in (0, 10, 20)
    }
    assert all(set(row.metrics) == {"reference", "p90", "optimized"} for row in stress.sensitivity)
    assert class_metrics([normal, stress])["B"]["n"] == 2

    REPORT_DIR.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=REPORT_DIR) as scratch:
        csv_path, json_path, markdown_path = write_report([stress], Path(scratch))
        with csv_path.open(newline="", encoding="utf-8") as report:
            assert {row["policy"] for row in csv.DictReader(report)} == {"reference", "p90", "optimized"}
        output = json.loads(json_path.read_text(encoding="utf-8"))
        markdown = markdown_path.read_text(encoding="utf-8")
        error_csv_path = forecast_errors_path(Path(scratch))
        assert error_csv_path == csv_path.with_name("forecast_errors.csv")
        with error_csv_path.open(newline="", encoding="utf-8") as report:
            reader = csv.DictReader(report)
            assert reader.fieldnames == ["code", "class", "method", "mae", "bias", "annual_absolute_error"]
            rows = list(reader)
        assert len(rows) == len(stress.errors)
        assert {row["method"] for row in rows} == set(stress.errors)
        for row in rows:
            assert row["code"] == stress.code and row["class"] == stress.material_class
            errors = stress.errors[row["method"]]
            assert float(row["mae"]) == errors.mae
            assert float(row["bias"]) == errors.bias
            assert float(row["annual_absolute_error"]) == errors.annual_absolute_error
    assert output["materials"][0]["seed"] == 9
    assert output["classes"]["B"]["n"] == 1
    assert "assumption" in markdown.lower() and "OPTIMIZED_TEST_SERVICE_BELOW_TARGET" in markdown

    heading = "## Forecast error by class and method"
    assert heading in markdown
    error_table = markdown.split(heading, 1)[1]
    assert "| Class | Method | n | MAE | Bias | Annual absolute error |" in error_table
    assert "| B | baseline | 1 | 19.750 | -19.750 | 237.000 |" in error_table
    method_rows = [line for line in error_table.splitlines() if line.startswith("| B | ")]
    assert len(method_rows) == len(stress.errors)
    assert {line.split(" | ")[1] for line in method_rows} == set(stress.errors)
