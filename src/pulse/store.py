"""DuckDB event store and the metric queries (all in SQL)."""
from __future__ import annotations

import os
import threading
from datetime import UTC, date, datetime, timedelta

import duckdb

DDL = """
CREATE TABLE IF NOT EXISTS events(
  message_id VARCHAR PRIMARY KEY, user_id VARCHAR NOT NULL, event VARCHAR NOT NULL,
  ts TIMESTAMP NOT NULL, revenue_cents BIGINT DEFAULT 0, props JSON, received_at TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
"""


class Store:
    def __init__(self, path: str | None = None):
        self.con = duckdb.connect(path or os.getenv("PULSE_DB", ":memory:"))
        self.con.execute(DDL)
        self.lock = threading.Lock()

    def q(self, sql: str, params: list | None = None) -> list[tuple]:
        with self.lock:
            return self.con.execute(sql, params or []).fetchall()

    def insert(self, rows: list[tuple]) -> int:
        """Insert events, ignoring duplicate message_ids (client retries are safe)."""
        if not rows:
            return 0
        with self.lock:
            before = self.con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            self.con.executemany("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?, now())",
                                 rows)
            return self.con.execute("SELECT COUNT(*) FROM events").fetchone()[0] - before

    # ---------------- metrics ----------------
    def active_users(self, day: date) -> dict:
        def n(days: int) -> int:
            return self.q("SELECT COUNT(DISTINCT user_id) FROM events WHERE ts >= ? AND ts < ?",
                          [day - timedelta(days=days - 1), day + timedelta(days=1)])[0][0]
        dau, wau, mau = n(1), n(7), n(30)
        return {"dau": dau, "wau": wau, "mau": mau,
                "stickiness": round(dau / mau, 3) if mau else 0.0}

    def daily(self, start: date, end: date) -> list[dict]:
        rows = self.q("""
            SELECT CAST(ts AS DATE) d, COUNT(DISTINCT user_id), COUNT(*), SUM(revenue_cents)
            FROM events WHERE ts >= ? AND ts < ? GROUP BY 1 ORDER BY 1""",
                      [start, end + timedelta(days=1)])
        return [{"day": d.isoformat(), "users": u, "events": e, "revenue_cents": int(r or 0)}
                for d, u, e, r in rows]

    def top_events(self, start: date, end: date, limit: int = 10) -> list[dict]:
        return [{"event": e, "count": c, "users": u} for e, c, u in self.q(
            """SELECT event, COUNT(*), COUNT(DISTINCT user_id) FROM events
               WHERE ts >= ? AND ts < ? GROUP BY 1 ORDER BY 2 DESC LIMIT ?""",
            [start, end + timedelta(days=1), limit])]

    def funnel(self, steps: list[str], start: date, end: date,
               window: timedelta = timedelta(days=7)) -> list[dict]:
        """Ordered funnel: step k counts users who did steps 1..k in order, each step after
        the previous one and all within `window` of step 1."""
        prev = None
        out = []
        for i, step in enumerate(steps):
            if i == 0:
                sql = """CREATE OR REPLACE TEMP TABLE f0 AS
                    SELECT user_id, MIN(ts) AS t0, MIN(ts) AS t FROM events
                    WHERE event = ? AND ts >= ? AND ts < ? GROUP BY user_id"""
                params = [step, start, end + timedelta(days=1)]
            else:
                sql = f"""CREATE OR REPLACE TEMP TABLE f{i} AS
                    SELECT p.user_id, p.t0, MIN(e.ts) AS t FROM {prev} p
                    JOIN events e ON e.user_id = p.user_id AND e.event = ?
                     AND e.ts > p.t AND e.ts <= p.t0 + to_seconds(?)
                    GROUP BY p.user_id, p.t0"""
                params = [step, int(window.total_seconds())]
            with self.lock:
                self.con.execute(sql, params)
                n = self.con.execute(f"SELECT COUNT(*) FROM f{i}").fetchone()[0]
            first = out[0]["users"] if out else n
            out.append({"step": step, "users": n,
                        "conversion": round(n / first, 3) if first else 0.0,
                        "from_previous": round(n / out[-1]["users"], 3)
                        if out and out[-1]["users"] else (1.0 if n else 0.0)})
            prev = f"f{i}"
        return out

    def retention(self, start: date, weeks: int = 6) -> list[dict]:
        """Weekly cohorts by first-seen week; % of cohort active in each later week."""
        rows = self.q("""
            WITH first AS (SELECT user_id, date_trunc('week', MIN(ts)) AS cohort
                           FROM events GROUP BY 1),
                 act AS (SELECT DISTINCT user_id, date_trunc('week', ts) AS wk FROM events)
            SELECT f.cohort, CAST(datediff('week', f.cohort, a.wk) AS INT) AS k,
                   COUNT(DISTINCT a.user_id)
            FROM first f JOIN act a USING(user_id)
            WHERE f.cohort >= date_trunc('week', CAST(? AS DATE))
            GROUP BY 1, 2 ORDER BY 1, 2""", [start])
        cohorts: dict = {}
        for c, k, n in rows:
            cohorts.setdefault(c, {})[k] = n
        out = []
        for c, ks in sorted(cohorts.items()):
            size = ks.get(0, 0)
            out.append({"cohort": c.date().isoformat(), "size": size,
                        "weeks": [round(ks.get(k, 0) / size, 3) if size else 0.0
                                  for k in range(weeks)]})
        return out


def now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
