"""CLI: `analytics-dashboard simulate --users 2000 --db pulse.duckdb` (synthetic demo data)."""
import argparse
import random
import uuid
from datetime import timedelta

from .store import Store, now_utc


def simulate(store: Store, users: int = 2000, days: int = 42, seed: int = 7) -> int:
    rnd = random.Random(seed)
    now = now_utc()
    rows = []
    for i in range(users):
        uid = f"u{i}"
        t = now - timedelta(days=rnd.uniform(0, days))
        rows.append((uuid.uuid4().hex, uid, "signup", t, 0, "{}"))
        if rnd.random() < 0.55:
            t += timedelta(hours=rnd.uniform(0.1, 48))
            rows.append((uuid.uuid4().hex, uid, "activate", t, 0, "{}"))
            if rnd.random() < 0.35:
                t += timedelta(hours=rnd.uniform(1, 120))
                rows.append((uuid.uuid4().hex, uid, "purchase", t,
                             rnd.choice([1900, 4900, 9900]), "{}"))
            visit = t
            while rnd.random() < 0.8:  # returning sessions decay
                visit += timedelta(days=rnd.expovariate(1 / 4))
                if visit > now:
                    break
                rows.append((uuid.uuid4().hex, uid, "page_view", visit, 0, "{}"))
    return store.insert(rows)


def main() -> None:
    ap = argparse.ArgumentParser(prog="analytics-dashboard")
    ap.add_argument("cmd", choices=["simulate"])
    ap.add_argument("--users", type=int, default=2000)
    ap.add_argument("--db", default="pulse.duckdb")
    a = ap.parse_args()
    print(f"inserted {simulate(Store(a.db), a.users)} events into {a.db}")


if __name__ == "__main__":
    main()
