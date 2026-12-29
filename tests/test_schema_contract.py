"""Static SQL schema contract and live PostgreSQL integrity tests."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from dotenv import load_dotenv

from data_gen.generator import SCENARIO_SPECS, TABLE_ORDER

load_dotenv()
SCHEMA_SQL = Path("database/schema.sql")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://bdi_user:bdi_pass@localhost:5435/bdi_db")


def test_schema_sql_declares_all_26_tables() -> None:
    sql = SCHEMA_SQL.read_text(encoding="utf-8")
    for table in TABLE_ORDER:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql, f"Missing CREATE TABLE for {table}"
    for gov_tbl in ("action_items", "alert_rules", "alert_events", "audit_log", "operating_budgets"):
        assert f"CREATE TABLE IF NOT EXISTS {gov_tbl}" in sql, f"Missing CREATE TABLE for {gov_tbl}"
    assert "ground_truth" not in sql.lower()


def test_live_postgres_has_all_13_scenarios_and_26_tables() -> None:
    expected_ids = {s.scenario_id for s in SCENARIO_SPECS}
    gov_tables = {"action_items", "alert_rules", "alert_events", "audit_log", "operating_budgets"}
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public'
                """
            )
            tables = {r[0] for r in cur.fetchall()}
            assert set(TABLE_ORDER).issubset(tables)
            assert gov_tables.issubset(tables)
            assert "ground_truth" not in tables

            cur.execute("SELECT scenario_id FROM scenarios WHERE scenario_id = ANY(%s)", (list(expected_ids),))
            loaded_ids = {r[0] for r in cur.fetchall()}
            assert loaded_ids == expected_ids

            for table in TABLE_ORDER:
                cur.execute(
                    f"SELECT scenario_id, COUNT(*) FROM {table} WHERE scenario_id = ANY(%s) GROUP BY scenario_id",
                    (list(expected_ids),),
                )
                counts = dict(cur.fetchall())
                assert set(counts.keys()) == expected_ids, f"Missing scenario rows in {table}"
                assert all(c > 0 for c in counts.values()), f"Zero rows in {table}"


def test_live_postgres_mrr_ledger_reconciles_with_subscriptions() -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            for sid in ("BASELINE", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"):
                cur.execute(
                    """
                    SELECT ROUND(COALESCE(SUM(mrr_bhd), 0), 2)
                    FROM subscriptions
                    WHERE scenario_id = %s AND churned_at IS NULL
                    """,
                    (sid,),
                )
                sub_active_mrr = float(cur.fetchone()[0])

                cur.execute(
                    """
                    SELECT ROUND(COALESCE(SUM(amount_bhd), 0), 2)
                    FROM mrr_ledger
                    WHERE scenario_id = %s
                      AND movement_type IN ('opening_seed', 'new_business', 'churn')
                    """,
                    (sid,),
                )
                ledger_net_mrr = float(cur.fetchone()[0])
                assert ledger_net_mrr == pytest.approx(sub_active_mrr, abs=0.05), (
                    f"MRR mismatch in {sid}: ledger={ledger_net_mrr} vs subs={sub_active_mrr}"
                )


def test_live_postgres_zero_red_herring_markers_in_signals() -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT scenario_id, signal_id, source_url, title
                FROM external_signals
                WHERE signal_id ~* '(^|[-_])RH([-_]|$)'
                   OR source_url ILIKE '%red-herring%'
                   OR title ILIKE '%red herring%'
                   OR title ILIKE '%distractor%'
                """
            )
            assert cur.fetchall() == []


def test_live_postgres_no_cross_scenario_fk_corruption() -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM opportunities o
                LEFT JOIN leads l
                  ON l.scenario_id = o.scenario_id AND l.lead_id = o.lead_id
                WHERE l.lead_id IS NULL
                """
            )
            assert cur.fetchone()[0] == 0

            cur.execute(
                """
                SELECT COUNT(*)
                FROM support_tickets t
                LEFT JOIN subscriptions s
                  ON s.scenario_id = t.scenario_id AND s.subscription_id = t.subscription_id
                WHERE s.subscription_id IS NULL
                """
            )
            assert cur.fetchone()[0] == 0

            cur.execute(
                """
                SELECT COUNT(*)
                FROM legal_contracts c
                LEFT JOIN opportunities o
                  ON o.scenario_id = c.scenario_id AND o.opportunity_id = c.opportunity_id
                WHERE o.opportunity_id IS NULL
                """
            )
            assert cur.fetchone()[0] == 0
