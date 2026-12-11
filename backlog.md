# Backlog

Pending work for the analytics and assistant service, taken from the team playbook (Playbook 02,
"Analítica predictiva e IA"). IDs such as `A03` or `R01` are the playbook's acceptance criteria.
Core, database, frontend and deployment are tracked in other documents and are not listed here.

Last reviewed: 2026-12-11 (after PR #1).

## Status at a glance

| Area | Playbook IDs | Code | Verified with real data |
|---|---|---|---|
| Reference policy | A01, A02 | Done | Reference rule checked against the parameter sheet locally (not part of the repo) |
| Forecasting and selection | A03 to A06 | Done | No |
| Simulation and optimization | A07 to A09 | Done | No |
| Supply risk and D/E plans | R01 to R03 | Done | No |
| Assistant | L01 | Done | Real model not tried |
| Integration with the Core | INT-03 | Contract tests on local fixtures only | No |
| QA report | 2+3 / QA | Report writer exists | Not produced |
| CI, lint, types, Docker | Playbook CI list | Not done | n/a |

"Verified with real data" means the private challenge workbook. It must stay out of this public
repository, so any such check is local and opt-in.

## P0: needed to call the playbook delivered

1. **INT-03: contract test against the real Core.**
   - Get the versioned fixture (`fixtures/request-analysis.json`) and `analytics.openapi.yaml` from the Core owner.
   - Validate our responses against the OpenAPI file and confirm that incompatible schemas return 422.
   - Confirm that a retry with the same input returns an identical result.
   - Run the smoke commands from the playbook (`/healthz`, then `POST /internal/v1/analyze` with the bearer token).
2. **A03: reproduce the forecast benchmark on the real workbook.**
   - Add an opt-in test that reads the workbook path from the `RETO_XLSX` environment variable and skips when it is unset.
   - Check the per-class MAE of the 12-month baseline and of SES (alpha 0.1) within 1e-6, plus the two material cases in the playbook.
   - Use the requested-demand column for forecasting, not the delivered-consumption column.
3. **A01 on the real workbook as a permanent opt-in test.** The 70 stocked materials match the parameter sheet today (checked by hand, locally); turn that check into the same kind of opt-in test.
4. **A08 and QA: run the backtest and write the report with real data.**
   - Train once up to the development cutoff, forecast the 12 test months, compare reference, P90 and optimized policies on the same scenarios.
   - Report by class and by material: baseline and candidates, assumptions, versions, seeds, limits, and **unfavorable results**.
   - Keep `experiments/reports/` out of git (already ignored) and do not publish figures derived from the challenge data.
5. **Real language-model smoke test.**
   - Set `LLM_ENABLED`, `LLM_API_KEY`, `LLM_MODEL` and `LLM_BASE_URL` in the environment (names only, never commit values) and run the opt-in test.
   - Check whether the model accepts a separate system instruction; if it does, switch `LLM_SYSTEM_MODE` to `instruction`, otherwise keep `inline`.
   - Check the provider's current rate limits and terms before any demo.

## P1: engineering and delivery

6. **CI:** `pytest -q`, lint and type checks, contract tests, Docker build and smoke test.
7. **Docker:** build and run the image from the scaffold; it has never been built. Run it with a real `ANALYTICS_TOKEN`.
8. **Packaging:** `pip install -e ".[dev]"` fails because the build backend finds no package. Fix with `[tool.hatch.build.targets.wheel] packages = ["app"]` in `pyproject.toml`.
9. **Lockfile:** `requirements.lock` only pins direct dependencies; generate a full transitive lock before deployment.
10. **Readiness:** `/readyz` always returns `ready`; make it reflect real dependencies if any are added.
11. **Missing metric:** the playbook lists the accumulated annual absolute error next to MAE, bias and simulated service; only MAE, bias and service are reported today.

## P2: decisions to confirm with the team

12. **New items without history.** The playbook asks for a teaching estimate of `RCA / 12` with the `NEW_CODE` state and no MAE. The implementation uses randomized rounding so that the expectation is `RCA / 12`. Confirm that this is acceptable.
13. **Service constraint.** Targets (B 95 %, A 90 %, C 90 %) are applied to the median simulated service. The playbook calls them experimental targets, not guarantees; ADIN should confirm them.
14. **Cost assumptions.** Holding rate, shortage multipliers, order cost and urgency surcharge are the playbook's fictitious values. Replace or bound them with real values before presenting cost results.
15. **Internal SLAs.** Approval 15 days and receipt 5 days are assumptions; confirm they are not already included in the lead times.
16. **Calibration window.** Policy calibration uses the latest 12 development months; the playbook suggests rolling development windows (train 24 and validate 12, train 36 and validate 12). Confirm the choice.
17. **Dependency change.** `httpx` moved from development to runtime dependencies because the assistant client uses it.
18. **Supplier minimum sample.** The threshold of 10 receipts for the supplier-and-material profile is a proposal.

## P3: later iterations (explicitly out of the first delivery)

- Function calling for the assistant: the Core executes allow-listed tools with the user's permissions and returns evidence. An MCP adapter could come after that.
- Rolling-origin evaluation, if wanted, must be labelled as a different experiment from the fixed-horizon backtest.
- Alternative suppliers: only with approval verified by the Core; the data does not prove they exist.
- Compare more forecasting candidates if the real-data report shows the current ones fall short for class A or B.

## Not in scope here

Core, jobs and workers, persistence, authentication of end users, frontend and deployment.
