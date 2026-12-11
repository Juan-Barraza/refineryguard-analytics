# Demand Analysis API: analytics and assistant

Private analytics service for spare-parts inventory. It receives a versioned snapshot of materials,
purchase orders and maintenance plans, and returns explainable numeric recommendations: what to
order, how much, when, and how risky it is not to. It also exposes a small assistant that explains
results that were already computed.

It never reads a database and never changes anything. The Core application authenticates users,
loads the data, calls this service, and stores the results.

Versión en español: ver [Resumen en español](#resumen-en-español) al final de este documento.

> **Status:** hackathon prototype. The code for the analytics and assistant parts is complete and
> covered by tests on invented data; what is still pending (integration with the Core, checks on real
> data, CI) is listed in [`backlog.md`](backlog.md).
>
> Also:  Costs, service targets and internal approval/receipt days are
> **assumptions** (configurable), not measured values. Results are estimates under those assumptions
> and any proposal that changes the reference policy of a class A or B material is flagged
> `requires_technical`.

## How it works

```
Core ──POST /internal/v1/analyze──► reference policy ─► forecast ─► Monte Carlo simulation
                                       (PP, SM, qty)     (selected     (stock, dated orders,
                                                         on dev data)   shortage probability)
                                                              │
                                        policy search ◄───────┘      supply risk + D/E plans
                                        (keeps the reference;                  │
                                         respects service targets)             ▼
                                                              action, priority, reason codes

Core ──POST /internal/v1/assistant──► guards ─► explanation (offline stub, or Gemini when enabled)
```

1. **Reference policy** (`app/reference.py`). For classes A, B and C: annual consumption rate (RCA)
   from 36-month consumption and installed quantity, `PP = max(1, ceil(RCA * lead / 360))`,
   `SM = max(PP, ceil(RCA * years))`, position = stock + open orders, and the suggested quantity is
   `max(0, SM - position)` only when position <= PP. Classes D and E have no PP/SM and return no policy.
   New items without history use `RCA = installed * 0.10`. Zero observed demand never lowers protection.
2. **Forecasting** (`app/forecasting/`). Baseline (last 12 months), simple exponential smoothing,
   Croston, SBA and TSB for intermittent demand, plus ADI/CV² classification. The method is selected
   **only on development windows**, never on the test period, and the baseline is always reported.
   States: `OK`, `ZERO_OBSERVED`, `NEW_CODE`, `INSUFFICIENT`.
3. **Simulation** (`app/simulation/`). Monthly stock model with open orders by arrival month, no
   backorders, and shortage recorded when demand is not met. Seeded Monte Carlo (default 300
   iterations, seed 42) with bootstrapped demand months and common random numbers for lead times, so
   policies are compared under the same scenarios.
4. **Supply risk** (`app/supply_risk/`). Lead-time profile from received orders only (nothing after
   the cutoff): supplier + material when there are at least 10 receipts, then family, then global,
   with P50/P90. Shortage probability uses dated receipts, so stock 0 with an order of 3 arriving in
   month 3 and demand in month 1 is flagged even though the position is 3. Plans for classes D and E
   reserve stock and receipts by date without double use; cancelling a plan frees its reservation and
   recommends reviewing the linked order instead of cancelling it.
5. **Policy search** (`app/optimization/`). Candidates vary horizon (1 or 2 years), lead-time
   percentile (P50 to P95) and extra protection (0 to 3 units). It keeps the reference, never lowers
   A/B protection automatically, rejects candidates that miss the service constraint and, if none is
   feasible, returns the trade-off.
6. **Assistant** (`app/assistant/`). Answers in Spanish from structured evidence only, cites valid
   `evidence_id` values, rejects invented numbers and instructions to act, and treats user text as
   untrusted.

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /healthz`, `GET /readyz` | Liveness and readiness |
| `POST /internal/v1/analyze` | Run the analysis for one snapshot |
| `POST /internal/v1/assistant` | Explain computed results |

Both `POST` endpoints require `Authorization: Bearer <ANALYTICS_TOKEN>`. Invalid schemas return 422,
a missing or wrong token returns 401, and an unavailable language-model provider returns 503 so the
caller can show its deterministic explanation instead.

### Reference

All bodies below are real input and output from running the service on **invented** data (the
`simulation` block is shortened with `...`). Money values are strings so no precision is lost.

#### `GET /healthz` and `GET /readyz`

No authentication. Both return `200`:

```json
{ "status": "ok" }
```
```json
{ "status": "ready" }
```

#### `POST /internal/v1/analyze`

Request:

```json
{
  "schema_version": "1.0",
  "run_id": "run-001",
  "as_of": "2027-05-01",
  "seed": 42,
  "horizon_months": 3,
  "iterations": 20,
  "mode": "operational",
  "snapshot_hash": "demo-snapshot-001",
  "costs": { "order_cost": "250000", "service_targets": { "B": 0.95 } },
  "materials": [
    {
      "code": "PART-B", "material_class": "B", "family": "fittings", "supplier": "SUP-1",
      "installed": 10, "consumed36": 0, "lead_days": 90, "stock": 0, "unit_cost": "120000",
      "history": [
        { "month": "2027-03-01", "demand": 1, "consumption": 0 },
        { "month": "2027-04-01", "demand": 1, "consumption": 0 }
      ]
    },
    { "code": "PART-D", "material_class": "D", "lead_days": 60, "stock": 2, "unit_cost": "500000" }
  ],
  "orders": [
    {
      "order_id": "PO-1", "material_code": "PART-B", "supplier": "SUP-1",
      "issued_on": "2027-04-01", "promised_on": "2027-07-15", "quantity": 3
    }
  ],
  "plans": [
    { "plan_id": "PL-1", "material_code": "PART-D", "quantity": 5, "needed_on": "2027-08-31" }
  ]
}
```

| Field | Notes |
|---|---|
| `schema_version` | Required, must be `"1.0"` |
| `run_id`, `snapshot_hash` | Required identifiers, echoed back in the response |
| `as_of` | Snapshot date; history after it is rejected |
| `seed`, `iterations`, `horizon_months` | Default 42, 300 and 12 (max 1000 iterations, 24 months) |
| `costs` | Optional overrides of the cost assumptions and per-class `service_targets` |
| `materials[].material_class` | `A`, `B`, `C` (stocked, have PP/SM) or `D`, `E` (plan-driven) |
| `materials[].new` | `true` for items without history |
| `materials[].history[].demand` | Requested demand, used for forecasting; `consumption` is optional |
| `orders[].received_on` | Omit for open orders; received orders feed the lead-time profile |
| `plans[]` | Maintenance plans for D and E; `cancelled` and `linked_order_id` are optional |
| `approval_days`, `receipt_days` | Assumed internal SLAs (defaults 15 and 5) |

Unknown fields, duplicate codes, orders or plans that point to an unknown material, and incoherent
dates are rejected with `422`.

Response `200`:

```json
{
  "schema_version": "1.0",
  "run_id": "run-001",
  "as_of": "2027-05-01",
  "seed": 42,
  "horizon_months": 3,
  "iterations": 20,
  "mode": "operational",
  "snapshot_hash": "demo-snapshot-001",
  "results": [
    {
      "code": "PART-B",
      "forecast": {
        "method": "baseline", "monthly_mean": 1.0, "mae": null,
        "baseline_score": null, "state": "INSUFFICIENT"
      },
      "risk": {
        "p": 1.0, "first_window": 1, "horizon_months": 3,
        "lead_p50": null, "lead_p90": null, "lead_n": 0, "lead_level": "unavailable",
        "on_time_rate": null, "median_delay_days": null, "warnings": ["NO_LEAD_PROFILE"]
      },
      "reference": { "pp": 1, "sm": 2, "qty": 0 },
      "proposal": { "pp": 1, "sm": 2, "qty": 0 },
      "action": "EXPEDITE",
      "due_on": "2027-05-01",
      "priority": "HIGH",
      "reason_codes": ["POSITION_ABOVE_PP", "PROJECTED_SHORTAGE", "OPEN_ORDER_LATE", "NO_FEASIBLE_POLICY"],
      "requires_technical": false,
      "simulation": {
        "reference": {
          "policy": { "pp": 1, "sm": 2 },
          "metrics": {
            "service": { "p10": 0.33, "p50": 0.33, "p90": 0.33 },
            "shortage_months": { "p10": 2.0, "p50": 2.0, "p90": 2.0 },
            "...": "avg_stock, inventory_value, orders and cost use the same p10/p50/p90 shape",
            "min_stock": 0,
            "iterations": 20
          },
          "settings": null
        },
        "p90": "... same shape as reference",
        "optimized": "... same shape as reference",
        "frontier": ["... evaluated candidates that stay eligible"],
        "feasible": false,
        "tradeoff": "... best-service candidate when none meets the target",
        "service_target": 0.95,
        "requires_technical": false,
        "warnings": ["NO_FEASIBLE_POLICY"]
      },
      "plan_actions": []
    },
    {
      "code": "PART-D",
      "forecast": null, "risk": null, "reference": null, "proposal": null,
      "action": "REVIEW_PLAN",
      "due_on": "2027-06-12",
      "priority": "MEDIUM",
      "reason_codes": ["PLAN_GAP"],
      "requires_technical": false,
      "simulation": null,
      "plan_actions": [
        {
          "plan_id": "PL-1", "action": "ORDER", "qty": 3, "due_on": "2027-06-12",
          "stock_reserved": 2, "receipts_reserved": 0, "linked_order_id": null
        }
      ]
    }
  ]
}
```

How to read it:

- `action` is one of `EXPEDITE`, `BUY`, `REVIEW_POLICY`, `REVIEW_PLAN`, `NONE`; `priority` is `HIGH`,
  `MEDIUM` or `LOW`; `due_on` is the date the action should happen by.
- `reference` is the original policy and `proposal` is the one the analysis suggests. With
  `requires_technical: true` a person must review it before anyone applies a changed A/B policy.
- `risk.p` is the share of simulated trajectories with at least one shortage and `first_window` the
  first month where it happens. In the example, the position is 3 (stock 0 plus an order of 3), but
  the late order arrives after the first demand, so the risk is 1.0.
- `forecast.state` is `OK`, `ZERO_OBSERVED`, `NEW_CODE` or `INSUFFICIENT`; `mae` is `null` when no
  evaluation applies.
- D and E materials have no forecast, risk or policy. Their `plan_actions` use `ORDER`, `ESCALATE` or
  `REVIEW_LINKED_ORDER`. Here the plan needs 5 units and 2 are in stock, so 3 must be ordered by
  2027-06-12, which is the need date minus lead time and the assumed approval and receipt days (80 days).
- `reason_codes` come from a fixed list; the same codes are accepted as assistant evidence.

Errors:

```json
{ "detail": "Invalid bearer token." }
```
returned with `401` when the token is missing or wrong.

```json
{ "detail": [ { "type": "literal_error", "loc": ["body", "schema_version"],
                "msg": "Input should be '1.0'", "input": "2.0", "ctx": { "expected": "'1.0'" } } ] }
```
returned with `422` when the body does not match the schema (this example sent `"schema_version": "2.0"`).

#### `POST /internal/v1/assistant`

Request:

```json
{
  "schema_version": "1.0",
  "request_id": "chat-001",
  "question": "Por que hay que apurar PART-B?",
  "source": "demo",
  "context": [
    {
      "evidence_id": "policy:PART-B:v1",
      "code": "PART-B",
      "stock": 0, "pp": 1, "sm": 3, "qty": 0,
      "p_shortage": 1.0,
      "reason_codes": ["OPEN_ORDER_LATE", "PROJECTED_SHORTAGE"],
      "source": "demo"
    }
  ]
}
```

| Field | Notes |
|---|---|
| `question` | 1 to 1000 characters; treated as untrusted text |
| `context` | 1 to 16 evidence items; `evidence_id` allows letters, digits and `_ . : -` |
| `source` | `unknown` (default), `demo`, `invented` or `challenge`. Only `demo` and `invented` can reach the real model |

Response `200` (this one came from the offline client, which builds the answer from the evidence):

```json
{
  "request_id": "chat-001",
  "answer": "La recepción prevista puede llegar después del faltante. La proyección indica riesgo de faltante. Stock: 0. Punto de pedido: 1. Stock máximo: 3. Cantidad calculada: 0. Probabilidad de faltante: 1.0. Se recomienda una revisión humana.",
  "evidence_ids": ["policy:PART-B:v1"],
  "warnings": []
}
```

`warnings` can contain `LLM_RATE_LIMIT` when the provider was rate limited and the offline answer was
used instead. Errors: `401` for a bad token, `422` when the schema or the evidence is invalid or the
guards reject the content, and `503` with `{ "detail": "Explanation service unavailable." }` when the
language-model provider fails; in that case the caller should show its own deterministic explanation.

## Run it

```bash
python -m venv .venv
# activate the environment, then install the pinned dependencies
pip install -r requirements.lock
python -m pytest -q
ANALYTICS_TOKEN=change-me uvicorn app.main:app --host 0.0.0.0 --port 8001
```

On Windows PowerShell set the variable with `$env:ANALYTICS_TOKEN = "change-me"`. Use a real random
token outside local development and never commit it.

## Language model (optional)

Disabled by default: the service answers with a deterministic, offline explanation. To enable Gemma
through the Gemini API, set these environment variables (names only; never commit values):

| Variable | Meaning |
|---|---|
| `LLM_ENABLED` | `1` to enable the real client |
| `LLM_API_KEY` | API key, sent in the `x-goog-api-key` header, never in the URL |
| `LLM_MODEL` | Model name |
| `LLM_BASE_URL` | API base URL |
| `LLM_SYSTEM_MODE` | `inline` (default) or `instruction` |

Safeguards: only evidence marked `demo` or `invented` is ever sent; anything `unknown` or `challenge`
is answered by the offline client without a network call. Evidence is aliased before sending, rate
limits (HTTP 429) fall back to the offline answer, and other provider failures return 503. Free-tier
prompts may be used by the provider to improve its products, so do not send real or personal data.
The test against the real API is opt-in and skipped unless the variables are set.

## Experiments

`experiments/backtest.py` runs a fixed-horizon backtest: train once up to the cutoff, forecast the
test months, and compare frozen policies on the same scenarios, per material and per class (error,
bias, simulated service, cost, sensitivity). `experiments/report.py` writes CSV/JSON/Markdown to
`experiments/reports/`, which is git-ignored. Do not commit reports built from private data.

## Layout

```
app/        main.py, reference.py, api/, schemas/, forecasting/, simulation/,
            supply_risk/, optimization/, assistant/
experiments/ backtest.py, report.py
tests/      unit/, contract/, integration/
```

## Backlog

Pending work, grouped by priority and mapped to the playbook acceptance IDs, is in
[`backlog.md`](backlog.md).

## Known limits

- The nested Core fixture was not available, so contract tests use local fixtures; compatibility with
  the real Core is still to be verified (backlog item 1).
- Tests use invented data only. The private challenge workbook is never part of this repository, so
  checks against it are local and opt-in (backlog items 2 to 4).
- The Docker image and a CI pipeline have not been built or run yet (backlog items 6 and 7).
- `pip install -e .` fails because the build backend finds no package for the project name. Install
  from `requirements.lock`; tests use `pythonpath = ["."]`.
- Lead times are converted to months with `ceil(days / 30)` and a minimum of 1, a deliberate
  simplification.
- Expected values are fractional; physical quantities are integers. Reports keep them separate.
- Alternative suppliers are never assumed; they need verified approval from the Core.

## Resumen en español

### Qué es

Servicio privado de analítica para repuestos de bodega. Recibe una foto versionada (*snapshot*) de
materiales, órdenes de compra y planes de mantenimiento, y devuelve recomendaciones numéricas
explicables: qué pedir, cuánto, cuándo y qué tan riesgoso es no pedir. También ofrece un asistente
que explica resultados que ya fueron calculados.

No lee ninguna base de datos ni modifica nada. El Core autentica a los usuarios, carga los datos,
llama a este servicio y guarda los resultados.

> **Estado:** prototipo de hackathon. El código de analítica y asistente está completo y probado con
> datos inventados. Lo pendiente (integración con el Core, comprobaciones con datos reales, CI) está en
> [`backlog.md`](backlog.md). Los costos, las metas de servicio y los días de aprobación y recepción
> son **supuestos** configurables, no valores medidos. Toda propuesta que cambie la política de
> referencia de un material A o B queda marcada con `requires_technical` para revisión técnica.

### Cómo funciona

1. **Política de referencia** (`app/reference.py`). Para las clases A, B y C se calcula la rata anual
   de consumo (RCA) con el consumo de 36 meses y la cantidad instalada. Luego
   `PP = max(1, ceil(RCA × plazo / 360))` (punto de pedido) y `SM = max(PP, ceil(RCA × años))`
   (stock máximo). La posición es stock más órdenes abiertas, y solo se sugiere pedir
   `max(0, SM − posición)` cuando la posición es menor o igual que PP. Las clases D y E no tienen PP
   ni SM. Los materiales nuevos sin historia usan `RCA = instalado × 0,10`. Una demanda observada en
   cero nunca reduce la protección.
2. **Pronóstico** (`app/forecasting/`). Promedio de 12 meses, suavizado exponencial simple, Croston,
   SBA y TSB para demanda intermitente. El método se elige **solo con datos de desarrollo**, nunca con
   el período de prueba, y siempre se reporta el promedio de referencia.
3. **Simulación** (`app/simulation/`). Modelo mensual de stock con órdenes abiertas por mes de
   llegada y sin pedidos pendientes de clientes (*backorders*); el faltante se registra cuando no se
   cubre la demanda. Monte Carlo con semilla (300 iteraciones y semilla 42 por defecto), con meses de
   demanda remuestreados y números aleatorios comunes para los plazos, de modo que las políticas se
   comparan bajo los mismos escenarios.
4. **Riesgo de proveedor** (`app/supply_risk/`). El perfil de plazos usa solo órdenes ya recibidas
   (nada posterior al corte): proveedor y material si hay al menos 10 recepciones, luego familia y
   luego global, con P50 y P90. La probabilidad de faltante usa llegadas con fecha: con stock 0, una
   orden de 3 que llega en el mes 3 y demanda en el mes 1, hay alerta aunque la posición sea 3.
5. **Planes D y E.** Se reparten stock y recepciones por fecha sin usar lo mismo dos veces. Si falta
   cantidad, se indica cuánto pedir y la fecha límite (fecha de necesidad menos plazo y días de
   aprobación y recepción). Cancelar un plan libera la reserva y recomienda revisar la orden
   vinculada, sin cancelarla automáticamente.
6. **Búsqueda de políticas** (`app/optimization/`). Prueba horizontes de 1 o 2 años, percentiles de
   plazo (P50 a P95) y 0 a 3 unidades extra de protección. Conserva la referencia, nunca baja por sí
   sola la protección de A y B, descarta lo que no cumple la meta de servicio y, si nada es factible,
   devuelve el intercambio entre costo y servicio.
7. **Asistente** (`app/assistant/`). Responde en español usando solo evidencia estructurada, cita
   identificadores de evidencia válidos, rechaza cifras inventadas e instrucciones para actuar, y trata
   el texto del usuario como no confiable.

### Endpoints

| Método y ruta | Para qué sirve |
|---|---|
| `GET /healthz`, `GET /readyz` | Estado del servicio |
| `POST /internal/v1/analyze` | Ejecuta el análisis de un snapshot |
| `POST /internal/v1/assistant` | Explica resultados ya calculados |

Los dos `POST` exigen `Authorization: Bearer <ANALYTICS_TOKEN>`. Un token ausente o incorrecto da
`401`, un cuerpo que no cumple el esquema da `422`, y si el proveedor del modelo de lenguaje falla
da `503`, para que quien llama muestre su explicación determinista. Los cuerpos de petición y
respuesta completos están en la sección [Reference](#reference) más arriba; los nombres de los
campos y los códigos de razón se mantienen en inglés.

Cómo leer un resultado de `analyze`:

- `action` es `EXPEDITE` (apurar una orden), `BUY` (comprar), `REVIEW_POLICY`, `REVIEW_PLAN` o `NONE`.
  `priority` es `HIGH`, `MEDIUM` o `LOW`, y `due_on` es la fecha límite de la acción.
- `reference` es la política original y `proposal` la que sugiere el análisis.
- `risk.p` es la proporción de trayectorias simuladas con al menos un faltante, y `first_window` el
  primer mes en que ocurre.
- Los materiales D y E no tienen pronóstico, riesgo ni política; sus `plan_actions` indican qué pedir
  para cada plan y para cuándo.
- Los mismos datos y la misma semilla siempre dan el mismo resultado.

### Cómo ejecutarlo

```bash
python -m venv .venv
# activa el entorno e instala las dependencias fijadas
pip install -r requirements.lock
python -m pytest -q
ANALYTICS_TOKEN=cambiar uvicorn app.main:app --host 0.0.0.0 --port 8001
```

En PowerShell define la variable con `$env:ANALYTICS_TOKEN = "cambiar"`. Fuera del desarrollo local
usa un token aleatorio real y nunca lo subas al repositorio.

### Modelo de lenguaje (opcional)

Viene desactivado: el servicio responde con una explicación determinista y sin conexión. Para activar
Gemma por la API de Gemini, define estas variables de entorno (solo los nombres; nunca subas valores):
`LLM_ENABLED`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` y `LLM_SYSTEM_MODE` (`inline` por defecto,
o `instruction`).

Salvaguardas: solo la evidencia marcada `demo` o `invented` puede llegar al modelo real; lo
`unknown` o `challenge` se responde sin llamada de red. La evidencia se anonimiza con alias antes de
enviarla, un límite de uso (HTTP 429) cae a la respuesta sin conexión y otros fallos del proveedor
devuelven 503. Con el nivel gratuito el proveedor puede usar los mensajes para mejorar sus productos,
así que no envíes datos reales ni personales.

### Límites conocidos

- No se dispuso del fixture real del Core, así que las pruebas de contrato usan datos locales.
- Las pruebas usan solo datos inventados; los datos privados del reto nunca forman parte de este
  repositorio y cualquier comprobación con ellos es local y opcional.
- La imagen de Docker y un flujo de CI aún no se han construido ni ejecutado.
- Los plazos pasan a meses con `ceil(días / 30)` y un mínimo de 1, una simplificación deliberada.
- Los valores esperados son fraccionarios y las cantidades físicas son enteras; los reportes las
  mantienen separadas.
- Nunca se asumen proveedores alternos; requieren una aprobación verificada por el Core.
- El detalle de lo pendiente está en [`backlog.md`](backlog.md).
