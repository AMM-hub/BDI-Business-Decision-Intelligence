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
    default_entry_mode   TEXT NOT NULL CHECK (default_entry_mode IN ('outcome_first', 'marketing', 'sales', 'support')),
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
