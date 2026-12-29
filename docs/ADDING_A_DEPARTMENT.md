# Adding a Department Pack to BDI

BDI separates its **department-agnostic core** (`backend/app/analytics/`) from **pluggable department packs** (`backend/app/analytics/departments/`). With **10 active packs** registered out of the box (`marketing`, `sales`, `support`, `finance`, `operations`, `hr_capacity`, `product`, `it_infra`, `procurement`, `legal_compliance`), adding an 11th department requires zero edits to the anomaly detector, cohort tracer, external correlator, AI pipeline, or verifier.

## Integration Checklist

1. **Define Schema Tables (if needed):** Add composite `(scenario_id, entity_id)` operational tables linked to shared spine keys (`account_id`, `subscription_id`, `opportunity_id`, or `campaign_id`), and register them in `ALLOWED_EVIDENCE_TABLES` inside `backend/app/analytics/db.py`.
2. **Declare Governed KPIs & Lag Edges:** Append metric definitions (`metric_id`, formula, grain, `test_type`, thresholds, lag) and directed `lag_edges` inside `config/metric_tree.yaml`.
3. **Implement `BaseDepartmentModule`:** Create `backend/app/analytics/departments/<dept>_pack.py` implementing:
   - `department_id` (unique slug, e.g. `"finance"` or `"operations"`)
   - `metadata()` returning `DepartmentMetadata` (labels, KPI IDs, chart specs for dynamic UI rendering)
   - `evidence_tables()` listing allowlisted PostgreSQL tables used in citations
   - `run_diagnostics(conn, scenario_id, analysis_start, analysis_end, baseline_start, baseline_end)` returning `DepartmentDiagnosticResult`
   - `get_explorer_payload(...)` returning drill-down tables and chart series
4. **Register the Module:** Add one `registry.register(FinanceDepartmentPack())` call in `create_default_registry()` inside `backend/app/analytics/departments/__init__.py`.

## Example Blueprint: Finance Pack (`finance_pack.py`)

```python
from backend.app.analytics.base_department import BaseDepartmentModule, DepartmentMetadata

class FinanceDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "finance"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="finance",
            display_name="Finance & Pricing Margin",
            description="Monitors discount erosion, gross margin, recognized revenue vs. bookings, and AR aging.",
            owner_role="CFO",
            entry_mode="finance",
            entity_label="Segment / Region",
            primary_tables=["invoices", "discount_approvals"],
            kpi_ids=["discount_rate", "gross_margin_pct", "ar_overdue_90d_rate"],
        )

    def evidence_tables(self) -> list[str]:
        return ["invoices", "discount_approvals"]

    # Implement run_diagnostics(...) and get_explorer_payload(...)
```

## Multi-Industry Reuse

Declarative role mappings under `config/industry_packs/` (`b2b_saas.yaml`, `banking.yaml`, `telecom.yaml`, `manufacturing.yaml`) show how the same engine adapts to **Relationship Bankers** (Banking), **Dealers & Retail Channels** (Telecom), or **Distributors & Fulfillment** (Manufacturing).
