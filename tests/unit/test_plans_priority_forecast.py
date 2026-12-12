import numpy as np
import pandas as pd

from app.forecasting.intermittent import croston, sba, tsb
from app.prioritization.priority import rank, top_overlap
from app.supply_risk.plans import allocate

AS_OF = pd.Timestamp("2026-11-30")


def test_dos_planes_sin_doble_uso():
    plans = pd.DataFrame({"id_plan": ["P1", "P2"], "id_material": ["M"] * 2, "estado": ["Pendiente"] * 2,
                          "fecha_programada": pd.to_datetime(["2027-01-31", "2027-02-28"]), "cantidad_planificada": [6, 6]})
    oo = pd.DataFrame({"id_oc": ["O1"], "id_material": ["M"], "cantidad_ordenada": [5]})
    late = pd.Series({"O1": pd.Timestamp("2027-03-15")})          # llega después de ambos planes
    out = allocate(plans, {"M": 8}, oo, late, {"M": 30}, AS_OF)
    assert list(out["desde_stock"]) == [6, 2] and list(out["brecha"]) == [0, 4]
    assert list(out["desde_ordenes"]) == [0, 0]
    early = pd.Series({"O1": pd.Timestamp("2027-02-01")})
    assert list(allocate(plans, {"M": 8}, oo, early, {"M": 30}, AS_OF)["brecha"]) == [0, 0]


def test_prioridad_explicable_y_estable():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"clase": list("BBAACC") * 5, "p_need": rng.random(30), "lead_p90_dias": rng.integers(10, 200, 30),
                       "meses_faltante_36m": rng.integers(0, 6, 30), "cantidad_instalada": rng.integers(1, 50, 30),
                       "alerta": rng.random(30) > 0.8})
    r = rank(df)
    assert r["clase"].iloc[0] == "B" and {"indice", "banda", "factor_principal", "prioridad"} <= set(r.columns)
    assert 0 <= top_overlap(df) <= 1


def test_intermitentes():
    y = np.array([0, 2, 0, 0, 2, 0.0])
    assert abs(croston(y) - 2 / 2.1) < 1e-9 and sba(y) < croston(y)
    assert tsb(np.r_[y, np.zeros(12)]) < tsb(y)
    assert croston(np.zeros(48)) == 0
