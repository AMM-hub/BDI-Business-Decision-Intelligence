export interface ScenarioMeta {
  scenario_id: string
  name: string
  description: string
  industry_pack: string
  currency: string
  analysis_start: string
  analysis_end: string
  baseline_start: string
  baseline_end: string
  default_entry_mode: string
  trigger_question: string
}

export interface DepartmentMeta {
  department_id: string
  display_name: string
  description: string
  owner_role: string
  entry_mode: string
  entity_label: string
  primary_tables: string[]
  kpi_ids: string[]
}

export interface LagEdgeMeta {
  from_metric: string
  to_metric: string
  lag_min_days: number
  lag_max_days: number
  description: string
}

export interface ActiveCausalNode {
  metric_id: string
  label: string
  department_id: string
  status: 'anomalous' | 'impacted' | 'normal'
}

export interface ActiveCausalEdge {
  from: string
  to: string
  lag_label: string
  active: boolean
  description: string
}

export interface ActiveCausalPath {
  nodes: ActiveCausalNode[]
  edges: ActiveCausalEdge[]
}

export interface DataHealthResponse {
  scenario_id: string
  window: string
  timezone: string
  currency: string
  table_counts: Record<string, number>
  mrr_ledger_variance_bhd: number
  mrr_reconciled: boolean
  cohort_90d_maturity_cutoff: string
  stage_event_tables_active: boolean
}

export interface DrawerState {
  open: boolean
  title: string
  claim: any | null
}

export const useBdiApi = () => {
  const config = useRuntimeConfig()
  const apiBase = config.public.apiBase

  const selectedScenarioId = useState<string>('bdi-scenario', () => 'S1')
  const activeRole = useState<string>('bdi-role', () => 'CEO')
  const displayCurrency = useState<'BHD' | 'SAR' | 'AED' | 'KWD' | 'USD'>('bdi-currency', () => 'BHD')
  const briefLang = useState<'en' | 'ar'>('bdi-lang', () => 'en')
  const FX_RATES: Record<string, number> = {
    BHD: 1.0,
    SAR: 9.947,
    AED: 9.7414,
    KWD: 0.814,
    USD: 2.6525,
  }
  const scenarios = useState<ScenarioMeta[]>('bdi-scenarios', () => [])
  const departments = useState<DepartmentMeta[]>('bdi-departments', () => [])
  const lagEdges = useState<LagEdgeMeta[]>('bdi-lag-edges', () => [])
  const industryPacks = useState<any[]>('bdi-industry-packs', () => [])
  const activeIndustryPackId = useState<string>('bdi-industry-pack', () => 'b2b_saas')
  const activeIndustryPack = computed(() =>
    industryPacks.value.find(p => p.pack_id === activeIndustryPackId.value) || industryPacks.value[0] || null,
  )
  const industryModalOpen = useState<boolean>('bdi-industry-modal', () => false)
  const dataHealthModalOpen = useState<boolean>('bdi-data-health-modal', () => false)
  const askDrawerOpen = useState<boolean>('bdi-ask-drawer', () => false)
  const askContextDept = useState<string | null>('bdi-ask-dept', () => null)
  const askPendingPrompt = useState<string>('bdi-ask-pending-prompt', () => '')
  const drawerState = useState<DrawerState>('bdi-drawer', () => ({
    open: false,
    title: '',
    claim: null,
  }))

  const roleHeaders = () => ({ 'X-BDI-Role': activeRole.value || 'CEO' })

  const apiGet = async <T = any>(path: string): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`, { headers: roleHeaders() })
  }

  const apiPost = async <T = any>(path: string, body: Record<string, any> = {}): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`, { method: 'POST', body, headers: roleHeaders() })
  }

  const apiPatch = async <T = any>(path: string, body: Record<string, any> = {}): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`, { method: 'PATCH', body, headers: roleHeaders() })
  }

  const reloadScenarios = async () => {
    const scRes = await apiGet<{ scenarios: ScenarioMeta[] }>('/api/scenarios')
    scenarios.value = scRes.scenarios
  }

  const loadBootstrapMeta = async () => {
    const [scRes, deptRes, packRes] = await Promise.all([
      apiGet<{ scenarios: ScenarioMeta[] }>('/api/scenarios'),
      apiGet<{ departments: DepartmentMeta[]; lag_edges?: LagEdgeMeta[] }>('/api/departments'),
      apiGet<{ industry_packs: any[] }>('/api/industry-packs'),
    ])
    scenarios.value = scRes.scenarios
    departments.value = deptRes.departments
    lagEdges.value = deptRes.lag_edges || []
    industryPacks.value = packRes.industry_packs
  }

  const fetchHealth = () => apiGet('/api/health')
  const fetchOverview = (
    sid: string,
    windows?: { analysis_start?: string; analysis_end?: string; baseline_start?: string; baseline_end?: string },
  ) => {
    const qs = new URLSearchParams()
    if (windows?.analysis_start) qs.set('analysis_start', windows.analysis_start)
    if (windows?.analysis_end) qs.set('analysis_end', windows.analysis_end)
    if (windows?.baseline_start) qs.set('baseline_start', windows.baseline_start)
    if (windows?.baseline_end) qs.set('baseline_end', windows.baseline_end)
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiGet(`/api/scenarios/${sid}/overview${suffix}`)
  }
  const fetchInvestigation = (sid: string) => apiGet(`/api/scenarios/${sid}/investigation`)
  const fetchDataHealth = (sid: string) => apiGet<DataHealthResponse>(`/api/scenarios/${sid}/data-health`)
  const fetchBriefMarkdown = async (sid: string): Promise<string> => {
    return await $fetch<string>(`${apiBase}/api/scenarios/${sid}/brief.md`, {
      responseType: 'text',
    })
  }
  const runAudit = (sid: string, payload: Record<string, any> = { provider: 'offline_deterministic' }) =>
    apiPost(`/api/scenarios/${sid}/investigate`, payload)
  const fetchDepartmentExplorer = (sid: string, slug: string) =>
    apiGet(`/api/scenarios/${sid}/departments/${slug}`)
  const fetchCompetitors = (sid: string) => apiGet(`/api/scenarios/${sid}/competitors`)
  const toggleCompetitorWatch = (sid: string, competitorId: string, isWatched: boolean) =>
    apiPatch(`/api/scenarios/${sid}/competitors/${competitorId}`, { is_watched: isWatched })
  const syncLiveSignals = (sid: string, payload: { rss_urls?: string[]; max_items?: number } = { rss_urls: [], max_items: 10 }) =>
    apiPost(`/api/scenarios/${sid}/signals/sync-live`, payload)
  const fetchEvidence = (sid: string, table: string, ids: string[]) =>
    apiGet(`/api/scenarios/${sid}/evidence/${table}?ids=${encodeURIComponent(ids.join(','))}`)
  const fetchBenchmark = () => apiGet('/api/benchmark')
  const fetchFxRates = () => apiGet('/api/fx-rates')

  // V2 Manager Command Center APIs
  const fetchRoles = () => apiGet('/api/roles')
  const fetchActions = (sid?: string, status?: string) => {
    const qs = new URLSearchParams()
    if (sid) qs.set('scenario_id', sid)
    if (status) qs.set('status', status)
    return apiGet(`/api/actions${qs.toString() ? `?${qs.toString()}` : ''}`)
  }
  const createAction = (payload: Record<string, any>) => apiPost('/api/actions', payload)
  const updateAction = (actionId: string, payload: Record<string, any>) => apiPatch(`/api/actions/${actionId}`, payload)
  const verifyAction = (actionId: string) => apiPost(`/api/actions/${actionId}/verify`, {})
  const runSimulation = (sid: string, simType: string, params: Record<string, any>) =>
    apiPost(`/api/scenarios/${sid}/simulate`, { sim_type: simType, params })
  const fetchUploadTables = () => apiGet('/api/upload/tables')
  const fetchUploadTemplate = async (table: string): Promise<string> => {
    return await $fetch<string>(`${apiBase}/api/upload/template/${table}`, { responseType: 'text', headers: roleHeaders() })
  }
  const validateCsvUpload = (payload: { table: string; csv_text: string; workspace_id?: string }) =>
    apiPost('/api/upload/validate', payload)
  const ingestCsvUpload = (payload: {
    table: string
    csv_text: string
    workspace_id: string
    workspace_name: string
    analysis_start?: string
    analysis_end?: string
  }) => apiPost('/api/upload/ingest', payload)
  const fetchAlertRules = () => apiGet('/api/alerts/rules')
  const updateAlertRule = (ruleId: string, payload: Record<string, any>) => apiPatch(`/api/alerts/rules/${ruleId}`, payload)
  const scanAlerts = (scenarioId: string) => apiPost('/api/alerts/scan', { scenario_id: scenarioId })
  const fetchAlertEvents = (scenarioId?: string) =>
    apiGet(`/api/alerts/events${scenarioId ? `?scenario_id=${encodeURIComponent(scenarioId)}` : ''}`)
  const ackAlertEvent = (eventId: string) => apiPatch(`/api/alerts/events/${eventId}/ack`, {})
  const runAlertDigest = (payload: { scenario_ids?: string[]; dispatch_webhooks?: boolean } = {}) =>
    apiPost('/api/alerts/digest', payload)
  const dispatchAlertEvent = (eventId: string, webhookUrl?: string) =>
    apiPost(`/api/alerts/events/${eventId}/dispatch`, webhookUrl ? { webhook_url: webhookUrl } : {})
  const fetchAuditLog = (limit = 80) => apiGet(`/api/audit-log?limit=${limit}`)

  // V3 Executive Planning & Board Deck APIs
  const fetchScenarioPlanning = (
    sid: string,
    windows?: { analysis_start?: string; analysis_end?: string; baseline_start?: string; baseline_end?: string },
  ) => {
    const qs = new URLSearchParams()
    if (windows?.analysis_start) qs.set('analysis_start', windows.analysis_start)
    if (windows?.analysis_end) qs.set('analysis_end', windows.analysis_end)
    if (windows?.baseline_start) qs.set('baseline_start', windows.baseline_start)
    if (windows?.baseline_end) qs.set('baseline_end', windows.baseline_end)
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return apiGet(`/api/scenarios/${sid}/planning${suffix}`)
  }
  const fetchOperatingBudgets = () => apiGet('/api/planning/budgets')
  const updateOperatingBudget = (budgetMonth: string, payload: Record<string, any>) =>
    apiPatch(`/api/planning/budgets/${budgetMonth}`, payload)
  const downloadBoardDeckPptx = async (sid: string): Promise<void> => {
    const resp = await fetch(`${apiBase}/api/scenarios/${sid}/board-deck.pptx`, {
      headers: roleHeaders(),
    })
    if (!resp.ok) {
      throw new Error(`Board deck export failed (HTTP ${resp.status}).`)
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `BDI_Board_Deck_${sid}.pptx`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }
  const askCaseAi = (
    sid: string,
    payload: {
      question: string
      department_scope?: string | null
      history?: Array<{ role: 'user' | 'assistant'; content: string }>
      provider?: string
      model?: string
    },
  ) => apiPost(`/api/scenarios/${sid}/ask`, payload)

  const openCaseAi = (deptScope: string | null = null, initialPrompt = '') => {
    askContextDept.value = deptScope
    if (initialPrompt) {
      askPendingPrompt.value = initialPrompt
    }
    askDrawerOpen.value = true
  }

  const closeCaseAi = () => {
    askDrawerOpen.value = false
  }

  const getSuggestedPrompts = (sid: string, deptScope?: string | null): string[] => {
    if (deptScope === 'competitors') {
      return [
        'Which external signals are corroborated vs. rejected in this case?',
        'What counter-strategy should we execute against competitor moves?',
        'How did regional demand indices move across BH, SA, and AE?',
      ]
    }
    if (deptScope === 'marketing') {
      return sid === 'S2'
        ? [
            'Explain how CAM-02 spend stayed flat while ICP and MQL→SQL dropped',
            'Trace the lagged Nov 2025 cohort impact into Q1 MRR',
            'Why was the Bahrain feature-launch headline rejected?',
          ]
        : [
            'Are any campaigns showing media-vs-quality divergence?',
            'Summarize Booked New ARR / Spend and CAC payback assumptions',
            'Did marketing lead quality contribute to the active variance?',
          ]
    }
    if (deptScope === 'sales') {
      return [
        'Which regional team or rep is actually driving deal losses?',
        'Did lead ICP or external pricing pressure affect Team-KSA fairness?',
        'Draft an executive sales coaching and SLA recovery action plan',
      ]
    }
    if (deptScope === 'finance') {
      return [
        'Which region/segment drove invoice discount erosion and margin loss?',
        'Show DSO and 60+ day overdue AR exposure in BHD',
        'Did excessive discounting lower realized gross margin?',
      ]
    }
    if (deptScope === 'operations') {
      return [
        'Show regional fulfillment cycle times and on-time delivery SLAs',
        'How strongly did fulfillment delays drive 90-day early churn?',
        'Which delay reasons dominate the backlog?',
      ]
    }
    if (deptScope === 'hr_capacity') {
      return [
        'Which regional desks show vacancy and workload-to-capacity deficits?',
        'How did desk capacity affect uniform Team-KSA response times?',
        'Draft a backfill hiring and cross-desk load-balancing plan',
      ]
    }
    if (deptScope === 'product') {
      return [
        'Which product module and region drove release defects and MTTR spikes?',
        'How sharply did active seat utilization drop on affected releases?',
        'Draft a rollback and QA release-gating plan for Engineering',
      ]
    }
    if (deptScope === 'it_infra') {
      return [
        'Which GCC infrastructure service hit P95 latency and SLA breaches?',
        'Show direct contractual SLA credits exposure in BHD',
        'Draft an edge autoscaling and latency remediation plan',
      ]
    }
    if (deptScope === 'procurement') {
      return [
        'Which hardware supplier drove PO lead-time slippage and cost inflation?',
        'Show vendor on-time compliance and excess unit procurement spend',
        'Draft a dual-sourcing and price-lock vendor recovery plan',
      ]
    }
    if (deptScope === 'legal_compliance') {
      return [
        'Which region/segment hit legal redline cycle and SLA breaches?',
        'Which contract clauses block Enterprise approvals most often?',
        'Draft a clause-fallback playbook to accelerate redline turnaround',
      ]
    }
    if (deptScope === 'support') {
      return [
        'How strongly do onboarding SLA breaches link to 90-day early churn?',
        'Summarize support resolution, CSAT, and GRR retention trends',
        'Why was the GCC interest-rate headline rejected?',
      ]
    }
    const byScenario: Record<string, string[]> = {
      S1: [
        'Why are REP-03 and REP-04 losing proposals?',
        'Why was the UAE Enterprise competitor headline rejected?',
        'Draft a boardroom action plan with recoverable BHD impact',
      ],
      S2: [
        'Explain CAM-02 media stability vs. SQL conversion collapse',
        'Why wasn’t Sales blamed for the lagged pipeline drop?',
        'Draft a boardroom recovery summary for marketing leadership',
      ],
      S3: [
        'How do onboarding SLA breaches correlate with 90-day early churn?',
        'Why was the GCC interest-rate headline rejected?',
        'What actions halt early cohort churn and protect MRR?',
      ],
      S4: [
        'What counter-strategy should we execute against COMP-ALPHA?',
        'Why were Team-KSA reps cleared of execution failure?',
        'Why was SIG-2026-002 rejected while SIG-2026-001 was corroborated?',
      ],
      S5: [
        'Show regional demand & search drops across BH, SA, and AE',
        'Confirm whether Marketing, Sales, or Support failed internally',
        'How should leadership respond to a broad macro contraction?',
      ],
      S6: [
        'Why is Summer 2026 classified as normal seasonality?',
        'Why was the UAE Enterprise competitor headline rejected?',
        'Confirm Gross Revenue Retention (GRR) stability year-over-year',
      ],
      S7: [
        'Which region/segment caused discount erosion and AR stall?',
        'Show SA Enterprise DSO and 60+ day overdue balances',
        'Why was the Bahrain SMB promo signal rejected?',
      ],
      S8: [
        'Show Saudi fulfillment delays vs. on-time delivery rate',
        'Did fulfillment delays drive 90-day early churn?',
        'Why was the UAE ERP feature-launch signal rejected?',
      ],
      S9: [
        'Which desks show vacancy and utilization deficits?',
        'Why were Team-KSA reps shielded from individual blame?',
        'Why was the UAE interest-rate headline rejected?',
      ],
      S10: [
        'Show field_mobile defect rate, MTTR, and seat utilization drops',
        'Show gcc_api_gateway latency and contractual SLA credits',
        'Why was the Bahrain SMB promo signal rejected?',
      ],
      S11: [
        'Which supplier drove PO lead-time slippage and cost overrun?',
        'Show vendor on-time delivery and unit cost variance',
        'Why was the UAE SMB trial promo rejected?',
      ],
      S12: [
        'Show AE Enterprise legal redline cycle days and SLA breaches',
        'Which clauses dominate blocked Enterprise contracts?',
        'Why was the Saudi SMB scheduling launch rejected?',
      ],
    }
    return byScenario[sid] || byScenario.S1
  }

  const openEvidenceDrawer = (claim: any, title?: string) => {
    drawerState.value = {
      open: true,
      title: title || claim?.root_cause_code || 'Evidence Inspection',
      claim,
    }
  }

  const closeEvidenceDrawer = () => {
    drawerState.value = { open: false, title: '', claim: null }
  }

  const formatBhd = (val: number | null | undefined, digits = 0) => {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—'
    const ccy = displayCurrency.value || 'BHD'
    const rate = FX_RATES[ccy] ?? 1.0
    const converted = Number(val) * rate
    return `${ccy} ${converted.toLocaleString('en-US', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    })}`
  }

  const formatPct = (val: number | null | undefined, digits = 1) => {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—'
    return `${(Number(val) * 100).toFixed(digits)}%`
  }

  const formatNum = (val: number | null | undefined, digits = 2) => {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—'
    return Number(val).toLocaleString('en-US', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    })
  }

  const formatRootCauseLabel = (code: string) => {
    const map: Record<string, string> = {
      sales_execution_slow_followup: 'Sales Execution — Slow Follow-Up',
      marketing_lead_quality_drop: 'Marketing — Lead Quality Collapse',
      support_onboarding_sla_churn: 'Support — Onboarding SLA Breakdown',
      competitor_pricing_pressure: 'Competitor Pricing Pressure',
      external_market_demand_shock: 'External Market Demand Contraction',
      finance_discount_margin_erosion: 'Finance — Discount & Margin Erosion',
      finance_ar_collection_stall: 'Finance — AR Collection & DSO Stall',
      operations_fulfillment_backlog: 'Operations — Fulfillment Backlog Delay',
      hr_team_capacity_deficit: 'HR Capacity — Regional Desk Deficit',
      product_release_defect_spike: 'Product — Release Defect & Utilization Drop',
      it_infrastructure_latency_outage: 'IT Infra — Gateway Latency & SLA Credits',
      procurement_supplier_cost_slippage: 'Procurement — Supplier Slippage & Cost Inflation',
      legal_contract_redline_bottleneck: 'Legal — Contract Redline SLA Bottleneck',
      normal_seasonality: 'Normal GCC Seasonality',
      other_unclassified: 'Unclassified Shift',
    }
    return map[code] || code
  }

  return {
    apiBase,
    selectedScenarioId,
    activeRole,
    displayCurrency,
    FX_RATES,
    briefLang,
    scenarios,
    departments,
    lagEdges,
    industryPacks,
    activeIndustryPackId,
    activeIndustryPack,
    industryModalOpen,
    dataHealthModalOpen,
    askDrawerOpen,
    askContextDept,
    askPendingPrompt,
    drawerState,
    loadBootstrapMeta,
    reloadScenarios,
    fetchHealth,
    fetchOverview,
    fetchInvestigation,
    fetchDataHealth,
    fetchBriefMarkdown,
    runAudit,
    fetchDepartmentExplorer,
    fetchCompetitors,
    toggleCompetitorWatch,
    syncLiveSignals,
    fetchEvidence,
    fetchBenchmark,
    fetchFxRates,
    fetchRoles,
    fetchActions,
    createAction,
    updateAction,
    verifyAction,
    runSimulation,
    fetchUploadTables,
    fetchUploadTemplate,
    validateCsvUpload,
    ingestCsvUpload,
    fetchAlertRules,
    updateAlertRule,
    scanAlerts,
    fetchAlertEvents,
    ackAlertEvent,
    runAlertDigest,
    dispatchAlertEvent,
    fetchAuditLog,
    fetchScenarioPlanning,
    fetchOperatingBudgets,
    updateOperatingBudget,
    downloadBoardDeckPptx,
    askCaseAi,
    openCaseAi,
    closeCaseAi,
    getSuggestedPrompts,
    openEvidenceDrawer,
    closeEvidenceDrawer,
    formatBhd,
    formatPct,
    formatNum,
    formatRootCauseLabel,
  }
}
