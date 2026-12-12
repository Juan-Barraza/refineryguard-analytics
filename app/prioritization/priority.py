"""M8 · índice de impacto operativo dentro de la clase. La clase (criticidad declarada) no se modifica."""
from __future__ import annotations

import pandas as pd

WEIGHTS = {"p_need": 0.35, "recuperacion": 0.25, "historial": 0.20, "exposicion": 0.10, "alerta": 0.10}
RANGES = {"p_need": (0.25, 0.45), "recuperacion": (0.15, 0.35), "historial": (0.10, 0.30),
          "exposicion": (0.05, 0.15), "alerta": (0.05, 0.15)}
CLASS_ORDER = {"B": 0, "A": 1, "C": 2, "D": 3, "E": 3}
LABELS = {"p_need": "probabilidad de necesidad", "recuperacion": "plazo de reposición largo",
          "historial": "faltantes recientes", "exposicion": "base instalada", "alerta": "alerta sin stock físico"}


def components(df: pd.DataFrame) -> pd.DataFrame:
    """df con columnas: clase, p_need, lead_p90_dias, meses_faltante_36m, cantidad_instalada, alerta."""
    c = pd.DataFrame(index=df.index)
    c["p_need"] = df["p_need"].clip(0, 1)
    c["recuperacion"] = (df["lead_p90_dias"] / 180).clip(0, 1)
    c["historial"] = (df["meses_faltante_36m"] / 6).clip(0, 1)
    c["exposicion"] = df.groupby("clase")["cantidad_instalada"].rank(pct=True).fillna(0)
    c["alerta"] = df["alerta"].astype(float)
    return c


def score(comp: pd.DataFrame, weights: dict[str, float] = WEIGHTS) -> pd.Series:
    total = sum(weights.values())
    return sum(comp[k] * w for k, w in weights.items()) / total


def rank(df: pd.DataFrame, weights: dict[str, float] = WEIGHTS) -> pd.DataFrame:
    comp = components(df)
    out = df.copy()
    out["indice"] = score(comp, weights)
    out["banda"] = pd.cut(out["indice"], [-1, 0.3, 0.6, 2], labels=["Baja", "Media", "Alta"]).astype(str)
    contrib = comp.mul(pd.Series(weights))
    out["factor_principal"] = contrib.idxmax(axis=1).map(LABELS)
    out["orden_clase"] = out["clase"].map(CLASS_ORDER)
    out = out.sort_values(["orden_clase", "indice"], ascending=[True, False])
    out["prioridad"] = range(1, len(out) + 1)
    return out.drop(columns="orden_clase")


def top_overlap(df: pd.DataFrame, k: int = 10) -> float:
    """Q02 · fracción mínima del top-k que se conserva al mover cada peso a los extremos de su rango."""
    base = set(rank(df).head(k).index)
    worst = 1.0
    for key, (lo, hi) in RANGES.items():
        for v in (lo, hi):
            w = dict(WEIGHTS, **{key: v})
            worst = min(worst, len(base & set(rank(df, w).head(k).index)) / k)
    return worst
