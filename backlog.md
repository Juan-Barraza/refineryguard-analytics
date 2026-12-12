# Backlog

Estado del trabajo del servicio de analítica y asistente, tomado del playbook del equipo (Playbook 02,
"Analítica predictiva e IA"). Los IDs como `A03` o `R01` son los criterios de aceptación del playbook.
El Core, la base de datos, el frontend y el despliegue se siguen en otros documentos y no se listan aquí.

Última revisión: 2026-12-11 (tras integrar los PR #7 a #11).

## Estado general

| Área | IDs del playbook | Código | Verificado con datos reales |
|---|---|---|---|
| Política de referencia | A01, A02 | Hecho | Sí: prueba opcional `tests/opt_in` contra la hoja de parámetros (A01) |
| Pronóstico y selección | A03 a A06 | Hecho | A03 sí: prueba opcional del benchmark de MAE; A04 a A06 no |
| Simulación y optimización | A07 a A09 | Hecho | Backtest local (`experiments/real_workbook.py`) |
| Riesgo de proveedor y planes D/E | R01 a R03 | Hecho | No |
| Asistente | L01 | Hecho | No se ha probado el modelo real |
| Integración con el Core | INT-03 | OpenAPI, ejemplos y pruebas de contrato disponibles | Pendiente la prueba con el worker del Core en ejecución |
| Reporte de QA | 2+3 / QA | Hecho, con métricas de error de pronóstico en CSV y Markdown | Reportes locales en `experiments/reports/`, ignorado por git |
| CI, lint, tipos y Docker | Lista de CI del playbook | Flujo en rama local. Publicación, ejecución, lint, tipos y Docker pendientes | n/a |

"Verificado con datos reales" se refiere al libro privado del reto. Debe quedar fuera de este
repositorio público, así que cualquier comprobación con él es local y opcional.

## P0: necesario para dar el playbook por entregado

1. **INT-03: contrato e integración con el Core.**
   - **Hecho.** `scripts/export_openapi.py` genera `contracts/analytics.openapi.yaml` e incluye `--check`. `tests/contract/test_openapi_snapshot.py` detecta divergencias entre el archivo y el esquema de la aplicación.
   - **Hecho.** `scripts/generate_fixtures.py` genera `fixtures/request-analysis.json` y `fixtures/response-analysis.json` con datos inventados. Las pruebas de contrato verifican el eco de `run_id`, `snapshot_hash`, `schema_version`, `as_of`, `seed`, `horizon_months`, `iterations` y `mode`, la idempotencia y las respuestas `401` y `422`.
   - **Hecho.** `tests/contract/test_core_translation.py` permite probar la traducción con los archivos de contrato del Core mediante `CORE_CONTRACTS_DIR`. La propuesta para Dev 1 está en [`docs/core-contract.md`](docs/core-contract.md).
   - **Pendiente.** Dev 1 debe resolver las decisiones abiertas y, cuando exista un worker del Core en ejecución, realizar una prueba de punta a punta contra Analytics.
2. **A03: prueba opcional de pronóstico con el libro real.** Hecho en `tests/opt_in/test_real_workbook.py`. Compara el MAE por clase y casos de material usando la demanda solicitada.
3. **A01: prueba opcional de la política de referencia con el libro real.** Hecho en `tests/opt_in/test_real_workbook.py`. Comprueba RCA, PP, SM y cantidad, además de la ausencia de política para D y E.
4. **A08 y QA: backtest y reporte con datos reales.** Hecho en local con `python -m experiments.real_workbook <ruta-al-libro>`. Los reportes quedan en `experiments/reports/`. Falta revisar los resultados con el equipo.
5. **Prueba de humo con el modelo de lenguaje real.** Pendiente ejecutar `tests/integration/live_gemini.py` contra el proveedor.
   - Definir `LLM_ENABLED`, `LLM_API_KEY`, `LLM_MODEL` y `LLM_BASE_URL` en el entorno (solo los nombres; nunca subir valores) y ejecutar la prueba opcional.
   - Comprobar si el modelo acepta una instrucción de sistema separada; si la acepta, cambiar `LLM_SYSTEM_MODE` a `instruction`; si no, dejar `inline`.
   - Revisar los límites de uso y los términos vigentes del proveedor antes de cualquier demostración.

### Decisiones abiertas para Dev 1

La propuesta y el contexto de cada decisión están en [`docs/core-contract.md`](docs/core-contract.md#decisiones-abiertas-para-dev-1).

- Confirmar el mapeo de prioridad `MEDIUM` → `NORMAL`.
- Acordar quién aporta `lead_days`, `family` y `consumed36`.
- Definir la forma del bloque `simulation` que expondrá el Core.
- Confirmar la identidad por material de órdenes y planes.
- Fijar los límites de tamaño del snapshot y la política de reintentos.

## P1: ingeniería y entrega

6. **CI.** El flujo está en `.github/workflows/ci.yml` en la rama local `chore/ci-workflow`. La publicación está pendiente porque el token de GitHub carece del alcance `workflow`. Quedan pendientes la ejecución en GitHub, el lint y la verificación de tipos.
7. **Docker.** Pendiente construir la imagen y ejecutar la prueba de humo del contenedor con `ANALYTICS_TOKEN` configurado.
8. **Empaquetado.** Hecho en `pyproject.toml`, donde el destino wheel de Hatch incluye `app`. Queda pendiente verificar `pip install -e ".[dev]"`.
9. **Archivo de bloqueo.** Hecho en `requirements.lock`, con versiones exactas de las dependencias directas y transitivas del entorno de pruebas en Windows. Queda pendiente regenerarlo en Linux o en Docker para fijar los extras de esa plataforma.
10. **Disponibilidad:** `/readyz` siempre devuelve `ready`; hacer que refleje dependencias reales si se agregan.
11. **Métricas del pronóstico.** Hecho en `experiments/report.py`. El error absoluto acumulado anual se muestra en `forecast_errors.csv` por material y método, y en la sección `Forecast error by class and method` de `backtest.md`.

## P2: decisiones por confirmar con el equipo

12. **Ítems nuevos sin historia.** El playbook pide una estimación pedagógica de `RCA / 12` con el estado `NEW_CODE` y sin MAE. La implementación usa redondeo aleatorio para que la esperanza sea `RCA / 12`. Confirmar que es aceptable.
13. **Restricción de servicio.** Las metas (B 95 %, A 90 %, C 90 %) se aplican a la mediana del servicio simulado. El playbook las llama metas experimentales, no garantías; ADIN debe confirmarlas.
14. **Supuestos de costo.** La tasa de mantenimiento, los multiplicadores de faltante, el costo por orden y el recargo por urgencia son los valores ficticios del playbook. Sustituirlos o acotarlos con valores reales antes de presentar resultados de costo.
15. **SLA internos.** Aprobación de 15 días y recepción de 5 días son supuestos; confirmar que no estén ya incluidos en los plazos de entrega.
16. **Ventana de calibración.** La calibración de políticas usa los últimos 12 meses de desarrollo; el playbook sugiere ventanas de desarrollo móviles (entrenar 24 y validar 12, entrenar 36 y validar 12). Confirmar la elección.
17. **Cambio de dependencia.** `httpx` pasó de dependencia de desarrollo a dependencia normal porque la usa el cliente del asistente.
18. **Muestra mínima por proveedor.** El umbral de 10 recepciones para el perfil de proveedor y material es una propuesta.

## P3: iteraciones posteriores (fuera de la primera entrega)

- Llamado a funciones para el asistente: el Core ejecuta herramientas de una lista permitida con los permisos del usuario y devuelve evidencia. Un adaptador MCP podría venir después.
- La evaluación con origen móvil (*rolling-origin*), si se quiere, debe etiquetarse como un experimento distinto del backtest de horizonte fijo.
- Proveedores alternos: solo con aprobación verificada por el Core; los datos no prueban que existan.
- Comparar más candidatos de pronóstico si el reporte con datos reales muestra que los actuales se quedan cortos en las clases A o B.

## Fuera de alcance aquí

Core, trabajos y procesos en segundo plano, persistencia, autenticación de usuarios finales, frontend y despliegue.
