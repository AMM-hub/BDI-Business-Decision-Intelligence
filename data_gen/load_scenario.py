"""Transactional psycopg v3 COPY loader for BDI scenarios.

Loads operational CSV files strictly in foreign-key topological order.
Never reads or loads ground_truth.json into PostgreSQL.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from data_gen.generator import GENERATED_ROOT, SCENARIO_SPECS, TABLE_ORDER

DEFAULT_SCENARIO_IDS = tuple(spec.scenario_id for spec in SCENARIO_SPECS)


def load_scenario(
    conn: psycopg.Connection,
    scenario_dir: Path,
    scenario_id: str,
    replace: bool = False,
) -> dict[str, int]:
    if not scenario_dir.exists():
        raise FileNotFoundError(f"Scenario directory not found: {scenario_dir}")

    counts: dict[str, int] = {}
    with conn.transaction():
        with conn.cursor() as cur:
            if replace:
                # Delete bottom-up in reverse topological FK order to avoid slow row-by-row cascades.
                for tbl in reversed(TABLE_ORDER):
                    cur.execute(f"DELETE FROM {tbl} WHERE scenario_id = %s", (scenario_id,))

            for table in TABLE_ORDER:
                csv_path = scenario_dir / f"{table}.csv"
                if not csv_path.exists():
                    raise FileNotFoundError(f"Missing CSV file: {csv_path}")

                with csv_path.open("r", encoding="utf-8", newline="") as fh:
                    header_line = fh.readline().strip()
                    if not header_line:
                        raise ValueError(f"Empty CSV file: {csv_path}")
                    cols = header_line.split(",")
                    col_sql = ", ".join(cols)
                    fh.seek(0)
                    copy_sql = (
                        f"COPY {table} ({col_sql}) FROM STDIN "
                        "WITH (FORMAT csv, HEADER true, NULL '')"
                    )
                    with cur.copy(copy_sql) as copy:
                        while chunk := fh.read(65536):
                            copy.write(chunk)

                cur.execute(f"SELECT COUNT(*) FROM {table} WHERE scenario_id = %s", (scenario_id,))
                counts[table] = int(cur.fetchone()[0])

    return counts


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Load BDI scenario CSVs into PostgreSQL.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="Load BASELINE and S1-S12")
    group.add_argument("--scenario", type=str, help="Load a single scenario_id")
    parser.add_argument("--replace", action="store_true", help="Delete existing rows for target scenario_id before loading")
    parser.add_argument("--data-dir", type=Path, default=GENERATED_ROOT, help="Generated data root")
    parser.add_argument("--database-url", type=str, default=os.getenv("DATABASE_URL"), help="PostgreSQL connection URL")
    args = parser.parse_args()

    if not args.database_url:
        raise SystemExit("DATABASE_URL must be set via .env, environment, or --database-url.")

    targets = list(DEFAULT_SCENARIO_IDS) if args.all else [args.scenario]
    with psycopg.connect(args.database_url) as conn:
        if args.all and args.replace:
            # Fast single-shot wipe of scenario tables; persistent governance tables do not FK scenarios.
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("TRUNCATE TABLE scenarios CASCADE")
            per_scenario_replace = False
        else:
            per_scenario_replace = args.replace

        for sid in targets:
            counts = load_scenario(conn, args.data_dir / sid, sid, replace=per_scenario_replace)
            print(
                f"Loaded {sid:8s} | leads={counts['leads']:5d} opps={counts['opportunities']:5d} "
                f"subs={counts['subscriptions']:4d} inv={counts['finance_invoices']:5d} "
                f"del={counts['service_deliveries']:4d} cap={counts['team_capacity_monthly']:3d} "
                f"rel={counts['product_releases']:4d} it={counts['it_incidents']:4d} "
                f"po={counts['procurement_orders']:4d} lgl={counts['legal_contracts']:5d} "
                f"ledger={counts['mrr_ledger']:5d} signals={counts['external_signals']:2d}"
            )


if __name__ == "__main__":
    main()
