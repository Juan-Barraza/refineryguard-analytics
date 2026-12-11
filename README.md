# Demand Analysis API: analytics and assistant

Private analytics service for spare-parts inventory. It receives a versioned snapshot of materials,
purchase orders and maintenance plans, and returns explainable numeric recommendations: what to
order, how much, when, and how risky it is not to. It also exposes a small assistant that explains
results that were already computed.

It never reads a database and never changes anything. The Core application authenticates users,
loads the data, calls this service, and stores the results.

> **Status:** hackathon prototype. Costs, service targets and internal approval/receipt days are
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

`analyze` request (summary): `schema_version` (`"1.0"`), `run_id`, `as_of`, `seed`, `horizon_months`,
`iterations`, `mode`, `snapshot_hash`, `costs`, `materials`, `orders`, `plans`. Each result contains the
forecast, risk, proposal (PP/SM/qty), `action` (`EXPEDITE`, `BUY`, `REVIEW_POLICY`, `REVIEW_PLAN`,
`NONE`), `due_on`, `priority`, `reason_codes`, `requires_technical`, the simulation summary, and
`plan_actions` for D/E. The same input and seed always give the same output. The exact models are in
`app/schemas/`.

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

## Known limits

- The nested Core fixture was not available, so contract tests use local fixtures; compatibility with
  the real Core is still to be verified.
- `pip install -e .` fails because the build backend finds no package for the project name. Install
  from `requirements.lock`; tests use `pythonpath = ["."]`.
- Lead times are converted to months with `ceil(days / 30)` and a minimum of 1, a deliberate
  simplification.
- Expected values are fractional; physical quantities are integers. Reports keep them separate.
- Alternative suppliers are never assumed; they need verified approval from the Core.
