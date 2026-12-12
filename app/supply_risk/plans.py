"""M7 · clases D/E: asignación de stock y órdenes a cada plan por fecha, brecha y fecha límite de pedido."""
from __future__ import annotations

import pandas as pd

ACTIVE_EXCLUDED = {"Cancelado", "Ejecutado"}


def open_orders(orders: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Órdenes emitidas hasta `as_of` y no recibidas a esa fecha."""
    return orders[(orders["fecha_emision"] <= as_of) &
                  (orders["fecha_recepcion"].isna() | (orders["fecha_recepcion"] > as_of))].copy()


def allocate(plans: pd.DataFrame, stock: dict[str, float], orders_open: pd.DataFrame,
             arrival: pd.Series, lead_p90_days: dict[str, float], as_of: pd.Timestamp) -> pd.DataFrame:
    """Una fila por plan activo futuro con lo asignado, la brecha y la acción.

    `arrival` = fecha estimada de llegada por id_oc (prometida + retraso P90 del proveedor).
    Ni el stock ni una orden se usan dos veces; una orden que llega después del plan no lo cubre.
    """
    act = plans[(plans["fecha_programada"] > as_of) & (~plans["estado"].isin(ACTIVE_EXCLUDED))]
    rows = []
    for mid, g in act.sort_values("fecha_programada").groupby("id_material", sort=False):
        free_stock = float(stock.get(mid, 0))
        po = orders_open[orders_open["id_material"] == mid].copy()
        po["arrival"] = po["id_oc"].map(arrival)
        po = po.sort_values("arrival")
        remaining = dict(zip(po["id_oc"], po["cantidad_ordenada"].astype(float)))
        for _, pl in g.iterrows():
            need = float(pl["cantidad_planificada"])
            from_stock = min(free_stock, need)
            free_stock -= from_stock
            need -= from_stock
            from_po = 0.0
            for _, o in po.iterrows():
                if need <= 0:
                    break
                if o["arrival"] <= pl["fecha_programada"] and remaining[o["id_oc"]] > 0:
                    take = min(remaining[o["id_oc"]], need)
                    remaining[o["id_oc"]] -= take
                    need -= take
                    from_po += take
            latest = (pl["fecha_programada"] - pd.Timedelta(days=float(lead_p90_days.get(mid, 0)))).normalize()
            gap = need
            action = "NONE" if gap <= 0 else ("BUY" if latest >= as_of else "REVIEW_PLAN")
            rows.append({"id_plan": pl["id_plan"], "id_material": mid, "fecha_plan": pl["fecha_programada"],
                         "cantidad_plan": float(pl["cantidad_planificada"]), "desde_stock": from_stock,
                         "desde_ordenes": from_po, "brecha": gap, "pedir_a_mas_tardar": latest, "accion": action})
    return pd.DataFrame(rows)
