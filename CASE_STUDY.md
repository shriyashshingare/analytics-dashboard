# Case Study — Analytics Dashboard (Pulse)

**Upwork job type:** Analytics dashboard / KPI dashboard / data visualisation web app
**Typical brief:** "Build a dashboard showing our users, funnels and retention from app events. Mixpanel is too expensive at our volume."

## Problem
Start-ups pay heavily for product analytics, or rely on dashboards whose numbers nobody trusts: funnels that ignore event order, retention that double-counts, events duplicated by retries.

## Solution
A self-hosted analytics service with an ingestion API, columnar storage and a dashboard, built on **metric definitions that are written down and tested**.

## Engineering highlights
- **Correct funnels:** ordered steps within a time window, verified against hand-built cases where naive counting gives the wrong answer.
- **Trustworthy ingestion:** idempotent message IDs, schema validation and clock-skew handling.
- **DuckDB** gives warehouse-style performance with zero infrastructure, and the queries port easily to BigQuery or ClickHouse.

## Demo results
- On a 2,000-user synthetic dataset: about 55% activation and about 35% of activated users purchasing, with retention decaying week over week as designed.
- 5 automated tests with exact expected values.

## Stack
Python, FastAPI, DuckDB (SQL), Pydantic, Chart.js, Docker, GitHub Actions
