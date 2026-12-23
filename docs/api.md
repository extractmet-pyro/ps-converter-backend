# API

Interactive documentation: `/docs`. Schema: `/openapi.json`. Namespace `/api/v1`.

## Envelope

`request_id, batch_id, timestamp_utc, state_version, mode, synthetic, data_quality, units, model_version, config_version, data`

NaN and infinity never appear; missing values are `null`. Errors: `{"request_id", "error": {"code", "message", "detail"}}` with 400 invalid transition, 401/403 auth, 404, 409 version conflict, 413 size, 422 schema or range, 429 rate, 503 unavailable.

## Authentication

`POST /api/v1/auth/session {"role": "engineer"}` returns a sandbox token in demo mode. Send `Authorization: Bearer <token>`. Each session is its own tenant. Roles: viewer < operator < adviser < engineer < admin.

## Endpoints

| Method and path | Role | Function |
|---|---|---|
| GET /health/live, /health/ready | none | Process and database readiness |
| GET /config, /materials, /ellingham | viewer | Configuration, library, Gibbs curves |
| POST /materials/reconcile | viewer | Assay to species, with adjustments |
| GET, POST /batches | viewer, operator | List, create. Overrides and materials need engineer |
| GET /batches/{id}/state, /balances, /events, /trends | viewer | Snapshot, reconciliation, ledger, time series |
| POST /batches/{id}/events | operator | Charge, blow, skim, tap, controls, permissives |
| POST /batches/{id}/simulation/{action} | operator | start, pause, resume, step, reset, run_to_end, speed |
| POST /batches/{id}/telemetry | adviser | Shadow ingest; nothing is written to a plant |
| POST /batches/{id}/mpc/jobs | operator | Start an MPC calculation |
| GET, DELETE /jobs/{id} | viewer, operator | Progress and result, cancel |
| POST /batches/{id}/recommendations/{rid}/review | adviser | Record accepted or rejected. Moves nothing |
| POST /scenarios, /schedule | operator, viewer | What-if copy, multi-converter start times |
| GET /batches/{id}/report?format=json,csv,xlsx,html | viewer | Reconciled report |
| POST /batches/{id}/cost | viewer | Cost from your rates |
| GET /batches/{id}/flowsheet, /models, /audit | viewer | Flowsheet balance, model registry, audit |
| WS /ws/batches/{id} | viewer | First message `{"token": "...", "since": n}`; then snapshot, deltas, heartbeat |

## Example

```bash
B=http://127.0.0.1:8000
T=$(curl -s -X POST $B/api/v1/auth/session -H 'Content-Type: application/json' -d '{"role":"engineer"}' | python -c 'import sys,json;print(json.load(sys.stdin)["data"]["token"])')
ID=$(curl -s -X POST $B/api/v1/batches -H "Authorization: Bearer $T" -H 'Content-Type: application/json' -d '{"name":"Manual","auto":false}' | python -c 'import sys,json;print(json.load(sys.stdin)["data"]["batch_id"])')
curl -s -X POST $B/api/v1/batches/$ID/events -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"event_type":"MATTE_CHARGE","mass_kg":1000,"temperature_K":1473.15,"assay_mass_fraction":{"Cu":0.55,"Fe":0.20,"S":0.25},"idempotency_key":"demo-event-001"}'
```

The assay is reconciled to Cu₂S–FeS–Fe₃O₄. The response carries the adjustment per element; an assay that cannot be matched within three standard deviations is rejected. `expected_version` gives optimistic locking. A repeated `idempotency_key` returns the first event with `duplicate: true`.
