# Demand Analysis API: analítica y asistente

Servicio privado de analítica para repuestos de bodega. Recibe una foto versionada (*snapshot*) de
materiales, órdenes de compra y planes de mantenimiento, y devuelve recomendaciones numéricas
explicables: qué pedir, cuánto, cuándo y qué tan riesgoso es no pedir. También ofrece un asistente
que explica resultados que ya fueron calculados.

No lee ninguna base de datos ni modifica nada. El Core autentica a los usuarios, carga los datos,
llama a este servicio y guarda los resultados.

> **Estado:** prototipo de hackathon. El código de analítica y asistente está completo y probado con
> datos inventados. La integración con el worker del Core y las verificaciones de entrega pendientes
> están en [`backlog.md`](backlog.md). Los costos, las metas de servicio y los días de aprobación y recepción
> son **supuestos** configurables, no valores medidos. Toda propuesta que cambie la política de
> referencia de un material A o B queda marcada con `requires_technical` para revisión técnica.

## Cómo funciona

```
Core ──POST /internal/v1/analyze──► política de referencia ─► pronóstico ─► simulación Monte Carlo
                                      (PP, SM, cantidad)      (elegido con     (stock, órdenes con fecha,
                                                               datos de          probabilidad de faltante)
                                                               desarrollo)              │
                                      búsqueda de políticas ◄───────────────────────────┘
                                      (conserva la referencia;        riesgo de proveedor + planes D/E
                                       respeta metas de servicio)                       │
                                                                                         ▼
                                                                    acción, prioridad, códigos de razón

Core ──POST /internal/v1/assistant──► guardas ─► explicación (cliente sin conexión, o Gemini si se activa)
```

1. **Política de referencia** (`app/reference.py`). Para las clases A, B y C se calcula la rata anual
   de consumo (RCA) con el consumo de 36 meses y la cantidad instalada. Luego
   `PP = max(1, ceil(RCA × plazo / 360))` (punto de pedido) y `SM = max(PP, ceil(RCA × años))`
   (stock máximo). La posición es stock más órdenes abiertas, y solo se sugiere pedir
   `max(0, SM − posición)` cuando la posición es menor o igual que PP. Las clases D y E no tienen PP
   ni SM y no devuelven política. Los materiales nuevos sin historia usan `RCA = instalado × 0,10`.
   Una demanda observada en cero nunca reduce la protección.
2. **Pronóstico** (`app/forecasting/`). Promedio de los últimos 12 meses, suavizado exponencial
   simple, Croston, SBA y TSB para demanda intermitente, más la clasificación ADI/CV². El método se
   elige **solo con ventanas de desarrollo**, nunca con el período de prueba, y siempre se reporta el
   promedio de referencia. Estados: `OK`, `ZERO_OBSERVED`, `NEW_CODE`, `INSUFFICIENT`.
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
   cantidad, se indica cuánto pedir y la fecha límite. Cancelar un plan libera la reserva y recomienda
   revisar la orden vinculada, sin cancelarla automáticamente.
6. **Búsqueda de políticas** (`app/optimization/`). Prueba horizontes de 1 o 2 años, percentiles de
   plazo (P50 a P95) y 0 a 3 unidades extra de protección. Conserva la referencia, nunca baja por sí
   sola la protección de A y B, descarta lo que no cumple la meta de servicio y, si nada es factible,
   devuelve el intercambio entre costo y servicio.
7. **Asistente** (`app/assistant/`). Responde en español usando solo evidencia estructurada, cita
   identificadores de evidencia válidos, rechaza cifras inventadas e instrucciones para actuar, y trata
   el texto del usuario como no confiable.

## Endpoints

| Método y ruta | Para qué sirve |
|---|---|
| `GET /healthz`, `GET /readyz` | Estado del servicio |
| `POST /internal/v1/analyze` | Ejecuta el análisis de un snapshot |
| `POST /internal/v1/assistant` | Explica resultados ya calculados |

Los dos `POST` exigen `Authorization: Bearer <ANALYTICS_TOKEN>`. Un token ausente o incorrecto da
`401`, un cuerpo que no cumple el esquema da `422`, y si el proveedor del modelo de lenguaje falla da
`503`, para que quien llama muestre su explicación determinista. Los modelos exactos están en
`app/schemas/`. Los nombres de los campos y los códigos de razón se mantienen en inglés.

### Referencia

Todos los cuerpos de abajo son entradas y salidas reales de ejecutar el servicio con datos
**inventados** (el bloque `simulation` está abreviado con `...`). Los valores monetarios van como
texto para no perder precisión.

#### `GET /healthz` y `GET /readyz`

Sin autenticación. Ambos devuelven `200`:

```json
{ "status": "ok" }
```
```json
{ "status": "ready" }
```

#### `POST /internal/v1/analyze`

Petición:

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

| Campo | Notas |
|---|---|
| `schema_version` | Obligatorio; debe ser `"1.0"` |
| `run_id`, `snapshot_hash` | Identificadores obligatorios; se devuelven en la respuesta |
| `as_of` | Fecha del snapshot; se rechaza historia posterior a ella |
| `seed`, `iterations`, `horizon_months` | Por defecto 42, 300 y 12 (máximo 1000 iteraciones y 24 meses) |
| `costs` | Opcional: sustituye los supuestos de costo y define `service_targets` por clase |
| `materials[].material_class` | `A`, `B`, `C` (con stock y PP/SM) o `D`, `E` (se manejan por plan) |
| `materials[].new` | `true` para ítems sin historia |
| `materials[].history[].demand` | Demanda solicitada, usada para pronosticar; `consumption` es opcional |
| `orders[].received_on` | Se omite en órdenes abiertas; las recibidas alimentan el perfil de plazos |
| `plans[]` | Planes de mantenimiento de D y E; `cancelled` y `linked_order_id` son opcionales |
| `approval_days`, `receipt_days` | Días internos supuestos de aprobación y recepción (por defecto 15 y 5) |

Se rechazan con `422` los campos desconocidos, los códigos duplicados, las órdenes o planes que
apuntan a un material inexistente y las fechas incoherentes.

Respuesta `200`:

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
            "...": "avg_stock, inventory_value, orders y cost tienen la misma forma p10/p50/p90",
            "min_stock": 0,
            "iterations": 20
          },
          "settings": null
        },
        "p90": "... misma forma que reference",
        "optimized": "... misma forma que reference",
        "frontier": ["... candidatas evaluadas que siguen siendo elegibles"],
        "feasible": false,
        "tradeoff": "... candidata de mejor servicio cuando ninguna cumple la meta",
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

Cómo leerla:

- `action` es `EXPEDITE` (apurar una orden), `BUY` (comprar), `REVIEW_POLICY`, `REVIEW_PLAN` o `NONE`.
  `priority` es `HIGH`, `MEDIUM` o `LOW`, y `due_on` es la fecha límite de la acción.
- `reference` es la política original y `proposal` la que sugiere el análisis. Con
  `requires_technical: true` una persona debe revisarla antes de aplicar un cambio en A o B.
- `risk.p` es la proporción de trayectorias simuladas con al menos un faltante, y `first_window` el
  primer mes en que ocurre. En el ejemplo la posición es 3 (stock 0 más una orden de 3), pero la orden
  atrasada llega después de la primera demanda, así que el riesgo es 1,0.
- `forecast.state` es `OK`, `ZERO_OBSERVED`, `NEW_CODE` o `INSUFFICIENT`; `mae` es `null` cuando no
  hay evaluación aplicable.
- Los materiales D y E no tienen pronóstico, riesgo ni política. Sus `plan_actions` usan `ORDER`,
  `ESCALATE` o `REVIEW_LINKED_ORDER`. Aquí el plan necesita 5 unidades y hay 2 en stock, así que hay
  que pedir 3 a más tardar el 2027-06-12: la fecha de necesidad menos el plazo y los días supuestos de
  aprobación y recepción (80 días).
- Los `reason_codes` salen de una lista fija; los mismos códigos se aceptan como evidencia del
  asistente.
- Los mismos datos y la misma semilla siempre dan el mismo resultado.

Errores:

```json
{ "detail": "Invalid bearer token." }
```
Se devuelve con `401` cuando el token falta o es incorrecto.

```json
{ "detail": [ { "type": "literal_error", "loc": ["body", "schema_version"],
                "msg": "Input should be '1.0'", "input": "2.0", "ctx": { "expected": "'1.0'" } } ] }
```
Se devuelve con `422` cuando el cuerpo no cumple el esquema (este ejemplo envió `"schema_version": "2.0"`).

#### `POST /internal/v1/assistant`

Petición:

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

| Campo | Notas |
|---|---|
| `question` | De 1 a 1000 caracteres; se trata como texto no confiable |
| `context` | De 1 a 16 evidencias; `evidence_id` admite letras, dígitos y `_ . : -` |
| `source` | `unknown` (por defecto), `demo`, `invented` o `challenge`. Para `challenge`, Gemini requiere que el servicio habilite `LLM_ALLOW_CHALLENGE=1` y que toda la evidencia tenga ese origen |

Respuesta `200` (esta salió del cliente sin conexión, que arma la respuesta a partir de la evidencia):

```json
{
  "request_id": "chat-001",
  "answer": "La recepción prevista puede llegar después del faltante. La proyección indica riesgo de faltante. Stock: 0. Punto de pedido: 1. Stock máximo: 3. Cantidad calculada: 0. Probabilidad de faltante: 1.0. Se recomienda una revisión humana.",
  "evidence_ids": ["policy:PART-B:v1"],
  "warnings": []
}
```

`warnings` puede traer `LLM_RATE_LIMIT` cuando el proveedor limitó el uso y se respondió sin conexión.
Errores: `401` por token incorrecto; `422` cuando el esquema o la evidencia no son válidos o las guardas
rechazan el contenido; y `503` con `{ "detail": "Explanation service unavailable." }` cuando falla el
proveedor del modelo de lenguaje, caso en el que quien llama debe mostrar su propia explicación
determinista.

## Contrato con el Core

El [OpenAPI de Analytics](contracts/analytics.openapi.yaml) describe el esquema de la API privada.
La [solicitud](fixtures/request-analysis.json) y la [respuesta](fixtures/response-analysis.json)
ejemplifican el intercambio de un snapshot con datos inventados. La propuesta de integración y las
decisiones abiertas para Dev 1 están en [el contrato con el Core](docs/core-contract.md).

Desde la raíz de Analytics, con PyYAML disponible, regenera los archivos y comprueba que el OpenAPI
coincida con el esquema de la aplicación.

```bash
python scripts/export_openapi.py
python scripts/generate_fixtures.py
python scripts/export_openapi.py --check
```

Para probar la traducción contra los archivos de contrato de un checkout local del Core, define
`CORE_CONTRACTS_DIR` con la ruta a `contracts/v1`. Si los repositorios están en carpetas contiguas,
ejecuta estos comandos desde Analytics en PowerShell.

```powershell
$env:CORE_CONTRACTS_DIR = '../refineryguard-core/contracts/v1'
python -m pytest -q -p no:cacheprovider tests/contract/test_core_translation.py
```

## Cómo ejecutarlo y probarlo

Desde la carpeta del repositorio:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock   # Linux/macOS: .venv/bin/python
.venv/Scripts/python -m pytest -q
ANALYTICS_TOKEN=cambiar .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

En PowerShell define la variable con `$env:ANALYTICS_TOKEN = "cambiar"`. Fuera del desarrollo local
usa un token aleatorio real y nunca lo subas al repositorio. Usa `--host 0.0.0.0` solo si otra
máquina debe llamar al servicio: deja el puerto expuesto en tu red.

| Comando | Qué hace |
|---|---|
| `pip install -r requirements.lock` | Instala las versiones exactas de las librerías. |
| `python -m pytest -q` | Ejecuta las pruebas unitarias, de contrato e integración. Omite las suites opcionales del Core y del libro real si no se configuran. |
| `python -m pytest tests/unit -q` | Solo las unitarias, que son las más rápidas. |
| `python -m pytest tests/contract -q` | Comprueba el OpenAPI, los ejemplos y el comportamiento de la API. Incluye la traducción opcional si se configura `CORE_CONTRACTS_DIR`. |
| `uvicorn app.main:app --port 8001` | Levanta el servicio. Los endpoints `POST` exigen `ANALYTICS_TOKEN`. |

Prueba rápida con el servicio levantado:

```bash
curl -fsS http://127.0.0.1:8001/healthz
curl -fsS http://127.0.0.1:8001/readyz
curl -sS -X POST http://127.0.0.1:8001/internal/v1/analyze \
  -H "Authorization: Bearer $ANALYTICS_TOKEN" -H "Content-Type: application/json" \
  --data @peticion.json    # el cuerpo de ejemplo está en la sección Endpoints
```

Sin el encabezado `Authorization` el `POST` responde `401`.

Notas:

- `make contract-test` y `make smoke` del playbook no existen aquí: pertenecen al Core.
- Las pruebas contra el libro real del reto (A01 y A03) son opcionales: `RETO_XLSX=<ruta> python -m pytest -q tests/opt_in`.
  Necesitan `openpyxl`, que no está en `requirements.lock`, y, para A03, un archivo local
  `tests/opt_in/expected_benchmark.local.json` que git ignora. El libro y esas cifras nunca se suben.
- El backtest con el libro real se corre en local con `python -m experiments.real_workbook <ruta del libro>`
  (necesita `openpyxl`). Escribe CSV, JSON y Markdown en `experiments/reports/`, que git ignora: esas cifras no se publican.
- La prueba con el modelo real es opcional. Requiere las variables de entorno del proveedor y se
  ejecuta de forma explícita con `python -m pytest -q tests/integration/live_gemini.py`.

## Modelo de lenguaje (opcional)

Viene desactivado: el servicio responde con una explicación determinista y sin conexión. Para activar
Gemma por la API de Gemini, define estas variables de entorno (solo los nombres; nunca subas valores):

| Variable | Significado |
|---|---|
| `LLM_ENABLED` | `1` para activar el cliente real |
| `LLM_API_KEY` | Clave de la API; viaja en el encabezado `x-goog-api-key`, nunca en la URL |
| `LLM_MODEL` | Nombre del modelo |
| `LLM_BASE_URL` | URL base de la API |
| `LLM_SYSTEM_MODE` | `inline` (por defecto) o `instruction` |

Salvaguardas: solo la evidencia marcada `demo` o `invented` puede llegar al modelo real; lo `unknown`
se responde sin llamada de red. La evidencia `challenge` también se procesa localmente por defecto. El servidor puede habilitar Gemini para esa fuente con `LLM_ALLOW_CHALLENGE=1` y `LLM_ENABLED=1`. La evidencia se anonimiza con alias antes de enviarla,
un límite de uso (HTTP 429) cae a la respuesta sin conexión y otros fallos del proveedor devuelven
503. Con el nivel gratuito el proveedor puede usar los mensajes para mejorar sus productos, así que no
envíes datos reales ni personales. La prueba contra la API real es opcional y se salta si no están
definidas las variables.

## Experimentos

`experiments/backtest.py` ejecuta un backtest de horizonte fijo: entrena una vez hasta el corte,
pronostica los meses de prueba y compara políticas congeladas bajo los mismos escenarios, por material
y por clase (error, sesgo, servicio simulado, costo y sensibilidad). `experiments/report.py` escribe
CSV, JSON y Markdown en `experiments/reports/`, que git ignora. El error absoluto acumulado anual
se incluye en `forecast_errors.csv` por material y método, y en el resumen Markdown por clase y
método. No subas reportes construidos con datos privados.

## Estructura

```
app/         main.py, reference.py, api/, schemas/, forecasting/, simulation/,
             supply_risk/, optimization/, assistant/
experiments/ backtest.py, real_workbook.py, report.py
tests/       unit/, contract/, integration/, opt_in/
```

## Pendientes

El trabajo pendiente, ordenado por prioridad y enlazado con los criterios de aceptación del
playbook, está en [`backlog.md`](backlog.md).

## Límites conocidos

- La traducción se comprueba con los archivos de contrato del Core. Queda pendiente una prueba con
  el worker del Core en ejecución (ítem 1).
- Las comprobaciones con datos privados del reto se ejecutan de forma local y opcional (ítems 2 a 4).
- Quedan pendientes la publicación y ejecución del flujo de CI y la construcción y prueba de la
  imagen de Docker (ítems 6 y 7).
- El empaquetado configura `app` como paquete del wheel. Queda pendiente verificar
  `pip install -e ".[dev]"` (ítem 8).
- Los plazos pasan a meses con `ceil(días / 30)` y un mínimo de 1, una simplificación deliberada.
- Los valores esperados son fraccionarios y las cantidades físicas son enteras; los reportes las
  mantienen separadas.
- Nunca se asumen proveedores alternos; requieren una aprobación verificada por el Core.
