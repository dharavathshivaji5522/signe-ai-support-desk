"""SQLite data layer for Signe orders, stock, tickets and metrics.

SQLite keeps the project dependency-free and easy to run anywhere. All access goes
through this module, so moving to PostgreSQL later means changing one file.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import config

_LOCK = threading.Lock()
_INITIALISED: set[str] = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_inr INTEGER NOT NULL,
    personalised INTEGER NOT NULL DEFAULT 0,
    bulk_tiers TEXT NOT NULL DEFAULT '[]',
    lead_time_days INTEGER NOT NULL DEFAULT 7
);
CREATE TABLE IF NOT EXISTS stock (
    product_id TEXT NOT NULL,
    size TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    PRIMARY KEY (product_id, size)
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    product_id TEXT NOT NULL,
    size TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    amount_inr INTEGER NOT NULL,
    status TEXT NOT NULL,
    courier TEXT,
    awb TEXT,
    eta TEXT,
    delivered_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exchanges (
    exchange_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    from_size TEXT NOT NULL,
    to_size TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refunds (
    refund_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    amount_inr INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    summary TEXT NOT NULL,
    order_id TEXT,
    customer_contact TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    external_ref TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    thread_id TEXT,
    final_agent TEXT,
    tools TEXT,
    escalated INTEGER NOT NULL DEFAULT 0,
    blocked INTEGER NOT NULL DEFAULT 0,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
"""


def now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def connection(path: Path | None = None):
    db_path = Path(path or config.DB_PATH)
    with _LOCK:
        conn = _connect(db_path)
        try:
            if str(db_path) not in _INITIALISED:
                conn.executescript(SCHEMA)
                if not conn.execute("SELECT 1 FROM products LIMIT 1").fetchone():
                    _seed(conn, config.SEED_PATH)
                _INITIALISED.add(str(db_path))
            yield conn
            conn.commit()
        finally:
            conn.close()


def reset(path: Path | None = None) -> None:
    """Drop and re-create the database from the seed file (used by tests and evals)."""
    db_path = Path(path or config.DB_PATH)
    _INITIALISED.discard(str(db_path))
    if db_path.exists():
        db_path.unlink()
    with connection(db_path):
        pass


def _seed(conn: sqlite3.Connection, seed_path: Path) -> None:
    data = json.loads(Path(seed_path).read_text())
    for p in data["products"]:
        conn.execute(
            "INSERT INTO products VALUES (?,?,?,?,?,?)",
            (
                p["product_id"],
                p["name"],
                p["price_inr"],
                int(p.get("personalised", False)),
                json.dumps(p.get("bulk_tiers", [])),
                p.get("lead_time_days", 7),
            ),
        )
        for size, qty in p["stock"].items():
            conn.execute("INSERT INTO stock VALUES (?,?,?)", (p["product_id"], size, qty))
    t = now()
    for o in data["orders"]:
        eta = _iso(t + timedelta(days=o["eta_days"])) if "eta_days" in o else None
        delivered = (
            _iso(t - timedelta(days=o["delivered_days_ago"])) if "delivered_days_ago" in o else None
        )
        conn.execute(
            "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                o["order_id"],
                o["customer_name"],
                o["phone"],
                o["product_id"],
                o["size"],
                o.get("quantity", 1),
                o["amount_inr"],
                o["status"],
                o.get("courier"),
                o.get("awb"),
                eta,
                delivered,
                _iso(t - timedelta(days=10)),
            ),
        )
    meta = conn.execute("SELECT name FROM sqlite_master WHERE name='meta'").fetchone()
    if not meta:
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute(
        "INSERT OR REPLACE INTO meta VALUES ('size_chart', ?)",
        (json.dumps(data.get("size_chart_chest_inches", {})),),
    )


def row(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else None


def rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def next_id(conn: sqlite3.Connection, table: str, column: str, prefix: str) -> str:
    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return f"{prefix}-{count + 1:04d}"


def log_turn(
    channel: str,
    thread_id: str | None,
    final_agent: str | None,
    tools: list[str],
    escalated: bool,
    blocked: bool,
    latency_ms: int,
) -> None:
    with connection() as conn:
        conn.execute(
            "INSERT INTO turns (channel, thread_id, final_agent, tools, escalated, blocked,"
            " latency_ms, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                channel,
                thread_id,
                final_agent,
                json.dumps(tools),
                int(escalated),
                int(blocked),
                latency_ms,
                _iso(now()),
            ),
        )
