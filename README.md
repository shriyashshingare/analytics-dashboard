# Analytics Dashboard (Pulse)

A self-hosted product-analytics service, a lightweight Mixpanel/Amplitude alternative. Apps send events, and the dashboard shows **DAU/WAU/MAU, stickiness, revenue, top events, ordered conversion funnels and weekly retention cohorts**.

## Features
- **Ingestion API** (`POST /v1/batch`, up to 1,000 events): write-key auth, strict schema (snake_case event names), **idempotent on `message_id`** so SDK retries never double-count, and **clock-skew clamping** for devices with wrong clocks.
- **DuckDB** columnar storage. All metrics are single SQL queries and stay fast at millions of events.
- **Metrics API** (optional read key):
  - `/v1/overview`: DAU, WAU, MAU, stickiness, revenue, daily series, top events
  - `/v1/funnel?steps=a&steps=b&steps=c&window_days=7`: **ordered** steps within a conversion window, with overall and step-to-step rates
  - `/v1/retention?weeks=6`: weekly first-seen cohorts × activity
- **Dashboard** at `/` (Chart.js): KPI tiles, active-users trend, funnel bars and a retention heat-map.
- `analytics-dashboard simulate`: a realistic synthetic dataset for demos.

## Quick start
```bash
pip install -e ".[dev]"
analytics-dashboard simulate --users 2000 --db pulse.duckdb
WRITE_KEY=wk PULSE_DB=pulse.duckdb uvicorn pulse.api:app --reload   # http://localhost:8000
curl -X POST localhost:8000/v1/batch -H 'x-write-key: wk' -H 'content-type: application/json' \
  -d '{"events":[{"message_id":"evt_00000001","user_id":"u42","event":"signup"}]}'
```

## Metric definitions
- **Funnel:** a user counts at step *k* only if they did steps 1…*k* in order, each after the previous one, all within the window of step 1.
- **Retention:** cohort = ISO week of a user's first event. Week *n* = share of the cohort active *n* weeks later.

## Tests
`pytest -q` runs 5 tests on hand-built data with known answers: the funnel excludes out-of-order and out-of-window users, exact retention matrix, DAU/MAU, revenue, auth, de-duplication, timestamp clamping, schema validation and a simulation sanity check.
