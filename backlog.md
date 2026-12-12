# Backlog

Trabajo pendiente del servicio de analítica y asistente, tomado del playbook del equipo (Playbook 02,
"Analítica predictiva e IA"). Los IDs como `A03` o `R01` son los criterios de aceptación del playbook.
El Core, la base de datos, el frontend y el despliegue se siguen en otros documentos y no se listan aquí.

Última revisión: 2026-12-11 (después del PR #1).

## Estado general

| Área | IDs del playbook | Código | Verificado con datos reales |
|---|---|---|---|
| Política de referencia | A01, A02 | Hecho | Sí: prueba opcional `tests/opt_in` contra la hoja de parámetros (A01) |
| Pronóstico y selección | A03 a A06 | Hecho | A03 sí: prueba opcional del benchmark de MAE; A04 a A06 no |
| Simulación y optimización | A07 a A09 | Hecho | Sí: backtest de los 60 materiales en local (`experiments/real_workbook.py`); el reporte no se publica |
| Riesgo de proveedor y planes D/E | R01 a R03 | Hecho | No |
| Asistente | L01 | Hecho | No se ha probado el modelo real |
| Integración con el Core | INT-03 | Solo pruebas de contrato con fixtures locales | No |
| Reporte de QA | 2+3 / QA | Existe el generador del reporte | Producido en local (CSV, JSON y Markdown en `experiments/reports/`, ignorado por git) |
| CI, lint, tipos y Docker | Lista de CI del playbook | No hecho | n/a |

"Verificado con datos reales" se refiere al libro privado del reto. Debe quedar fuera de este
repositorio público, así que cualquier comprobación con él es local y opcional.

## P0: necesario para dar el playbook por entregado

1. **INT-03: prueba de contrato contra el Core real.**
   - Pedir al responsable del Core el fixture versionado (`fixtures/request-analysis.json`) y `analytics.openapi.yaml`.
   - Validar nuestras respuestas contra el archivo OpenAPI y confirmar que un esquema incompatible devuelve 422.
   - Confirmar que un reintento con la misma entrada devuelve un resultado idéntico.
   - Ejecutar los comandos de humo del playbook (`/healthz` y luego `POST /internal/v1/analyze` con el token bearer).
2. **A03: reproducir el benchmark de pronóstico con el libro real.** (Hecho: `tests/opt_in/test_real_workbook.py`.)
   - Agregar una prueba opcional que lea la ruta del libro de la variable de entorno `RETO_XLSX` y se salte si no está definida.
   - Comprobar el MAE por clase del promedio de 12 meses y de SES (alfa 0,1) con tolerancia de 1e-6, más los dos casos de material del playbook.
   - Usar la columna de demanda solicitada para pronosticar, no la de consumo entregado.
3. **A01 con el libro real como prueba opcional permanente.** (Hecho: la misma prueba compara los materiales A, B y C con la hoja de parámetros: RCA con tolerancia 1e-8 y PP, SM y cantidad exactos; D y E devuelven política nula.)
4. **A08 y QA: ejecutar el backtest y escribir el reporte con datos reales.** (Hecho en local con `python -m experiments.real_workbook <libro>`; falta revisar los resultados con el equipo.)
   - Entrenar una vez hasta el corte de desarrollo, pronosticar los 12 meses de prueba y comparar las políticas de referencia, P90 y optimizada bajo los mismos escenarios.
   - Reportar por clase y por material: referencia y candidatas, supuestos, versiones, semillas, límites y **resultados desfavorables**.
   - Mantener `experiments/reports/` fuera de git (ya está ignorado) y no publicar cifras derivadas de los datos del reto.
5. **Prueba de humo con el modelo de lenguaje real.**
   - Definir `LLM_ENABLED`, `LLM_API_KEY`, `LLM_MODEL` y `LLM_BASE_URL` en el entorno (solo los nombres; nunca subir valores) y ejecutar la prueba opcional.
   - Comprobar si el modelo acepta una instrucción de sistema separada; si la acepta, cambiar `LLM_SYSTEM_MODE` a `instruction`; si no, dejar `inline`.
   - Revisar los límites de uso y los términos vigentes del proveedor antes de cualquier demostración.

## P1: ingeniería y entrega

6. **CI:** `pytest -q`, lint y verificación de tipos, pruebas de contrato, construcción de Docker y prueba de humo.
7. **Docker:** construir y ejecutar la imagen del esqueleto; nunca se ha construido. Ejecutarla con un `ANALYTICS_TOKEN` real.
8. **Empaquetado:** `pip install -e ".[dev]"` falla porque el sistema de construcción no encuentra un paquete. Se arregla con `[tool.hatch.build.targets.wheel] packages = ["app"]` en `pyproject.toml`. (Aplicado; falta verificar con `pip install -e ".[dev]"`, que descarga `hatchling` y requiere autorización para instalar.)
9. **Archivo de bloqueo:** `requirements.lock` ya fija también las dependencias transitivas, tomadas del entorno que pasa las pruebas (Python 3.12, Windows). Pendiente: regenerarlo en Linux o en la imagen de Docker, porque `uvicorn[standard]` trae extras propios de esa plataforma (por ejemplo `uvloop`) que aquí no quedan fijados.
10. **Disponibilidad:** `/readyz` siempre devuelve `ready`; hacer que refleje dependencias reales si se agregan.
11. **Métrica a mostrar:** el error absoluto acumulado anual ya se calcula y está en el JSON del reporte, pero falta mostrarlo en el resumen Markdown y en el CSV.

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
