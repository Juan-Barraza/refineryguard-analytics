"""Validación por simulación del año de prueba (dic 2025–nov 2026) con información disponible a nov 2025.

Compara la referencia con cada ajuste por separado y con la combinación, usando la misma demanda real y los mismos
plazos aleatorios (números aleatorios comunes). Barre los escenarios de M3 (curva servicio–capital) y el horizonte (M6).

Uso: python -m experiments.validate --xlsx RUTA/Hackathon_Datos_Reto_de_Bodegas.xlsx [--reps 200] [--seed 42]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from app.ingest.excel import DEV_END, TEST_START, load
from app.policy.proposal import propose
from app.simulation.engine import simulate
from app.simulation.metrics import by_class
from app.supply_risk.lead_time import factor_samples
from app.supply_risk.plans import open_orders
from experiments.common import Q_SCENARIOS, material_input, material_table

STEPS = {
    "referencia": (),
    "+M1": ("M1",),
    "+M2": ("M2",),
    "+M5": ("M5",),
    "+M3 medio": ("M3",),
    "combinada (M1+M2+M5)": ("M1", "M2", "M5"),
    "combinada + M3 medio": ("M1", "M2", "M5", "M3"),
}


def run(xlsx: str | Path, reps: int = 200, seed: int = 42) -> tuple[pd.DataFrame, dict]:
    ds = load(xlsx)
    t = material_table(ds, DEV_END)          # solo información hasta nov 2025
    t = t[t["clase"].isin(["A", "B", "C"]) & (t["tipo_codigo"] == "Existente")]
    test = ds.history[ds.history["mes"] >= TEST_START]
    start_stock = ds.history[ds.history["mes"] == DEV_END.replace(day=1)].set_index("id_material")["stock_final"]
    oo = open_orders(ds.orders, DEV_END)
    fac = factor_samples(ds.orders, ds.catalog, DEV_END)

    variants: dict[str, dict[str, tuple[int, int]]] = {k: {} for k in STEPS}
    for sc, qs in Q_SCENARIOS.items():
        variants[f"curva M3 {sc}"] = {}
    variants["combinada + M3 medio · horizonte 1"] = {}
    variants["combinada + M3 medio · horizonte 2"] = {}
    for mid, r in t.iterrows():
        q = Q_SCENARIOS["medio"][r["clase"]]
        for name, use in STEPS.items():
            p = propose(material_input(r, q=q), use) if use else propose(material_input(r), ())
            variants[name][mid] = (p.ref_pp, p.ref_sm) if not use else (p.pp, p.sm)
        for sc, qs in Q_SCENARIOS.items():
            p = propose(material_input(r, q=qs[r["clase"]]), ("M1", "M2", "M5", "M3"))
            variants[f"curva M3 {sc}"][mid] = (p.pp, p.sm)
        for y in (1, 2):
            p = propose(material_input(r, q=q, years=y), ("M1", "M2", "M5", "M3"))
            variants[f"combinada + M3 medio · horizonte {y}"][mid] = (p.pp, p.sm)

    rows = []
    for i, (mid, r) in enumerate(t.iterrows()):
        demand = test.loc[test["id_material"] == mid, "demanda"].to_numpy(float)
        f_sup = fac[r["id_proveedor"]]
        po = oo[oo["id_material"] == mid]
        for rep in range(reps):
            rng = np.random.default_rng([seed, i, rep])              # mismos números para todas las políticas
            draws = rng.choice(f_sup, size=40)
            pending = []
            for j, (_, o) in enumerate(po.iterrows()):               # llegada estimada sin usar recepciones futuras
                arr_day = o["fecha_emision"] + pd.Timedelta(days=float(r["tiempo_entrega_dias"] * draws[j]))
                month = (arr_day.year - TEST_START.year) * 12 + arr_day.month - TEST_START.month
                pending.append((max(0, month), float(o["cantidad_ordenada"])))
            seq = draws[len(po):]
            for name, params in variants.items():
                pp, sm = params[mid]
                res = simulate(demand, float(start_stock[mid]), pending, pp, sm, float(r["tiempo_entrega_dias"]), seq)
                rows.append((name, mid, r["clase"], rep, res.service, res.shortage_months, res.avg_stock, res.orders,
                             r["costo_unitario_cop"], pp, sm))
    sim = pd.DataFrame(rows, columns=["politica", "id_material", "clase", "rep", "servicio", "meses_faltante",
                                      "stock_medio", "ordenes", "costo", "pp", "sm"])
    per_mat = sim.groupby(["politica", "id_material", "clase"]).agg(
        servicio=("servicio", "mean"), meses_faltante=("meses_faltante", "mean"), stock_medio=("stock_medio", "mean"),
        ordenes=("ordenes", "mean"), costo=("costo", "first"), pp=("pp", "first"), sm=("sm", "first")).reset_index()
    per_mat["valor_medio_cop"] = per_mat["stock_medio"] * per_mat["costo"]
    hist_dev = ds.history[(ds.history["mes"] >= pd.Timestamp("2024-12-01")) & (ds.history["mes"] <= DEV_END)]
    d_prev = hist_dev.merge(ds.catalog[["id_material", "clase"]]).groupby("clase")["demanda"].sum()
    d_test = test.merge(ds.catalog[["id_material", "clase"]]).groupby("clase")["demanda"].sum()
    # Rango entre repeticiones de los meses con faltante por clase (P10–P90)
    tot = sim.groupby(["politica", "clase", "rep"])["meses_faltante"].sum().groupby(["politica", "clase"])
    band = pd.DataFrame({"faltante_p10": tot.quantile(0.1), "faltante_p90": tot.quantile(0.9)})
    info = {"reps": reps, "seed": seed, "materiales": len(t),
            "cambio_demanda_%": (100 * (d_test / d_prev - 1)).round(1).to_dict(), "banda": band}
    return per_mat, info


def report(per_mat: pd.DataFrame, info: dict) -> str:
    cls = by_class(per_mat).join(info["banda"])
    order = list(STEPS) + [f"curva M3 {s}" for s in Q_SCENARIOS] + \
        ["combinada + M3 medio · horizonte 1", "combinada + M3 medio · horizonte 2"]
    def block(names):
        sub = cls.loc[[n for n in names if n in cls.index.get_level_values(0)]]
        return sub.reset_index().to_markdown(index=False)
    total = per_mat.groupby("politica").agg(meses_con_faltante=("meses_faltante", "sum"),
                                            capital_medio_MM=("valor_medio_cop", lambda s: s.sum() / 1e6),
                                            ordenes=("ordenes", "sum")).reindex(order).round(1)
    lines = [
        "# Validación por simulación — año de prueba dic 2025–nov 2026", "",
        f"- {info['materiales']} materiales A/B/C existentes; {info['reps']} repeticiones de plazos por material; semilla {info['seed']}.",
        "- Parámetros calculados solo con información hasta nov 2025; arranque con el stock y las órdenes abiertas de nov 2025.",
        "- Misma demanda real y mismos plazos aleatorios para todas las políticas. Capital = stock medio × costo unitario al corte (mismo costo para todas).",
        f"- Cambio de demanda en prueba frente al año anterior por clase (%): {info['cambio_demanda_%']}. Un resultado favorable puede deberse en parte a ese cambio.",
        "", "## Totales A/B/C", "", total.to_markdown(), "",
        "## Ajustes por separado y combinados, por clase", "", block(list(STEPS)), "",
        "## Curva servicio–capital (M1+M2+M5+M3)", "", block([f"curva M3 {s}" for s in Q_SCENARIOS]), "",
        "## Horizonte de 1 vs 2 años (M6)", "", block(["combinada + M3 medio · horizonte 1", "combinada + M3 medio · horizonte 2"]), "",
        "Servicio = consumo ÷ demanda por material (sección 14), promedio de repeticiones; mediana entre materiales con demanda. "
        "Meses con faltante = suma por clase del promedio por material; faltante_p10/p90 = rango entre repeticiones.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out", default="reports")
    ap.add_argument("--reps", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    per_mat, info = run(a.xlsx, a.reps, a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    per_mat.to_csv(out / "validacion_por_material.csv", index=False, encoding="utf-8-sig")
    (out / "validacion.md").write_text(report(per_mat, info), encoding="utf-8")
    print(f"validación → {out/'validacion.md'}")


if __name__ == "__main__":
    main()
