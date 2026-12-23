# Step 1 & Phase 0 Audit Log

## Foundation Verification

- **Schema:** 14 operational PostgreSQL 16 tables with composite `(scenario_id, entity_id)` primary and foreign keys (`database/schema.sql`).
- **Data Generator:** Seeded stdlib generator (`seed=42`, `2025-01-01` to `2026-12-31`, `Asia/Bahrain`, `BHD`) creating `BASELINE` + `S1`–`S6` across 10 campaigns (7 channels), 8 sales reps (3 regional teams), and 3 tracked competitors.
- **Loader:** Transactional `psycopg` v3 `COPY` loader (`data_gen/load_scenario.py`) enforcing FK topological order and excluding `ground_truth.json`.

## Anti-Leakage Controls Verified

1. **Neutral External Signal Identifiers:** All signals use opaque chronological IDs (`SIG-2025-001`, `SIG-2026-001`, `SIG-2026-002`) and neutral URLs (`https://replay.local/market-feed/...`). Zero distractor tokens appear in PostgreSQL or CSV fixtures.
2. **Unified Reason Taxonomies:** `loss_reason` (6 values) and `churn_reason` (5 values) use consistent `snake_case` enums with non-zero baseline shares across `BASELINE` and `S1`–`S6`.
3. **Year-2 Seasonal Evaluation Window (`S6`):** `S6` evaluates `2026-07-01` to `2026-08-31` against `2025-07-01` to `2025-08-31`, with operational tables matching `BASELINE` row-for-row.
