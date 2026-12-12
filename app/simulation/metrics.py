"""Agregación de resultados por clase con los indicadores de la sección 14 del instructivo."""
from __future__ import annotations

import pandas as pd


def by_class(per_material: pd.DataFrame) -> pd.DataFrame:
    """per_material: politica, clase, servicio (0–1 o NaN), meses_faltante, valor_medio_cop, ordenes."""
    g = per_material.groupby(["politica", "clase"])
    return pd.DataFrame({
        "materiales": g.size(),
        "servicio_mediano_%": g["servicio"].median() * 100,
        "servicio_medio_%": g["servicio"].mean() * 100,
        "meses_con_faltante": g["meses_faltante"].sum(),
        "capital_medio_MM": g["valor_medio_cop"].sum() / 1e6,
        "ordenes": g["ordenes"].sum(),
    }).round(2)
