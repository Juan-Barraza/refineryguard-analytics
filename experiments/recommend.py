"""Tabla de recomendaciones al corte (30/11/2026): qué comprar, cuánto, cuándo, a qué proveedor y con qué prioridad.

Uso: python -m experiments.recommend --xlsx RUTA/Hackathon_Datos_Reto_de_Bodegas.xlsx [--out reports]
"""
from __future__ import annotations

import argparse
from math import exp
from pathlib import Path

import numpy as np
import pandas as pd

from app.ingest.excel import CUTOFF, load
from app.policy.proposal import ALL, propose
from app.policy.reference import reference, suggested_quantity
from app.prioritization.priority import rank, top_overlap
from app.supply_risk.plans import allocate, open_orders
from app.supply_risk.projection import assess, next_arrival
from experiments.common import Q_SCENARIOS, material_input, material_table

ACTIONS_ORDER = ["BUY", "REVIEW_PO", "REVIEW_PLAN", "NONE"]


def check_reference(ds, t) -> int:
    """A01 · la regla reproduce la hoja Parametros. Devuelve cuántos de los A/B/C coinciden."""
    par = ds.params.set_index("id_material")
    ok = 0
    abc = t[t["clase"].isin(["A", "B", "C"])]
    for mid, r in abc.iterrows():
        p = par.loc[mid]
        pol = reference(r["clase"], r["tipo_codigo"] == "Nuevo", r["cantidad_instalada"], p["consumo_3_anios"],
                        r["tiempo_entrega_dias"], int(r["horizonte_anios"]))
        q = suggested_quantity(p["posicion_inventario"], pol.pp, pol.sm)
        ok += int(abs(pol.rca - p["rata_anual"]) < 1e-8 and abs(pol.pp_theoretical - p["pp_teorico"]) < 1e-8
                  and pol.pp == p["punto_pedido"] and pol.sm == p["stock_maximo"] and q == p["cantidad_sugerida"])
    return ok, len(abc)


def build(xlsx: str | Path, scenario: str = "medio") -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    ds = load(xlsx)
    t = material_table(ds, CUTOFF)
    par = ds.params.set_index("id_material")
    ref_ok, ref_n = check_reference(ds, t)
    assert (t.loc[t["tipo_codigo"] == "Existente", "consumo36"] == par.loc[t.index[t["tipo_codigo"] == "Existente"], "consumo_3_anios"]).all()

    oo = next_arrival(open_orders(ds.orders, CUTOFF), t.groupby("id_proveedor")["delay_p90"].first(), CUTOFF)
    plan_rows = allocate(ds.plans, par["stock_fisico"].to_dict(), oo, oo.set_index("id_oc")["llegada_estimada"],
                         t["lead_p90_dias"].to_dict(), CUTOFF)

    rows = []
    for mid, r in t.iterrows():
        p = par.loc[mid]
        stock, pend, pos = float(p["stock_fisico"]), float(p["compras_pendientes"]), float(p["posicion_inventario"])
        po = oo[oo["id_material"] == mid].sort_values("llegada_estimada")
        nxt = po.iloc[0] if len(po) else None
        new = r["tipo_codigo"] == "Nuevo"
        base = {"id_material": mid, "clase": r["clase"], "tipo_codigo": r["tipo_codigo"], "familia": r["familia"],
                "unidad": r["unidad"], "stock_fisico": stock, "ordenes_abiertas": pend, "posicion": pos,
                "proveedor": r["id_proveedor"], "plazo_nominal_dias": r["tiempo_entrega_dias"],
                "plazo_real_p50_dias": round(r["lead_p50_dias"]), "plazo_real_p90_dias": round(r["lead_p90_dias"]),
                "proveedor_a_tiempo_%": round(r["on_time_pct"], 1),
                "llegada_si_compra_hoy": (CUTOFF + pd.Timedelta(days=float(r["lead_p50_dias"]))).date(),
                "cantidad_instalada": r["cantidad_instalada"] if pd.notna(r["cantidad_instalada"]) else 0,
                "meses_faltante_36m": r["meses_faltante_36m"], "lead_p90_dias": r["lead_p90_dias"],
                "costo_unitario_cop": r["costo_unitario_cop"]}
        if r["clase"] in ("A", "B", "C"):
            mi = material_input(r)
            prop = propose(mi, ("M1", "M2", "M5"))
            mi3 = material_input(r, q=Q_SCENARIOS[scenario][r["clase"]])
            prop3 = propose(mi3, ALL)
            qty_ref = int(p["cantidad_sugerida"])
            qty = suggested_quantity(pos, prop.pp, prop.sm)
            if new:
                lam = float(r["cantidad_instalada"]) * 0.10 * r["lead_p90_dias"] / 360
                p_need = 1 - exp(-lam) if stock < 1 else 0.0
                risk = assess(stock, np.array([]), None, r["lead_p90_dias"])
                risk.p_need = p_need
            else:
                risk = assess(stock, r["series36"], float(nxt["dias_a_llegada"]) if nxt is not None else None,
                              r["lead_p90_dias"], nxt["id_oc"] if nxt is not None else None)
            action = "BUY" if qty > 0 else ("REVIEW_PO" if risk.alert else "NONE")
            reasons = list(prop.reasons)
            motivo = []
            if qty > 0:
                motivo.append(f"posición {pos:g} ≤ PP propuesto {prop.pp}; completar hasta SM {prop.sm}")
            if risk.alert:
                motivo.append(risk.reason)
            if new:
                motivo.append("código nuevo sin historia: confianza baja")
            changed = prop.pp != prop.ref_pp or prop.sm != prop.ref_sm
            rows.append({**base, "pp_ref": prop.ref_pp, "sm_ref": prop.ref_sm, "cantidad_ref": qty_ref,
                         "rca_propuesta": round(prop.rca, 3), "pp_propuesto": prop.pp, "sm_propuesto": prop.sm,
                         "cantidad_propuesta": qty, f"pp_m3_{scenario}": prop3.pp, f"sm_m3_{scenario}": prop3.sm,
                         "ajustes": ",".join(reasons), "accion": action, "pedir_a_mas_tardar": CUTOFF.date() if qty > 0 else None,
                         "alerta": risk.alert, "p_need": round(risk.p_need, 3),
                         "requiere_validacion_tecnica": bool(r["clase"] in ("A", "B") and changed),
                         "confianza": "baja" if new else "normal", "motivo": "; ".join(motivo)})
        else:
            pr = plan_rows[plan_rows["id_material"] == mid] if len(plan_rows) else pd.DataFrame()
            gap = float(pr["brecha"].sum()) if len(pr) else 0.0
            act = "NONE"
            if len(pr) and (pr["accion"] == "REVIEW_PLAN").any():
                act = "REVIEW_PLAN"
            elif gap > 0:
                act = "BUY"
            first_gap = pr[pr["brecha"] > 0].sort_values("fecha_plan").head(1)
            motivo = "sin plan activo" if not len(pr) else (
                f"{len(pr)} plan(es); brecha {gap:g} para {first_gap['fecha_plan'].iloc[0].date()}" if gap > 0
                else f"{len(pr)} plan(es) cubiertos con stock y órdenes")
            rows.append({**base, "cantidad_propuesta": int(gap), "accion": act, "alerta": act == "REVIEW_PLAN",
                         "pedir_a_mas_tardar": first_gap["pedir_a_mas_tardar"].iloc[0].date() if len(first_gap) else None,
                         "p_need": 1.0 if gap > 0 else 0.0, "ajustes": "M7_PLAN", "requiere_validacion_tecnica": False,
                         "confianza": "normal", "motivo": motivo})
    rec = rank(pd.DataFrame(rows).set_index("id_material"))
    rec["valor_compra_propuesta_MM"] = (rec["cantidad_propuesta"] * rec["costo_unitario_cop"] / 1e6).round(2)
    rec["valor_compra_ref_MM"] = (rec["cantidad_ref"].fillna(0) * rec["costo_unitario_cop"] / 1e6).round(2)
    info = {"ref_ok": ref_ok, "ref_n": ref_n, "top10_estable": top_overlap(rec.assign()), "escenario_m3": scenario,
            "ordenes_abiertas": len(oo)}
    return rec, plan_rows, info


def summary_md(rec: pd.DataFrame, plans: pd.DataFrame, info: dict) -> str:
    a = rec["accion"].value_counts().reindex(ACTIONS_ORDER, fill_value=0)
    byc = pd.crosstab(rec["clase"], rec["accion"]).reindex(columns=ACTIONS_ORDER, fill_value=0)
    abc = rec[rec["clase"].isin(["A", "B", "C"])]
    val = abc.groupby("clase")[["valor_compra_ref_MM", "valor_compra_propuesta_MM"]].sum().round(1)
    chg = abc.groupby("clase").apply(lambda g: pd.Series({
        "PP_sube": int((g["pp_propuesto"] > g["pp_ref"]).sum()),
        "SM_sube": int((g["sm_propuesto"] > g["sm_ref"]).sum())}), include_groups=False)
    act = rec[rec["accion"] != "NONE"]
    cols = ["clase", "accion", "cantidad_propuesta", "unidad", "proveedor", "pedir_a_mas_tardar", "banda", "factor_principal", "motivo"]
    lines = [
        "# Recomendaciones al corte (30/11/2026)", "",
        f"- Política de referencia reproducida: {info['ref_ok']} de {info['ref_n']} materiales A/B/C coinciden con la hoja Parametros.",
        f"- Propuesta: M1 (RCA con demanda) + M2 (plazo real P50 del proveedor) + M5 (PP mínimo por tamaño de pedido); "
        f"columna adicional con M3 escenario «{info['escenario_m3']}».",
        f"- Estabilidad de la prioridad (Q02): al mover los pesos en su rango se conserva al menos el {info['top10_estable']:.0%} del top 10.",
        "", "## Acciones", "", a.to_frame("materiales").to_markdown(), "", byc.to_markdown(), "",
        "## Cambios de parámetros A/B/C (propuesta vs referencia)", "", chg.to_markdown(), "",
        "## Valor de compra sugerida hoy (millones COP)", "", val.to_markdown(), "",
        "## Materiales con acción, por prioridad", "", act[cols].to_markdown(), "",
        "## Supuestos y límites", "",
        "- Base sintética; no apta para decisiones operativas reales.",
        "- Plazo real y retrasos medidos con órdenes recibidas hasta el corte; un solo proveedor por material.",
        "- Llegada estimada de órdenes abiertas = fecha prometida + retraso P90 del proveedor.",
        "- D/E: brecha = cantidad del plan − stock − órdenes que llegan antes de la fecha del plan; fecha límite = fecha del plan − plazo real P90. Sin tiempos internos de aprobación (supuesto configurable).",
        "- Cambios en A/B marcados para validación técnica; la propuesta nunca baja PP/SM de A/B.",
        "- Prioridad: clase primero (B, A, C, D/E) y luego índice de impacto con pesos declarados.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out", default="reports")
    ap.add_argument("--escenario", default="medio", choices=list(Q_SCENARIOS))
    args = ap.parse_args()
    rec, plans, info = build(args.xlsx, args.escenario)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    drop = ["lead_p90_dias", "costo_unitario_cop"]
    rec.drop(columns=drop).to_csv(out / "recomendaciones.csv", encoding="utf-8-sig")
    plans.to_csv(out / "planes_DE.csv", index=False, encoding="utf-8-sig")
    (out / "recomendaciones.md").write_text(summary_md(rec, plans, info), encoding="utf-8")
    print(f"{len(rec)} materiales → {out/'recomendaciones.csv'}; referencia {info['ref_ok']}/{info['ref_n']}")


if __name__ == "__main__":
    main()
