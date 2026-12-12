"""Arma las entradas por material a una fecha `as_of`, usando solo información disponible hasta esa fecha."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.ingest.excel import Dataset, window
from app.policy.proposal import MaterialInput, event_p90
from app.supply_risk.lead_time import supplier_profiles

Q_SCENARIOS = {
    "ligero": {"B": 0.85, "A": 0.80, "C": 0.75},
    "medio": {"B": 0.90, "A": 0.85, "C": 0.80},
    "conservador": {"B": 0.95, "A": 0.90, "C": 0.85},
}


def material_table(ds: Dataset, as_of: pd.Timestamp) -> pd.DataFrame:
    cat = ds.catalog.set_index("id_material")
    par = ds.params.set_index("id_material")
    h36 = window(ds.history, as_of, 36)
    hall = ds.history[ds.history["mes"] <= as_of]
    agg = h36.groupby("id_material").agg(demanda36=("demanda", "sum"), consumo36=("consumo", "sum"),
                                         meses_faltante_36m=("faltante", lambda s: int((s > 0).sum())))
    prof = supplier_profiles(ds.orders, ds.catalog, as_of)
    t = cat[["clase", "tipo_codigo", "familia", "unidad", "cantidad_instalada", "tiempo_entrega_dias",
             "costo_unitario_cop", "id_proveedor"]].join(par[["horizonte_anios"]]).join(agg)
    t[["demanda36", "consumo36", "meses_faltante_36m"]] = t[["demanda36", "consumo36", "meses_faltante_36m"]].fillna(0)
    t = t.join(prof[["n", "fallback", "factor_p50", "factor_p90", "on_time_pct", "delay_p90"]], on="id_proveedor")
    t["lead_p50_dias"] = t["tiempo_entrega_dias"] * t["factor_p50"]
    t["lead_p90_dias"] = t["tiempo_entrega_dias"] * t["factor_p90"]
    t["series36"] = [h36.loc[h36["id_material"] == m, "demanda"].to_numpy(float) for m in t.index]
    t["series_all"] = [hall.loc[hall["id_material"] == m, "demanda"].to_numpy(float) for m in t.index]
    t["event_p90"] = [event_p90(s) for s in t["series36"]]
    return t


def material_input(r: pd.Series, q: float | None = None, years: int | None = None) -> MaterialInput:
    return MaterialInput(
        cls=r["clase"], new=r["tipo_codigo"] == "Nuevo", installed=float(r["cantidad_instalada"]),
        lead_days=float(r["tiempo_entrega_dias"]), years=int(years or r["horizonte_anios"]),
        consumed36=float(r["consumo36"]), demand36=float(r["demanda36"]), lead_factor=float(r["factor_p50"]),
        event_p90=float(r["event_p90"]), demand_dev=np.asarray(r["series_all"]), q=q,
    )
