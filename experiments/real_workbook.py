"""Run the fixed-horizon backtest on the private challenge workbook (local use only).

The workbook is private and must never be committed. Reports go to
experiments/reports/, which git ignores.

    python -m experiments.real_workbook /path/to/workbook.xlsx [--iterations 300] [--seed 42]

Needs openpyxl, which is not a runtime dependency of the service.
"""

import argparse
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import ceil

from app.reference import reference
from app.simulation.engine import Snapshot
from app.supply_risk.lead_time import Order, profile
from experiments.backtest import BacktestCase, HistoricalState, backtest, class_metrics
from experiments.report import write_report

TRAIN_MONTHS = 48
TEST_MONTHS = 12
CALIBRATION_MONTHS = 12


def _rows(workbook, sheet: str) -> list[dict]:
    rows = workbook[sheet].iter_rows(values_only=True)
    header = next(rows)
    return [dict(zip(header, row)) for row in rows if any(value is not None for value in row)]


def _day(value) -> date | None:
    return date.fromisoformat(str(value)[:10]) if value else None


def _month_end(first_of_month: date) -> date:
    following = (first_of_month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return following - timedelta(days=1)


def _arrival_month(promised: date, cutoff: date) -> int:
    """Month index (0 = first month after the cutoff) in which an open order is expected."""
    return max(0, ceil((promised - cutoff).days / 30) - 1)


def _state(item, history, orders, open_orders, cutoff_index: int, years: int) -> HistoricalState:
    """Stock, open orders, lead draws and reference policy known at the end of one month."""
    cutoff = _month_end(history[cutoff_index]["mes"])
    stock = int(history[cutoff_index]["stock_final"])
    consumed36 = sum(int(row["consumo"]) for row in history[max(0, cutoff_index - 35): cutoff_index + 1])
    pending = [
        (_arrival_month(order["promised"], cutoff), int(order["qty"]))
        for order in open_orders
        if order["issued"] <= cutoff and (order["received"] is None or order["received"] > cutoff)
    ]
    nominal = int(item["tiempo_entrega_dias"])
    lead = profile(orders, cutoff, supplier=item["id_proveedor"], material=item["id_material"], family=item["familia"])
    policy = reference(
        item["clase"], False, int(item["cantidad_instalada"]), consumed36, nominal, years,
        stock, sum(qty for _, qty in pending),
    )
    snapshot = Snapshot(
        (), stock, tuple(pending), lead.lead_days(nominal),
        unit_cost=Decimal(str(item["costo_unitario_cop"])), material_class=item["clase"],
    )
    return HistoricalState(snapshot, policy, nominal)


def load_cases(path: str) -> list[BacktestCase]:
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        catalog = {row["id_material"]: row for row in _rows(workbook, "Catalogo")}
        parameters = {row["id_material"]: row for row in _rows(workbook, "Parametros")}
        history = defaultdict(list)
        for row in _rows(workbook, "Historico_mensual"):
            history[row["id_material"]].append({**row, "mes": _day(row["mes"])})
        purchases = [
            {
                "material": row["id_material"], "supplier": row["id_proveedor"], "qty": row["cantidad_ordenada"],
                "issued": _day(row["fecha_emision"]), "promised": _day(row["fecha_prometida"]),
                "received": _day(row["fecha_recepcion"]),
            }
            for row in _rows(workbook, "Compras")
        ]
    finally:
        workbook.close()

    cases = []
    for code, item in catalog.items():
        if item["clase"] not in ("A", "B", "C") or item["tipo_codigo"] != "Existente":
            continue
        series = sorted(history[code], key=lambda row: row["mes"])
        assert len(series) == TRAIN_MONTHS + TEST_MONTHS, code
        orders = [
            Order(p["supplier"], p["material"], catalog[p["material"]]["familia"], p["issued"], p["promised"], p["received"])
            for p in purchases
        ]
        own = [p for p in purchases if p["material"] == code]
        years = int(parameters[code]["horizonte_anios"])
        cases.append(BacktestCase(
            code, tuple((row["mes"], int(row["demanda"])) for row in series),
            _state(item, series, orders, own, TRAIN_MONTHS - CALIBRATION_MONTHS - 1, years),
            _state(item, series, orders, own, TRAIN_MONTHS - 1, years),
        ))
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workbook")
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    cases = load_cases(args.workbook)
    results = [
        backtest(case, iterations=args.iterations, seed=args.seed, test_months=TEST_MONTHS,
                 calibration_months=CALIBRATION_MONTHS)
        for case in cases
    ]
    paths = write_report(results)
    print(f"{len(results)} materials; reports: {', '.join(str(p) for p in paths)}")
    for material_class, summary in sorted(class_metrics(results).items()):
        print(material_class, {k: v for k, v in summary.items() if not isinstance(v, (dict, list, tuple))})


if __name__ == "__main__":
    main()
