-- Business Decision Intelligence (BDI) — PostgreSQL 16 Operational Schema
-- All operational tables are isolated by composite (scenario_id, entity_id) keys.
-- Evaluation ground truth is strictly excluded from this database.

CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id          TEXT PRIMARY KEY,
    name                 TEXT NOT NULL,
    description          TEXT NOT NULL,
    industry_pack        TEXT NOT NULL DEFAULT 'b2b_saas',
    currency             CHAR(3) NOT NULL DEFAULT 'BHD',
    window_start         DATE NOT NULL,
    window_end           DATE NOT NULL,
    analysis_start       DATE NOT NULL,
    analysis_end         DATE NOT NULL,
    baseline_start       DATE NOT NULL,
    baseline_end         DATE NOT NULL,
    default_entry_mode   TEXT NOT NULL CHECK (default_entry_mode IN (
        'outcome_first', 'marketing', 'sales', 'support', 'finance', 'operations',
        'hr_capacity', 'product', 'it_infra', 'procurement', 'legal_compliance'
    )),
    trigger_question     TEXT NOT NULL,
    seed                 INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS competitors (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    competitor_id        TEXT NOT NULL,
    name                 TEXT NOT NULL,
    primary_regions      TEXT NOT NULL,
    target_segments      TEXT NOT NULL,
    positioning          TEXT NOT NULL,
    is_watched           BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (scenario_id, competitor_id)
);

CREATE TABLE IF NOT EXISTS accounts (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    account_id           TEXT NOT NULL,
    company_name         TEXT NOT NULL,
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment              TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    industry             TEXT NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scenario_id, account_id)
);

CREATE TABLE IF NOT EXISTS campaigns (
    scenario_id                TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    campaign_id                TEXT NOT NULL,
    name                       TEXT NOT NULL,
    channel                    TEXT NOT NULL CHECK (channel IN (
                                   'paid_search', 'linkedin', 'social_media',
                                   'partner_referral', 'organic_seo', 'webinar', 'outbound'
                               )),
    target_region              TEXT NOT NULL,
    target_segment             TEXT NOT NULL,
    planned_monthly_budget_bhd NUMERIC(12, 2) NOT NULL CHECK (planned_monthly_budget_bhd >= 0),
    start_date                 DATE NOT NULL,
    end_date                   DATE NOT NULL,
    PRIMARY KEY (scenario_id, campaign_id),
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS leads (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    lead_id              TEXT NOT NULL,
    campaign_id          TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment              TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    icp_score            NUMERIC(5, 2) NOT NULL CHECK (icp_score BETWEEN 0 AND 100),
    assigned_rep_id      TEXT NOT NULL,
    assigned_team        TEXT NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL,
    first_response_at    TIMESTAMPTZ,
    current_stage        TEXT NOT NULL CHECK (current_stage IN ('Lead', 'MQL', 'SQL', 'Disqualified')),
    PRIMARY KEY (scenario_id, lead_id),
    FOREIGN KEY (scenario_id, campaign_id) REFERENCES campaigns (scenario_id, campaign_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    CHECK (first_response_at IS NULL OR first_response_at >= created_at)
);

CREATE TABLE IF NOT EXISTS lead_stage_events (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    event_id             TEXT NOT NULL,
    lead_id              TEXT NOT NULL,
    stage                TEXT NOT NULL CHECK (stage IN ('Lead', 'MQL', 'SQL', 'Disqualified')),
    entered_at           TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scenario_id, event_id),
    FOREIGN KEY (scenario_id, lead_id) REFERENCES leads (scenario_id, lead_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS opportunities (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    opportunity_id       TEXT NOT NULL,
    lead_id              TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    campaign_id          TEXT NOT NULL,
    owner_rep_id         TEXT NOT NULL,
    owner_team           TEXT NOT NULL,
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment              TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    acv_bhd              NUMERIC(12, 2) NOT NULL CHECK (acv_bhd > 0),
    created_at           TIMESTAMPTZ NOT NULL,
    closed_at            TIMESTAMPTZ,
    outcome              TEXT NOT NULL CHECK (outcome IN ('open', 'won', 'lost')),
    loss_reason          TEXT CHECK (loss_reason IS NULL OR loss_reason IN (
                             'no_decision', 'competitor_pricing', 'competitor_feature',
                             'poor_fit', 'timing', 'slow_follow_up'
                         )),
    competitor_id        TEXT,
    PRIMARY KEY (scenario_id, opportunity_id),
    FOREIGN KEY (scenario_id, lead_id) REFERENCES leads (scenario_id, lead_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, campaign_id) REFERENCES campaigns (scenario_id, campaign_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, competitor_id) REFERENCES competitors (scenario_id, competitor_id) ON DELETE SET NULL,
    CHECK (closed_at IS NULL OR closed_at >= created_at),
    CHECK (outcome <> 'lost' OR loss_reason IS NOT NULL),
    CHECK (outcome <> 'won' OR loss_reason IS NULL)
);

CREATE TABLE IF NOT EXISTS opportunity_stage_events (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    event_id             TEXT NOT NULL,
    opportunity_id       TEXT NOT NULL,
    stage                TEXT NOT NULL CHECK (stage IN ('Qualified', 'Demo', 'Proposal', 'Closed Won', 'Closed Lost')),
    entered_at           TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scenario_id, event_id),
    FOREIGN KEY (scenario_id, opportunity_id) REFERENCES opportunities (scenario_id, opportunity_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS subscriptions (
    scenario_id              TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    subscription_id          TEXT NOT NULL,
    account_id               TEXT NOT NULL,
    opportunity_id           TEXT NOT NULL,
    campaign_id              TEXT NOT NULL,
    region                   TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment                  TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    mrr_bhd                  NUMERIC(12, 2) NOT NULL CHECK (mrr_bhd > 0),
    started_at               DATE NOT NULL,
    churned_at               DATE,
    churn_reason             TEXT CHECK (churn_reason IS NULL OR churn_reason IN (
                                 'business_change', 'budget_cut', 'low_adoption',
                                 'onboarding_support_issue', 'competitor_switch'
                             )),
    onboarding_completed_at  DATE,
    PRIMARY KEY (scenario_id, subscription_id),
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, opportunity_id) REFERENCES opportunities (scenario_id, opportunity_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, campaign_id) REFERENCES campaigns (scenario_id, campaign_id) ON DELETE CASCADE,
    CHECK (churned_at IS NULL OR churned_at >= started_at),
    CHECK (churned_at IS NULL OR churn_reason IS NOT NULL),
    CHECK (churned_at IS NOT NULL OR churn_reason IS NULL)
);

CREATE TABLE IF NOT EXISTS support_tickets (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    ticket_id            TEXT NOT NULL,
    subscription_id      TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    category             TEXT NOT NULL CHECK (category IN ('onboarding', 'technical', 'billing', 'feature_request')),
    priority             TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high', 'critical')),
    created_at           TIMESTAMPTZ NOT NULL,
    first_response_hours NUMERIC(8, 2) NOT NULL CHECK (first_response_hours >= 0),
    resolution_hours     NUMERIC(8, 2) NOT NULL CHECK (resolution_hours >= first_response_hours),
    sla_target_hours     NUMERIC(8, 2) NOT NULL CHECK (sla_target_hours > 0),
    sla_breached         BOOLEAN NOT NULL,
    csat_score           NUMERIC(3, 2) CHECK (csat_score IS NULL OR csat_score BETWEEN 1 AND 5),
    PRIMARY KEY (scenario_id, ticket_id),
    FOREIGN KEY (scenario_id, subscription_id) REFERENCES subscriptions (scenario_id, subscription_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS campaign_daily_metrics (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    metric_date          DATE NOT NULL,
    campaign_id          TEXT NOT NULL,
    spend_bhd            NUMERIC(12, 2) NOT NULL CHECK (spend_bhd >= 0),
    impressions          INTEGER NOT NULL CHECK (impressions >= 0),
    clicks               INTEGER NOT NULL CHECK (clicks >= 0 AND clicks <= impressions),
    PRIMARY KEY (scenario_id, metric_date, campaign_id),
    FOREIGN KEY (scenario_id, campaign_id) REFERENCES campaigns (scenario_id, campaign_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS market_daily_metrics (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    metric_date          DATE NOT NULL,
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    demand_index         NUMERIC(8, 3) NOT NULL CHECK (demand_index >= 0),
    sector_search_index  NUMERIC(8, 3) NOT NULL CHECK (sector_search_index >= 0),
    seasonal_factor      NUMERIC(6, 3) NOT NULL CHECK (seasonal_factor > 0),
    PRIMARY KEY (scenario_id, metric_date, region)
);

CREATE TABLE IF NOT EXISTS mrr_ledger (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    ledger_id            TEXT NOT NULL,
    ledger_month         DATE NOT NULL,
    subscription_id      TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    movement_type        TEXT NOT NULL CHECK (movement_type IN ('opening_seed', 'new_business', 'recurring', 'churn')),
    amount_bhd           NUMERIC(12, 2) NOT NULL,
    PRIMARY KEY (scenario_id, ledger_id),
    FOREIGN KEY (scenario_id, subscription_id) REFERENCES subscriptions (scenario_id, subscription_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS external_signals (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    signal_id            TEXT NOT NULL,
    published_date       DATE NOT NULL,
    signal_scope         TEXT NOT NULL CHECK (signal_scope IN ('local_gcc_macro', 'global_macro', 'competitor_move')),
    signal_type          TEXT NOT NULL CHECK (signal_type IN (
                             'pricing_change', 'feature_launch', 'promo_campaign',
                             'macro_demand', 'interest_rate', 'regulatory', 'industry_index'
                         )),
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE', 'GCC', 'GLOBAL')),
    segment              TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise', 'ALL')),
    competitor_id        TEXT,
    title                TEXT NOT NULL,
    summary              TEXT NOT NULL,
    source_name          TEXT NOT NULL,
    source_url           TEXT NOT NULL,
    is_live_ingested     BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (scenario_id, signal_id),
    FOREIGN KEY (scenario_id, competitor_id) REFERENCES competitors (scenario_id, competitor_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS finance_invoices (
    scenario_id            TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    invoice_id             TEXT NOT NULL,
    account_id             TEXT NOT NULL,
    subscription_id        TEXT NOT NULL,
    region                 TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment                TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    issued_date            DATE NOT NULL,
    due_date               DATE NOT NULL,
    paid_date              DATE,
    list_amount_bhd        NUMERIC(12, 2) NOT NULL CHECK (list_amount_bhd > 0),
    discount_pct           NUMERIC(5, 2) NOT NULL CHECK (discount_pct BETWEEN 0 AND 100),
    net_billed_bhd         NUMERIC(12, 2) NOT NULL CHECK (net_billed_bhd >= 0),
    recognized_revenue_bhd NUMERIC(12, 2) NOT NULL CHECK (recognized_revenue_bhd >= 0),
    cogs_bhd               NUMERIC(12, 2) NOT NULL CHECK (cogs_bhd >= 0),
    gross_margin_pct       NUMERIC(6, 2) NOT NULL,
    days_to_pay            INTEGER CHECK (days_to_pay IS NULL OR days_to_pay >= 0),
    days_overdue           INTEGER NOT NULL DEFAULT 0 CHECK (days_overdue >= 0),
    ar_status              TEXT NOT NULL CHECK (ar_status IN ('paid', 'current', 'overdue_30d', 'overdue_60d_plus')),
    PRIMARY KEY (scenario_id, invoice_id),
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, subscription_id) REFERENCES subscriptions (scenario_id, subscription_id) ON DELETE CASCADE,
    CHECK (due_date >= issued_date),
    CHECK (paid_date IS NULL OR paid_date >= issued_date)
);

CREATE TABLE IF NOT EXISTS service_deliveries (
    scenario_id      TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    delivery_id      TEXT NOT NULL,
    subscription_id  TEXT NOT NULL,
    account_id       TEXT NOT NULL,
    region           TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment          TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    delivery_type    TEXT NOT NULL CHECK (delivery_type IN ('hardware_kit', 'field_deployment', 'erp_integration', 'site_activation')),
    ordered_date     DATE NOT NULL,
    promised_date    DATE NOT NULL,
    delivered_date   DATE,
    fulfillment_days NUMERIC(8, 2) NOT NULL CHECK (fulfillment_days >= 0),
    sla_target_days  NUMERIC(8, 2) NOT NULL CHECK (sla_target_days > 0),
    on_time          BOOLEAN NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('delivered', 'delayed', 'backlog')),
    delay_reason     TEXT CHECK (delay_reason IS NULL OR delay_reason IN (
                         'hardware_stockout', 'dispatch_backlog', 'customs_clearance', 'site_readiness', 'carrier_delay'
                     )),
    PRIMARY KEY (scenario_id, delivery_id),
    FOREIGN KEY (scenario_id, subscription_id) REFERENCES subscriptions (scenario_id, subscription_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    CHECK (promised_date >= ordered_date),
    CHECK (delivered_date IS NULL OR delivered_date >= ordered_date)
);

-- Strictly aggregate team/desk-level capacity metrics (zero individual employee surveillance).
CREATE TABLE IF NOT EXISTS team_capacity_monthly (
    scenario_id                TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    capacity_id                TEXT NOT NULL,
    month_date                 DATE NOT NULL,
    department_id              TEXT NOT NULL CHECK (department_id IN ('sales', 'support', 'operations', 'marketing', 'finance')),
    team_name                  TEXT NOT NULL,
    region                     TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE', 'GCC')),
    planned_headcount          INTEGER NOT NULL CHECK (planned_headcount > 0),
    active_headcount           INTEGER NOT NULL CHECK (active_headcount >= 0),
    open_vacancies             INTEGER NOT NULL CHECK (open_vacancies >= 0),
    vacancy_rate               NUMERIC(6, 4) NOT NULL CHECK (vacancy_rate BETWEEN 0 AND 1),
    avg_ramp_months            NUMERIC(5, 2) NOT NULL CHECK (avg_ramp_months >= 0),
    monthly_workload_units     NUMERIC(12, 2) NOT NULL CHECK (monthly_workload_units >= 0),
    monthly_capacity_units     NUMERIC(12, 2) NOT NULL CHECK (monthly_capacity_units > 0),
    workload_to_capacity_ratio NUMERIC(6, 3) NOT NULL CHECK (workload_to_capacity_ratio >= 0),
    team_attrition_events      INTEGER NOT NULL DEFAULT 0 CHECK (team_attrition_events >= 0),
    PRIMARY KEY (scenario_id, capacity_id)
);

CREATE TABLE IF NOT EXISTS product_releases (
    scenario_id                 TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    release_id                  TEXT NOT NULL,
    release_date                DATE NOT NULL,
    module_name                 TEXT NOT NULL CHECK (module_name IN ('field_mobile', 'dispatch_core', 'billing_portal', 'analytics_hub')),
    region                      TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    defect_rate_pct             NUMERIC(6, 2) NOT NULL CHECK (defect_rate_pct BETWEEN 0 AND 100),
    active_seat_utilization_pct NUMERIC(6, 2) NOT NULL CHECK (active_seat_utilization_pct BETWEEN 0 AND 100),
    feature_adoption_pct        NUMERIC(6, 2) NOT NULL CHECK (feature_adoption_pct BETWEEN 0 AND 100),
    bug_mttr_hours              NUMERIC(8, 2) NOT NULL CHECK (bug_mttr_hours >= 0),
    release_severity            TEXT NOT NULL CHECK (release_severity IN ('routine', 'minor_regression', 'major_defect')),
    defect_cause                TEXT NOT NULL CHECK (defect_cause IN ('regression_bug', 'sync_timeout', 'schema_drift', 'ui_crash', 'third_party_sdk')),
    PRIMARY KEY (scenario_id, release_id)
);

CREATE TABLE IF NOT EXISTS it_incidents (
    scenario_id      TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    incident_id      TEXT NOT NULL,
    occurred_at      TIMESTAMPTZ NOT NULL,
    service_name     TEXT NOT NULL CHECK (service_name IN ('gcc_api_gateway', 'mobile_sync_edge', 'erp_webhook_bus', 'auth_sso_cluster')),
    region           TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    downtime_minutes NUMERIC(8, 2) NOT NULL CHECK (downtime_minutes >= 0),
    p95_latency_ms   NUMERIC(8, 2) NOT NULL CHECK (p95_latency_ms >= 0),
    sla_credit_bhd   NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (sla_credit_bhd >= 0),
    incident_type    TEXT NOT NULL CHECK (incident_type IN ('latency_spike', 'gateway_timeout', 'db_lock_contention', 'dns_routing', 'cert_expiry')),
    severity         TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    sla_breached     BOOLEAN NOT NULL,
    PRIMARY KEY (scenario_id, incident_id)
);

CREATE TABLE IF NOT EXISTS procurement_orders (
    scenario_id            TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    po_id                  TEXT NOT NULL,
    ordered_date           DATE NOT NULL,
    supplier_id            TEXT NOT NULL,
    supplier_name          TEXT NOT NULL,
    region                 TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    item_category          TEXT NOT NULL CHECK (item_category IN ('iot_sensors', 'field_tablets', 'rugged_printers', 'fleet_gateways')),
    promised_lead_days     NUMERIC(6, 2) NOT NULL CHECK (promised_lead_days > 0),
    actual_lead_days       NUMERIC(6, 2) NOT NULL CHECK (actual_lead_days >= 0),
    on_time                BOOLEAN NOT NULL,
    unit_cost_bhd          NUMERIC(12, 2) NOT NULL CHECK (unit_cost_bhd > 0),
    baseline_unit_cost_bhd NUMERIC(12, 2) NOT NULL CHECK (baseline_unit_cost_bhd > 0),
    order_qty              INTEGER NOT NULL CHECK (order_qty > 0),
    delay_cause            TEXT CHECK (delay_cause IS NULL OR delay_cause IN (
                               'supplier_capacity', 'port_customs', 'raw_material_shortage', 'freight_congestion', 'qa_rework'
                           )),
    PRIMARY KEY (scenario_id, po_id)
);

CREATE TABLE IF NOT EXISTS legal_contracts (
    scenario_id          TEXT NOT NULL REFERENCES scenarios (scenario_id) ON DELETE CASCADE,
    contract_id          TEXT NOT NULL,
    opportunity_id       TEXT NOT NULL,
    account_id           TEXT NOT NULL,
    region               TEXT NOT NULL CHECK (region IN ('BH', 'SA', 'AE')),
    segment              TEXT NOT NULL CHECK (segment IN ('SMB', 'Mid-Market', 'Enterprise')),
    submitted_date       DATE NOT NULL,
    approved_date        DATE,
    redline_cycle_days   NUMERIC(6, 2) NOT NULL CHECK (redline_cycle_days >= 0),
    sla_target_days      NUMERIC(6, 2) NOT NULL CHECK (sla_target_days > 0),
    sla_breached         BOOLEAN NOT NULL,
    compliance_exception BOOLEAN NOT NULL,
    blocker_type         TEXT CHECK (blocker_type IS NULL OR blocker_type IN (
                             'data_residency_clause', 'liability_cap', 'indemnity_scope', 'payment_terms', 'audit_rights'
                         )),
    contract_value_bhd   NUMERIC(12, 2) NOT NULL CHECK (contract_value_bhd > 0),
    PRIMARY KEY (scenario_id, contract_id),
    FOREIGN KEY (scenario_id, opportunity_id) REFERENCES opportunities (scenario_id, opportunity_id) ON DELETE CASCADE,
    FOREIGN KEY (scenario_id, account_id) REFERENCES accounts (scenario_id, account_id) ON DELETE CASCADE,
    CHECK (approved_date IS NULL OR approved_date >= submitted_date)
);

-- Persistent executive workflow & governance tables (not deleted by scenario CSV reloads).
CREATE TABLE IF NOT EXISTS action_items (
    action_id              TEXT PRIMARY KEY,
    scenario_id            TEXT NOT NULL,
    claim_id               TEXT,
    title                  TEXT NOT NULL,
    description            TEXT NOT NULL,
    owner_dept             TEXT NOT NULL,
    owner_role             TEXT NOT NULL,
    target_entity          TEXT NOT NULL,
    priority               TEXT NOT NULL CHECK (priority IN ('high', 'medium', 'low')),
    status                 TEXT NOT NULL CHECK (status IN ('open', 'in_progress', 'implemented', 'verified', 'closed')),
    due_date               DATE,
    target_metric_id       TEXT,
    baseline_metric_value  NUMERIC(14, 4),
    target_metric_value    NUMERIC(14, 4),
    estimated_impact_bhd   NUMERIC(14, 2),
    verified_metric_value  NUMERIC(14, 4),
    verified_delta         NUMERIC(14, 4),
    verification_status    TEXT NOT NULL DEFAULT 'pending' CHECK (verification_status IN ('pending', 'on_track', 'recovered', 'not_recovered')),
    verification_note      TEXT,
    verified_at            TIMESTAMPTZ,
    created_by_role        TEXT NOT NULL DEFAULT 'CEO',
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS alert_rules (
    rule_id          TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    department_id    TEXT NOT NULL,
    metric_id        TEXT NOT NULL,
    operator         TEXT NOT NULL CHECK (operator IN ('gt', 'lt')),
    threshold_value  NUMERIC(14, 4) NOT NULL,
    channel          TEXT NOT NULL CHECK (channel IN ('teams', 'slack', 'email')),
    recipient_role   TEXT NOT NULL,
    enabled          BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by_role  TEXT NOT NULL DEFAULT 'CEO',
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS alert_events (
    event_id         TEXT PRIMARY KEY,
    rule_id          TEXT NOT NULL REFERENCES alert_rules (rule_id) ON DELETE CASCADE,
    scenario_id      TEXT NOT NULL,
    department_id    TEXT NOT NULL,
    metric_id        TEXT NOT NULL,
    measured_value   NUMERIC(14, 4) NOT NULL,
    threshold_value  NUMERIC(14, 4) NOT NULL,
    severity         TEXT NOT NULL CHECK (severity IN ('critical', 'warning', 'info')),
    channel          TEXT NOT NULL CHECK (channel IN ('teams', 'slack', 'email')),
    summary          TEXT NOT NULL,
    payload_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    acknowledged     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id         BIGSERIAL PRIMARY KEY,
    actor_role       TEXT NOT NULL,
    action_type      TEXT NOT NULL,
    scenario_id      TEXT,
    resource_ref     TEXT,
    details_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % operations are forbidden', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_log_no_update_delete ON audit_log;
CREATE TRIGGER trg_audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();

DROP TRIGGER IF EXISTS trg_audit_log_no_truncate ON audit_log;
CREATE TRIGGER trg_audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_log_mutation();

CREATE TABLE IF NOT EXISTS operating_budgets (
    budget_month                 DATE PRIMARY KEY,
    target_new_business_mrr_bhd  NUMERIC(14, 2) NOT NULL CHECK (target_new_business_mrr_bhd >= 0),
    target_churn_mrr_bhd         NUMERIC(14, 2) NOT NULL CHECK (target_churn_mrr_bhd >= 0),
    target_ending_mrr_bhd        NUMERIC(14, 2) NOT NULL CHECK (target_ending_mrr_bhd >= 0),
    target_marketing_spend_bhd   NUMERIC(14, 2) NOT NULL CHECK (target_marketing_spend_bhd >= 0),
    target_gross_margin_pct      NUMERIC(6, 2) NOT NULL CHECK (target_gross_margin_pct BETWEEN 0 AND 100),
    target_dso_days              NUMERIC(6, 2) NOT NULL CHECK (target_dso_days >= 0),
    target_on_time_delivery_pct  NUMERIC(6, 2) NOT NULL CHECK (target_on_time_delivery_pct BETWEEN 0 AND 100),
    target_vacancy_rate_pct      NUMERIC(6, 2) NOT NULL CHECK (target_vacancy_rate_pct BETWEEN 0 AND 100),
    plan_origin                  TEXT NOT NULL DEFAULT 'synthetic_seeded_v3',
    updated_by_role              TEXT NOT NULL DEFAULT 'CFO',
    updated_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Analytical indexes for sub-50ms cohort, funnel, and attribution queries
CREATE INDEX IF NOT EXISTS idx_leads_scenario_created       ON leads (scenario_id, created_at);
CREATE INDEX IF NOT EXISTS idx_leads_scenario_campaign      ON leads (scenario_id, campaign_id);
CREATE INDEX IF NOT EXISTS idx_leads_scenario_rep           ON leads (scenario_id, assigned_rep_id);
CREATE INDEX IF NOT EXISTS idx_leads_scenario_reg_seg       ON leads (scenario_id, region, segment);
CREATE INDEX IF NOT EXISTS idx_lead_events_lead             ON lead_stage_events (scenario_id, lead_id, entered_at);

CREATE INDEX IF NOT EXISTS idx_opps_scenario_created        ON opportunities (scenario_id, created_at);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_closed         ON opportunities (scenario_id, closed_at);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_campaign       ON opportunities (scenario_id, campaign_id);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_rep            ON opportunities (scenario_id, owner_rep_id);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_reg_seg        ON opportunities (scenario_id, region, segment);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_competitor     ON opportunities (scenario_id, competitor_id);
CREATE INDEX IF NOT EXISTS idx_opp_events_opp               ON opportunity_stage_events (scenario_id, opportunity_id, entered_at);

CREATE INDEX IF NOT EXISTS idx_subs_scenario_started        ON subscriptions (scenario_id, started_at);
CREATE INDEX IF NOT EXISTS idx_subs_scenario_campaign       ON subscriptions (scenario_id, campaign_id);
CREATE INDEX IF NOT EXISTS idx_subs_scenario_churned        ON subscriptions (scenario_id, churned_at);

CREATE INDEX IF NOT EXISTS idx_tickets_scenario_created     ON support_tickets (scenario_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tickets_scenario_sub         ON support_tickets (scenario_id, subscription_id);
CREATE INDEX IF NOT EXISTS idx_tickets_scenario_cat         ON support_tickets (scenario_id, category);

CREATE INDEX IF NOT EXISTS idx_camp_daily_camp_date         ON campaign_daily_metrics (scenario_id, campaign_id, metric_date);
CREATE INDEX IF NOT EXISTS idx_market_daily_date            ON market_daily_metrics (scenario_id, metric_date);
CREATE INDEX IF NOT EXISTS idx_mrr_ledger_month             ON mrr_ledger (scenario_id, ledger_month);
CREATE INDEX IF NOT EXISTS idx_mrr_ledger_sub               ON mrr_ledger (scenario_id, subscription_id);
CREATE INDEX IF NOT EXISTS idx_ext_signals_date             ON external_signals (scenario_id, published_date);

CREATE INDEX IF NOT EXISTS idx_fin_inv_scenario_issued      ON finance_invoices (scenario_id, issued_date);
CREATE INDEX IF NOT EXISTS idx_fin_inv_scenario_reg_seg     ON finance_invoices (scenario_id, region, segment);
CREATE INDEX IF NOT EXISTS idx_fin_inv_scenario_ar          ON finance_invoices (scenario_id, ar_status);
CREATE INDEX IF NOT EXISTS idx_fin_inv_scenario_sub         ON finance_invoices (scenario_id, subscription_id);

CREATE INDEX IF NOT EXISTS idx_svc_del_scenario_ordered     ON service_deliveries (scenario_id, ordered_date);
CREATE INDEX IF NOT EXISTS idx_svc_del_scenario_reg_seg     ON service_deliveries (scenario_id, region, segment);
CREATE INDEX IF NOT EXISTS idx_svc_del_scenario_sub         ON service_deliveries (scenario_id, subscription_id);
CREATE INDEX IF NOT EXISTS idx_svc_del_scenario_status      ON service_deliveries (scenario_id, status);

CREATE INDEX IF NOT EXISTS idx_team_cap_scenario_month      ON team_capacity_monthly (scenario_id, month_date);
CREATE INDEX IF NOT EXISTS idx_team_cap_scenario_dept       ON team_capacity_monthly (scenario_id, department_id, team_name);

CREATE INDEX IF NOT EXISTS idx_action_items_scenario_status ON action_items (scenario_id, status);
CREATE INDEX IF NOT EXISTS idx_alert_events_scenario        ON alert_events (scenario_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_created            ON audit_log (created_at DESC);

-- Composite FK indexes for fast cascades and single-scenario deletes
CREATE INDEX IF NOT EXISTS idx_leads_scenario_account       ON leads (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_account        ON opportunities (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_opps_scenario_lead           ON opportunities (scenario_id, lead_id);
CREATE INDEX IF NOT EXISTS idx_subs_scenario_account        ON subscriptions (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_subs_scenario_opp            ON subscriptions (scenario_id, opportunity_id);
CREATE INDEX IF NOT EXISTS idx_tickets_scenario_account     ON support_tickets (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_mrr_ledger_account           ON mrr_ledger (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_fin_inv_scenario_account     ON finance_invoices (scenario_id, account_id);
CREATE INDEX IF NOT EXISTS idx_svc_del_scenario_account     ON service_deliveries (scenario_id, account_id);

CREATE INDEX IF NOT EXISTS idx_prod_rel_scenario_date       ON product_releases (scenario_id, release_date);
CREATE INDEX IF NOT EXISTS idx_prod_rel_scenario_mod        ON product_releases (scenario_id, module_name, region);
CREATE INDEX IF NOT EXISTS idx_it_inc_scenario_occ          ON it_incidents (scenario_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_it_inc_scenario_svc          ON it_incidents (scenario_id, service_name, region);
CREATE INDEX IF NOT EXISTS idx_proc_po_scenario_date        ON procurement_orders (scenario_id, ordered_date);
CREATE INDEX IF NOT EXISTS idx_proc_po_scenario_sup         ON procurement_orders (scenario_id, supplier_id, region);
CREATE INDEX IF NOT EXISTS idx_legal_con_scenario_sub       ON legal_contracts (scenario_id, submitted_date);
CREATE INDEX IF NOT EXISTS idx_legal_con_scenario_reg_seg   ON legal_contracts (scenario_id, region, segment);
CREATE INDEX IF NOT EXISTS idx_legal_con_scenario_opp       ON legal_contracts (scenario_id, opportunity_id);
CREATE INDEX IF NOT EXISTS idx_legal_con_scenario_acct      ON legal_contracts (scenario_id, account_id);
