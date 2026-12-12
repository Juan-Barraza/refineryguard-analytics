"""M10 · backtest de pronóstico a horizonte fijo: entrenar hasta nov 2025 y pronosticar dic 2025–nov 2026.

La selección usa solo ventanas de desarrollo. Se reporta siempre el promedio de 12 meses (referencia del instructivo)
y el pronóstico cero (que en series intermitentes suele ganar en MAE sin servir para decidir).

Uso: python -m experiments.backtest --xlsx RUTA/Hackathon_Datos_Reto_de_Bodegas.xlsx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from app.forecasting.selection import METHODS, mae, select
from app.ingest.excel import DEV_END, load


def run(xlsx: str | Path) -> pd.DataFrame:
    ds = load(xlsx)
    cat = ds.catalog.set_index("id_material")
    rows = []
    for mid, g in ds.history.groupby("id_material"):
        if cat.loc[mid, "clase"] not in ("A", "B", "C"):
            continue
        y = g.sort_values("mes")
        dev = y.loc[y["mes"] <= DEV_END, "demanda"].to_numpy(float)
        test = y.loc[y["mes"] > DEV_END, "demanda"].to_numpy(float)
        chosen = select(dev)
        row = {"id_material": mid, "clase": cat.loc[mid, "clase"], "metodo_elegido": chosen}
        for name, f in METHODS.items():
            row[f"mae_{name}"] = mae(test, f(dev))
        row["mae_elegido"] = row[f"mae_{chosen}"]
        rows.append(row)
    return pd.DataFrame(rows)


def report(df: pd.DataFrame) -> str:
    cols = ["mae_promedio_12m", "mae_elegido", "mae_cero", "mae_ses_0.1", "mae_croston", "mae_sba", "mae_tsb"]
    t = df.groupby("clase")[cols].mean().round(4)
    t.insert(0, "n", df.groupby("clase").size())
    t["mejora_vs_12m_%"] = (100 * (1 - t["mae_elegido"] / t["mae_promedio_12m"])).round(1)
    picks = pd.crosstab(df["clase"], df["metodo_elegido"])
    return "\n".join([
        "# Backtest de pronóstico (M10)", "",
        "Entrenamiento dic 2021–nov 2025; prueba dic 2025–nov 2026 sin actualizar; selección con ventanas 24→12 y 36→12 de desarrollo.", "",
        "## MAE medio por clase", "", t.to_markdown(), "",
        "## Métodos elegidos", "", picks.to_markdown(), "",
        "Lectura: en C el MAE es un criterio válido. En A/B el pronóstico cero tiene el menor MAE y no sirve para decidir: "
        "allí el método se juzga por su efecto en servicio, faltantes y capital (experiments/validate.py).",
    ]) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    df = run(a.xlsx)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "backtest_por_material.csv", index=False, encoding="utf-8-sig")
    (out / "backtest.md").write_text(report(df), encoding="utf-8")
    print(f"backtest → {out/'backtest.md'}")


if __name__ == "__main__":
    main()
