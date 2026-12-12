"""Lee el Excel del reto: cada hoja de datos tiene una fila y una columna vacías antes de los encabezados."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

CUTOFF = pd.Timestamp("2026-11-30")
DEV_END = pd.Timestamp("2025-11-30")      # fin del período de desarrollo
TEST_START = pd.Timestamp("2025-12-01")   # inicio del período de prueba

DATE_COLS = {
    "Compras": ["fecha_emision", "fecha_prometida", "fecha_recepcion"],
    "Planes": ["fecha_planificacion", "fecha_programada", "fecha_ejecucion", "fecha_cancelacion"],
    "Historico_mensual": ["mes"],
}


def read_sheet(xlsx: str | Path, sheet: str) -> pd.DataFrame:
    df = pd.read_excel(xlsx, sheet_name=sheet, header=1)
    df = df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")]
    df = df.dropna(how="all").reset_index(drop=True)
    for col in DATE_COLS.get(sheet, []):
        df[col] = pd.to_datetime(df[col])
    return df


@dataclass
class Dataset:
    catalog: pd.DataFrame
    params: pd.DataFrame
    history: pd.DataFrame
    orders: pd.DataFrame
    plans: pd.DataFrame

    def material(self, material_id: str) -> pd.Series:
        return self.catalog.set_index("id_material").loc[material_id]


def load(xlsx: str | Path) -> Dataset:
    ds = Dataset(
        catalog=read_sheet(xlsx, "Catalogo"),
        params=read_sheet(xlsx, "Parametros"),
        history=read_sheet(xlsx, "Historico_mensual").sort_values(["id_material", "mes"]).reset_index(drop=True),
        orders=read_sheet(xlsx, "Compras"),
        plans=read_sheet(xlsx, "Planes"),
    )
    _check(ds)
    return ds


def _check(ds: Dataset) -> None:
    required = {"id_material", "clase", "tipo_codigo", "cantidad_instalada", "tiempo_entrega_dias", "costo_unitario_cop", "id_proveedor"}
    missing = required - set(ds.catalog.columns)
    if missing:
        raise ValueError(f"Faltan columnas en Catalogo: {sorted(missing)}. ¿Se editó un encabezado del Excel?")
    if ds.history.duplicated(["mes", "id_material"]).any():
        raise ValueError("mes + id_material debe ser único en Historico_mensual")


def window(history: pd.DataFrame, end: pd.Timestamp, months: int) -> pd.DataFrame:
    """Filas de los `months` meses que terminan en `end` (inclusive)."""
    start = (end - pd.DateOffset(months=months - 1)).replace(day=1)
    return history[(history["mes"] >= start) & (history["mes"] <= end)]
