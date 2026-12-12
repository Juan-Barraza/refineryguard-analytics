"""Pruebas contra el Excel real. Se activan con RETO_XLSX=ruta/al/Hackathon_Datos_Reto_de_Bodegas.xlsx."""
import os

import pandas as pd
import pytest

XLSX = os.environ.get("RETO_XLSX")
pytestmark = pytest.mark.skipif(not XLSX, reason="definir RETO_XLSX para correr pruebas con el Excel")


@pytest.fixture(scope="module")
def ds():
    from app.ingest.excel import load
    return load(XLSX)


def test_i01_lector(ds):
    assert len(ds.catalog) == 100 and len(ds.history) == 5400 and len(ds.orders) == 411 and len(ds.plans) == 143


def test_a01_referencia_70_de_70():
    from experiments.recommend import build
    _, _, info = build(XLSX)
    assert (info["ref_ok"], info["ref_n"]) == (70, 70)


def test_r01_oc_00001(ds):
    from app.supply_risk.lead_time import received_orders
    r = received_orders(ds.orders, ds.catalog, pd.Timestamp("2025-11-30")).set_index("id_oc").loc["OC-00001"]
    assert r["lead_real"] == 114 and r["delay"] == 16


def test_p01_demanda_supera_consumo(ds):
    from app.ingest.excel import CUTOFF
    from experiments.common import material_table
    t = material_table(ds, CUTOFF)
    ex = t[(t["tipo_codigo"] == "Existente") & t["clase"].isin(["A", "B", "C"])]
    assert (ex["demanda36"] > ex["consumo36"]).sum() == 35
    assert (ex.loc["MAT-035", "consumo36"], ex.loc["MAT-035", "demanda36"]) == (11, 18)
