# Contrato privado Core <-> Analytics: propuesta definitiva v1

## Propósito y flujo

El worker de Core prepara un snapshot con fecha de corte, llama a Analytics y verifica la
respuesta antes de persistir resultados. Analytics calcula pronósticos, riesgo y recomendaciones
con los datos del snapshot. La traducción de referencia está en
[`tests/support/core_translation.py`](../tests/support/core_translation.py). Dev 1 implementará
el adaptador de producción en Go.

La propuesta se contrastó con `contracts/v1/core.openapi.yaml`, `contracts/v1/analytics.md`
y `contracts/v1/fixtures/*.json` del repositorio Core. Los detalles de material son sintéticos.
Las reglas de traducción de esta página son propuestas para el worker.

## Endpoint y autenticación

Enviar `POST /internal/v1/analyze` con `Content-Type: application/json` y
`Authorization: Bearer <ANALYTICS_TOKEN>`. El esquema completo y un intercambio de ejemplo
están en el [OpenAPI de Analytics](../contracts/analytics.openapi.yaml), la
[solicitud](../fixtures/request-analysis.json) y la [respuesta](../fixtures/response-analysis.json).

| Campo | Uso |
| --- | --- |
| `schema_version` | Enviar `"1.0"`. |
| `run_id`, `snapshot_hash` | Core asigna estos identificadores al preparar la solicitud. Analytics devuelve los valores recibidos. |
| `as_of` | Fecha de corte en formato `YYYY-MM-DD`. |
| `seed`, `iterations`, `horizon_months`, `mode` | Enviar valores explícitos para poder comprobar el eco. Los valores predeterminados son `42`, `300`, `12` y `operational`, respectivamente. |
| `materials`, `orders`, `plans` | Materiales, órdenes y planes del mismo snapshot. Las órdenes y los planes referencian materiales del snapshot. |
| `costs`, `approval_days`, `receipt_days` | Parámetros opcionales para costos y plazos internos. |
| `results` | Un `MaterialResult` por material, identificado por `code`. Incluye la acción y sus motivos. Según la clase y los datos disponibles, también incluye política, riesgo, pronóstico, simulación o acciones de plan. |

## Verificación antes de persistir

1. Conservar los valores enviados de `run_id`, `snapshot_hash`, `schema_version`, `as_of`,
   `seed`, `horizon_months`, `iterations` y `mode`.
2. Tras recibir `200`, decodificar la respuesta y exigir que los ocho campos coincidan exactamente.
3. Si falta un campo o difiere su valor, rechazar y descartar la respuesta completa. Persistir
   las recomendaciones únicamente después de validar la respuesta y su correspondencia con la solicitud.

Para análisis, el máximo es de **1000 iteraciones** y **24 meses**. Cada material admite
hasta 120 meses consecutivos de historial, hasta la fecha `as_of`. Una solicitud idéntica
produce la misma respuesta con la misma versión de Analytics. Si Core reintenta el mismo
análisis, reutiliza el mismo cuerpo, incluidos los identificadores y la semilla.

| Código | Significado |
| --- | --- |
| `200` | Cálculo completado. En `/internal/v1/assistant`, explicación generada. |
| `401` | Token ausente o inválido. Se devuelve `WWW-Authenticate: Bearer`. |
| `422` | Incumplimiento del esquema o de las reglas del snapshot. En el asistente, también puede indicar evidencia rechazada. |
| `503` | Exclusivo del asistente en este contrato. El proveedor de explicaciones no está disponible. |

## Core → Analytics

| Core | Analytics | Regla de traducción |
| --- | --- | --- |
| `code`, `class`, `is_new` | `code`, `material_class`, `new` | Conservar el código, la clase `A`–`E` y el indicador booleano. |
| `installed_quantity`, `stock_on_hand` | `installed`, `stock` | Convertir cantidades enteras, como `8.0`, a enteros JSON. Rechazar fracciones. Si `installed_quantity` es `null`, omitir `installed` y se aplica su valor predeterminado `0`. |
| `unit_cost_cop` | `unit_cost` | Core declara pesos colombianos enteros. Enviar el importe como cadena decimal, por ejemplo `15250` → `"15250"`. Si el valor es `null` o está ausente, omitirlo y se aplica el valor predeterminado `0`. Enviar también los importes de `costs` como cadenas. |
| `supplier.id` | `supplier` | Usar el ID del proveedor o `null`. |
| `history[].month`, `demand`, `consumption` | `history[].month`, `demand`, `consumption` | Convertir `YYYY-MM` en `YYYY-MM-01` y cantidades a enteros. Analytics acepta `consumption: null` y exige `demand` entero. Core admite demanda nula. El adaptador de referencia rechaza ese caso hasta acordar su tratamiento. |
| `open_orders[]` | `orders[]` | Tomar las órdenes `OPEN` o `PARTIALLY_RECEIVED`. Por material, sumar la cantidad pedida menos la recibida y enviar el saldo positivo entero. Usar `supplier_id` como `supplier`, conservar `issued_on` y usar `revised_eta` si existe como `promised_on`. Para el saldo abierto se omite `received_on`. |
| `plans[]` | `plans[]` | Conservar `quantity` como entero y `needed_on`. Incluir `material_code`, convertir `CANCELLED` en `cancelled: true` y omitir los planes `EXECUTED`. `PlanNeed` carece de `linked_order_id`. |

Analytics exige IDs de orden y plan únicos en el snapshot. La referencia calcula `order_id` y
`plan_id` con SHA-256 del par `[id_de_Core, code]` en JSON compacto UTF-8. Así se conservan IDs
estables incluso cuando una orden o un plan incluye varios materiales.

### Campos que Core debe aportar

`REQUIRED_BY_ANALYTICS_NOT_IN_CORE_DTO` contiene los tres campos que la integración propone
aportar y que faltan como propiedades del `MaterialDetail` declarado por Core.

| Campo | Contrato de Analytics |
| --- | --- |
| `lead_days` | Obligatorio. Entero de `0` a `3650`. Definir la fuente del plazo nominal, que es distinto de los percentiles opcionales del proveedor. |
| `family` | Opcional y nulo por defecto. Se usa al buscar un perfil de plazo por familia. |
| `consumed36` | Opcional, con valor predeterminado `0`. La política de referencia usa el consumo acumulado de 36 meses. Acordar su cálculo y el tratamiento de datos faltantes. |

## Analytics → Core Recommendation

| `MaterialResult` | `Recommendation` | Regla de traducción |
| --- | --- | --- |
| `code` | `material_code` | Conservar el código. |
| `action` | `action` | Copiar `BUY`, `EXPEDITE`, `REVIEW_POLICY`, `REVIEW_PLAN` o `NONE`. |
| `proposal.qty` | `quantity` | Es la cantidad de compra inmediata calculada bajo la política propuesta. Si `proposal` es `null`, enviar `0`. Para D/E, conservar las cantidades por plan en `plan_actions` del resultado de Analytics. |
| `due_on`, `reason_codes`, `requires_technical` | Campos homónimos | Copiar los valores. Core admite cadenas en `reason_codes`. `POLICY_WITHIN_TARGET`, presente en su fixture, es un código del ejemplo de Core fuera del conjunto que emite Analytics. |
| `priority` | `priority` | Propuesta para el adaptador de Core. Usar `HIGH` → `HIGH`, `MEDIUM` → `NORMAL`, `LOW` → `LOW`. El enum de Core incluye `CRITICAL`, que queda fuera del conjunto emitido por Analytics. |
| `simulation` | `simulation` | La referencia copia el bloque privado. La compatibilidad de un bloque no nulo con el DTO público de Core queda pendiente. |

`NORMAL` es el valor intermedio del enum de Core. Mapear `MEDIUM` en el adaptador preserva
los enums publicados por ambos servicios. Core aporta los campos de su DTO que quedan fuera de
la traducción, como `id`, `status`, `version`, `created_at` y `evidence_ids`.

Core declara `iterations`, `seed`, `baseline` y `candidate` en su `simulation`. Analytics
devuelve evaluaciones `reference`, `p90` y `optimized`, con métricas por percentil, entre otros
campos. El fixture de recomendaciones de Core contiene `simulation: null`. La prueba opt-in
marca como fallo esperado la incompatibilidad de forma cuando hay simulación. Hay que acordar
la representación antes de usar ese bloque como `Recommendation.simulation` público.

## Regeneración y verificación

Desde la raíz de Analytics, con el entorno Python del proyecto y PyYAML disponibles.

```powershell
python scripts/export_openapi.py
python scripts/generate_fixtures.py
python scripts/export_openapi.py --check
python -m pytest -q -p no:cacheprovider
```

`--check` devuelve `1` si el OpenAPI falta o difiere del esquema generado. Los JSON se generan
con el endpoint real de Analytics, un token de prueba y un snapshot inventado. Para contrastar
con el checkout local de Core, ajustar la ruta al directorio `contracts/v1`.

```powershell
$env:CORE_CONTRACTS_DIR = '<ruta-local-de-Core>/contracts/v1'
python -m pytest -q -p no:cacheprovider tests/contract/test_core_translation.py
```

## Decisiones abiertas para Dev 1

- Confirmar `MEDIUM` → `NORMAL` y la representación pública de `simulation`, incluidos los percentiles y la conversión monetaria si corresponde.
- Acordar quién aporta `lead_days` y calcula `consumed36`, qué catálogo aporta `family` y cómo tratar cantidades fraccionarias o demanda nula.
- Confirmar la identidad por material de órdenes y planes y el uso de `revised_eta` como fecha esperada.
- Acordar el tamaño máximo del snapshot en materiales, órdenes y bytes, y la política de reintentos, tiempos de espera y reuso de identificadores.
