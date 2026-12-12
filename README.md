# RefineryGuard Analytics

Núcleo analítico del reto **Optimización de inventarios de materiales y repuestos críticos** (Hackathon Econova 2026).
Responde la pregunta orientadora del instructivo: **qué comprar, cuánto, cuándo y con qué prioridad**, equilibrando
disponibilidad, seguridad y costo. Corre directamente desde el Excel del reto; la API es opcional (P2).

Diseño: `02_Analitica_Python_e_IA_v2.docx` (playbook 02, versión 2.0).

## Cómo correrlo

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export RETO_XLSX="/ruta/Hackathon_Datos_Reto_de_Bodegas.xlsx"

pytest -q                                              # pruebas (las de datos se activan con RETO_XLSX)
python -m experiments.recommend --xlsx "$RETO_XLSX"    # recomendaciones al corte 30/11/2026
python -m experiments.validate  --xlsx "$RETO_XLSX"    # simulación del año de prueba
python -m experiments.backtest  --xlsx "$RETO_XLSX"    # backtest de pronóstico
```

Las salidas quedan en `reports/` (no se versionan): `recomendaciones.csv/.md`, `planes_DE.csv`,
`validacion.md`, `validacion_por_material.csv`, `backtest.md`, `backtest_por_material.csv`.

## Qué hace cada módulo

| Ajuste | Qué resuelve | Módulo |
|---|---|---|
| Lector del Excel | Hojas con fila y columna vacías antes de los encabezados | `app/ingest/excel.py` |
| Referencia | Política del instructivo, intacta (70/70 con la hoja Parametros) | `app/policy/reference.py` |
| M1 | RCA con demanda (incluye lo no atendido) en vez de consumo | `app/policy/proposal.py` |
| M2 | Plazo real por proveedor (factor P50/P90, respaldo global si n < 10) | `app/supply_risk/lead_time.py` |
| M3 | PP por percentil de la demanda durante el plazo real | `app/optimization/safety_stock.py` |
| M4 | Alerta: stock físico insuficiente hasta que llegue la orden abierta | `app/supply_risk/projection.py` |
| M5 | PP mínimo según el tamaño de los pedidos grandes (A/B) | `app/policy/proposal.py` |
| M6 | Horizonte 1 vs 2 años | `experiments/validate.py` |
| M7 | D/E: asignación por fecha de plan, brecha y fecha límite | `app/supply_risk/plans.py` |
| M8 | Prioridad: clase y luego índice de impacto con pesos declarados | `app/prioritization/priority.py` |
| M9 | Probabilidad de necesidad antes de la siguiente llegada | `app/supply_risk/projection.py` |
| M10 | Pronóstico mensual y backtest contra el promedio de 12 meses | `app/forecasting/`, `experiments/backtest.py` |
| Simulación | Reglas de la sección 10 del instructivo, números aleatorios comunes | `app/simulation/engine.py` |

Reglas que se respetan siempre: la referencia es la línea base; en A/B la propuesta nunca baja PP ni SM y todo
cambio queda marcado para validación técnica; D/E no usan PP/SM; los parámetros de la validación se calculan solo
con información hasta nov 2025.

## Supuestos y límites

- Base 100 % sintética: no apta para decisiones operativas reales.
- No hay costos de almacenamiento, faltantes ni penalizaciones: se reporta capital (stock medio × costo unitario
  al corte, igual para todas las políticas) y no se presentan ahorros como reales.
- Un proveedor por material en los datos; no se recomiendan alternos.
- No hay datos de condición de equipos: se anticipa la probabilidad de necesidad, no el momento de una falla.
- Percentiles de M3 y pesos de M8 son supuestos; se reportan escenarios y sensibilidad.
