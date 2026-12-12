"""Export local experiment outputs from the same results that drive comparisons."""

import csv
import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from app.forecasting.selection import DEVELOPMENT_WINDOWS
from app.optimization.search import SERVICE_TARGETS
from app.simulation.metrics import COST_LEVELS
from experiments.backtest import BacktestResult, class_metrics

REPORT_DIR = Path(__file__).resolve().parent / "reports"


def forecast_errors_path(directory: Path = REPORT_DIR) -> Path:
    """Return the path to the per-material forecast error CSV."""
    return directory / "forecast_errors.csv"


def write_report(
    results: Sequence[BacktestResult], directory: Path = REPORT_DIR,
) -> tuple[Path, Path, Path]:
    """Write the reports and return the three backtest paths. See also forecast_errors_path."""
    directory.mkdir(parents=True, exist_ok=True)
    csv_path, json_path, markdown_path = (directory / f"backtest.{suffix}" for suffix in ("csv", "json", "md"))
    classes = class_metrics(results)
    assumptions = {
        "costs": {name: asdict(costs) for name, costs in COST_LEVELS.items()},
        "median_service_targets": SERVICE_TARGETS,
        "excess_lead_reduction_pct": [0, 10, 20],
        "lead_month_days": 30,
        "development_windows": DEVELOPMENT_WINDOWS,
        "forecast_parameters": {"baseline_window": 12, "mean_window": 48, "alpha": 0.1, "tsb_beta": 0.1},
        "method_version": "1.0",
    }
    payload = {"assumptions": assumptions, "materials": [asdict(row) for row in results], "classes": classes}
    json_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")

    columns = ["code", "class", "cost_level", "lead_reduction_pct", "policy", "seed", "iterations"]
    for metric in ("service", "cost", "shortage_months", "avg_stock", "orders"):
        columns.extend(f"{metric}_{percentile}" for percentile in ("p10", "p50", "p90"))
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for result in results:
            for scenario in result.sensitivity:
                for policy, metrics in scenario.metrics.items():
                    row = {
                        "code": result.code, "class": result.material_class, "cost_level": scenario.cost_level,
                        "lead_reduction_pct": scenario.excess_lead_reduction, "policy": policy,
                        "seed": result.seed, "iterations": result.iterations,
                    }
                    for metric in ("service", "cost", "shortage_months", "avg_stock", "orders"):
                        value = getattr(metrics, metric)
                        if value is not None:
                            row.update({f"{metric}_{key}": bound for key, bound in asdict(value).items()})
                    writer.writerow(row)

    error_columns = ["code", "class", "method", "mae", "bias", "annual_absolute_error"]
    with forecast_errors_path(directory).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=error_columns)
        writer.writeheader()
        for result in results:
            for method, errors in result.errors.items():
                writer.writerow({
                    "code": result.code,
                    "class": result.material_class,
                    "method": method,
                    **asdict(errors),
                })

    summary = [
        "# Fixed-horizon demand and inventory backtest", "",
        "Costs and service targets are experimental assumptions. Lead uses 30-day buckets.",
        "Lead reductions are scenarios. Forecasts are fractional expectations. Inventory moves in whole units.",
        "Policies share demand and order lead draws within each scenario.", "",
        "| Material | Class | Forecast | Holdout MAE | Reference service | P90 service | Optimized service | Warnings |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for result in results:
        comparison = next(
            row.metrics for row in result.sensitivity if row.cost_level == "medium" and not row.excess_lead_reduction
        )
        services = [
            "N/A" if item.service is None else f"{item.service.p50:.1%}" for item in comparison.values()
        ]
        method = result.selection.method
        fields = [result.code, result.material_class, method, f"{result.errors[method].mae:.3f}", *services,
                  ", ".join(result.warnings)]
        summary.append("| " + " | ".join(fields) + " |")
    summary.extend(["", "| Class | Materials | Mean baseline MAE |",
                    "| --- | ---: | ---: |"])
    for cl, metrics in classes.items():
        summary.append(f"| {cl} | {metrics['n']} | {metrics['methods']['baseline']['mae']:.3f} |")

    summary.extend([
        "", "## Forecast error by class and method", "",
        "| Class | Method | n | MAE | Bias | Annual absolute error |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for cl, metrics in classes.items():
        for method, errors in metrics["methods"].items():
            summary.append(
                f"| {cl} | {method} | {errors['n']} | {errors['mae']:.3f} | "
                f"{errors['bias']:.3f} | {errors['annual_absolute_error']:.3f} |"
            )
    markdown_path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    return csv_path, json_path, markdown_path
