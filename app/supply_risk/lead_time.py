"""M2 · plazo real por proveedor, medido solo con órdenes recibidas hasta `as_of`."""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_N = 10


def received_orders(orders: pd.DataFrame, catalog: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    rec = orders[orders["fecha_recepcion"].notna() & (orders["fecha_recepcion"] <= as_of)].copy()
    rec = rec.merge(catalog[["id_material", "tiempo_entrega_dias"]], on="id_material", how="left")
    rec["lead_real"] = (rec["fecha_recepcion"] - rec["fecha_emision"]).dt.days
    rec["factor"] = rec["lead_real"] / rec["tiempo_entrega_dias"]
    rec["delay"] = (rec["fecha_recepcion"] - rec["fecha_prometida"]).dt.days
    return rec


def supplier_profiles(orders: pd.DataFrame, catalog: pd.DataFrame, as_of: pd.Timestamp, min_n: int = MIN_N) -> pd.DataFrame:
    """Una fila por proveedor: n, factor P50/P90, % a tiempo, retraso P90 y si se usó el respaldo global."""
    rec = received_orders(orders, catalog, as_of)
    glob = {
        "factor_p50": rec["factor"].median(), "factor_p90": rec["factor"].quantile(0.9),
        "on_time_pct": 100 * (rec["delay"] <= 0).mean(), "delay_p90": rec["delay"].quantile(0.9),
    }
    rows = []
    for sup in sorted(catalog["id_proveedor"].unique()):
        g = rec[rec["id_proveedor"] == sup]
        if len(g) >= min_n:
            rows.append({"id_proveedor": sup, "n": len(g), "fallback": False,
                         "factor_p50": g["factor"].median(), "factor_p90": g["factor"].quantile(0.9),
                         "on_time_pct": 100 * (g["delay"] <= 0).mean(), "delay_p90": g["delay"].quantile(0.9)})
        else:
            rows.append({"id_proveedor": sup, "n": len(g), "fallback": True, **glob})
    return pd.DataFrame(rows).set_index("id_proveedor")


def factor_samples(orders: pd.DataFrame, catalog: pd.DataFrame, as_of: pd.Timestamp, min_n: int = MIN_N) -> dict[str, np.ndarray]:
    """Factores observados por proveedor (respaldo global) para muestrear plazos en la simulación."""
    rec = received_orders(orders, catalog, as_of)
    allf = rec["factor"].to_numpy()
    out = {}
    for sup in catalog["id_proveedor"].unique():
        f = rec.loc[rec["id_proveedor"] == sup, "factor"].to_numpy()
        out[sup] = f if len(f) >= min_n else allf
    return out
