"""PostgreSQL connection pooling and allowlisted evidence row retrieval."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()

DEFAULT_DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://bdi_user:bdi_pass@localhost:5435/bdi_db")

# Explicit allowlist of operational tables exposed to evidence lookup.
# ground_truth is never stored in PostgreSQL and never allowlisted.
ALLOWED_EVIDENCE_TABLES: dict[str, str] = {
    "scenarios": "scenario_id",
    "competitors": "competitor_id",
    "accounts": "account_id",
    "campaigns": "campaign_id",
    "leads": "lead_id",
    "lead_stage_events": "event_id",
    "opportunities": "opportunity_id",
    "opportunity_stage_events": "event_id",
    "subscriptions": "subscription_id",
    "support_tickets": "ticket_id",
    "external_signals": "signal_id",
    "mrr_ledger": "ledger_id",
    "finance_invoices": "invoice_id",
    "service_deliveries": "delivery_id",
    "team_capacity_monthly": "capacity_id",
    "product_releases": "release_id",
    "it_incidents": "incident_id",
    "procurement_orders": "po_id",
    "legal_contracts": "contract_id",
    "action_items": "action_id",
}

_pool: ConnectionPool | None = None


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None or _pool.closed:
        _pool = ConnectionPool(
            conninfo=get_database_url(),
            min_size=1,
            max_size=8,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None and not _pool.closed:
        _pool.close()
        _pool = None


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    pool = get_pool()
    with pool.connection() as conn:
        yield conn


def fetch_all(conn: psycopg.Connection, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def fetch_one(conn: psycopg.Connection, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def fetch_evidence_rows(
    conn: psycopg.Connection,
    scenario_id: str,
    table: str,
    ids: list[str],
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Fetch raw operational rows from PostgreSQL by explicit allowlisted table and ID list."""
    if table not in ALLOWED_EVIDENCE_TABLES:
        raise ValueError(f"Table '{table}' is not allowlisted for evidence retrieval.")
    if not ids:
        return []
    pk_col = ALLOWED_EVIDENCE_TABLES[table]
    safe_ids = list(dict.fromkeys(str(i) for i in ids))[:limit]
    if table == "scenarios":
        sql = "SELECT * FROM scenarios WHERE scenario_id = ANY(%s) LIMIT %s"
        return fetch_all(conn, sql, (safe_ids, limit))
    if table == "action_items":
        sql = "SELECT * FROM action_items WHERE action_id = ANY(%s) ORDER BY action_id LIMIT %s"
        return fetch_all(conn, sql, (safe_ids, limit))
    sql = f"SELECT * FROM {table} WHERE scenario_id = %s AND {pk_col} = ANY(%s) ORDER BY {pk_col} LIMIT %s"
    return fetch_all(conn, sql, (scenario_id, safe_ids, limit))
