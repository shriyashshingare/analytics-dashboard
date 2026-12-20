"""Ingestion + metrics API + dashboard."""
from __future__ import annotations

import hmac
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .store import Store, now_utc

app = FastAPI(title="Pulse Analytics", version="1.0.0")
store = Store()
MAX_SKEW = timedelta(days=7)


def write_key(x_write_key: str = Header("")) -> None:
    exp = os.getenv("WRITE_KEY", "")
    if not exp or not hmac.compare_digest(x_write_key, exp):
        raise HTTPException(401, "invalid write key")


def read_key(x_read_key: str = Header("")) -> None:
    exp = os.getenv("READ_KEY", "")
    if exp and not hmac.compare_digest(x_read_key, exp):
        raise HTTPException(401, "invalid read key")


class Event(BaseModel):
    message_id: str = Field(min_length=8, max_length=64)
    user_id: str = Field(min_length=1, max_length=128)
    event: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_.:-]+$")
    ts: datetime | None = None
    revenue_cents: int = Field(0, ge=0)
    props: dict = {}


class Batch(BaseModel):
    events: list[Event] = Field(min_length=1, max_length=1000)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/batch", dependencies=[Depends(write_key)])
def ingest(b: Batch) -> dict:
    now = now_utc()
    rows, clamped = [], 0
    for e in b.events:
        ts = e.ts.astimezone(UTC).replace(tzinfo=None) if e.ts and e.ts.tzinfo \
            else (e.ts or now)
        if ts > now + timedelta(minutes=5) or ts < now - MAX_SKEW:
            ts, clamped = now, clamped + 1  # bad device clocks
        rows.append((e.message_id, e.user_id, e.event, ts, e.revenue_cents,
                     json.dumps(e.props)))
    inserted = store.insert(rows)
    return {"received": len(rows), "inserted": inserted, "duplicates": len(rows) - inserted,
            "clamped_timestamps": clamped}


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or now_utc().date()
    return start or end - timedelta(days=29), end


@app.get("/v1/overview", dependencies=[Depends(read_key)])
def overview(start: date | None = None, end: date | None = None) -> dict:
    s, e = _range(start, end)
    daily = store.daily(s, e)
    return {"range": [s.isoformat(), e.isoformat()], **store.active_users(e),
            "revenue_cents": sum(d["revenue_cents"] for d in daily), "daily": daily,
            "top_events": store.top_events(s, e)}


@app.get("/v1/funnel", dependencies=[Depends(read_key)])
def funnel(steps: list[str] = Query(..., min_length=2, max_length=8),
           start: date | None = None, end: date | None = None, window_days: int = 7) -> list:
    s, e = _range(start, end)
    return store.funnel(steps, s, e, timedelta(days=window_days))


@app.get("/v1/retention", dependencies=[Depends(read_key)])
def retention(start: date | None = None, weeks: int = Query(6, ge=1, le=26)) -> list:
    return store.retention(start or now_utc().date() - timedelta(weeks=weeks), weeks)


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return (Path(__file__).parent / "dashboard.html").read_text()
