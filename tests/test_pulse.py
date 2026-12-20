import os
from datetime import date, datetime, timedelta

os.environ.update(WRITE_KEY="wk", READ_KEY="rk")

from fastapi.testclient import TestClient

from pulse.api import app
from pulse.cli import simulate
from pulse.store import Store, now_utc

D0 = datetime(2026, 11, 2, 9)  # Monday


def ev(mid, uid, name, dt, rev=0):
    return (f"m{mid:07d}", uid, name, dt, rev, "{}")


def small() -> Store:
    s = Store(":memory:")
    s.insert([
        ev(1, "a", "signup", D0), ev(2, "a", "activate", D0 + timedelta(hours=1)),
        ev(3, "a", "purchase", D0 + timedelta(days=2), 4900),
        ev(4, "b", "signup", D0), ev(5, "b", "purchase", D0 + timedelta(hours=2), 1900),  # skipped
        ev(6, "c", "activate", D0), ev(7, "c", "signup", D0 + timedelta(hours=1)),  # wrong order
        ev(8, "c", "activate", D0 + timedelta(days=9)),  # outside 7-day window
        ev(9, "d", "signup", D0 + timedelta(days=7)),  # week-2 cohort
        ev(10, "a", "page_view", D0 + timedelta(days=8)),
        ev(11, "d", "page_view", D0 + timedelta(days=14)),
    ])
    return s


def test_funnel_is_ordered_and_windowed():
    f = small().funnel(["signup", "activate", "purchase"], date(2026, 11, 1), date(2026, 11, 30))
    assert [x["users"] for x in f] == [4, 1, 1]
    assert f[1]["conversion"] == 0.25 and f[2]["from_previous"] == 1.0


def test_retention_cohorts():
    r = small().retention(date(2026, 11, 1), weeks=3)
    # users a and c were active again in week 1
    assert r[0] == {"cohort": "2026-11-02", "size": 3, "weeks": [1.0, 0.667, 0.0]}
    assert r[1] == {"cohort": "2026-11-09", "size": 1, "weeks": [1.0, 1.0, 0.0]}


def test_active_users_and_revenue():
    s = small()
    au = s.active_users(date(2026, 11, 2))
    assert au["dau"] == 3 and au["mau"] == 3
    assert sum(d["revenue_cents"] for d in s.daily(date(2026, 11, 1), date(2026, 11, 30))) == 6800


def test_ingestion_auth_dedupe_and_validation():
    c = TestClient(app)
    batch = {"events": [{"message_id": "abcdefgh1", "user_id": "u1", "event": "signup"},
                        {"message_id": "abcdefgh2", "user_id": "u1", "event": "purchase",
                         "revenue_cents": 990, "ts": "2001-01-01T00:00:00Z"}]}
    assert c.post("/v1/batch", json=batch).status_code == 401
    r = c.post("/v1/batch", json=batch, headers={"x-write-key": "wk"}).json()
    assert r == {"received": 2, "inserted": 2, "duplicates": 0, "clamped_timestamps": 1}
    assert c.post("/v1/batch", json=batch, headers={"x-write-key": "wk"}).json()["duplicates"] == 2
    bad = {"events": [{"message_id": "abcdefgh3", "user_id": "u", "event": "Bad Name!"}]}
    assert c.post("/v1/batch", json=bad, headers={"x-write-key": "wk"}).status_code == 422
    o = c.get("/v1/overview", headers={"x-read-key": "rk"}).json()
    assert o["dau"] == 1 and o["revenue_cents"] == 990
    assert c.get("/v1/overview").status_code == 401


def test_simulation_produces_sane_metrics():
    s = Store(":memory:")
    assert simulate(s, users=500) > 500
    today = now_utc().date()
    f = s.funnel(["signup", "activate", "purchase"], today - timedelta(days=60), today)
    assert f[0]["users"] == 500 and 0.4 < f[1]["conversion"] < 0.7
    assert f[2]["users"] < f[1]["users"]
