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
  const scenarios = useState<ScenarioMeta[]>('bdi-scenarios', () => [])
  const departments = useState<DepartmentMeta[]>('bdi-departments', () => [])
  const lagEdges = useState<LagEdgeMeta[]>('bdi-lag-edges', () => [])
  const industryPacks = useState<any[]>('bdi-industry-packs', () => [])
  const industryModalOpen = useState<boolean>('bdi-industry-modal', () => false)
  const dataHealthModalOpen = useState<boolean>('bdi-data-health-modal', () => false)
  const drawerState = useState<DrawerState>('bdi-drawer', () => ({
    open: false,
    title: '',
    claim: null,
  }))

  const apiGet = async <T = any>(path: string): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`)
  }

  const apiPost = async <T = any>(path: string, body: Record<string, any> = {}): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`, { method: 'POST', body })
  }

  const apiPatch = async <T = any>(path: string, body: Record<string, any> = {}): Promise<T> => {
    return await $fetch<T>(`${apiBase}${path}`, { method: 'PATCH', body })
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
  const fetchOverview = (sid: string) => apiGet(`/api/scenarios/${sid}/overview`)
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
    return `BHD ${Number(val).toLocaleString('en-US', {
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
      normal_seasonality: 'Normal GCC Seasonality',
      other_unclassified: 'Unclassified Shift',
    }
    return map[code] || code
  }

  return {
    apiBase,
    selectedScenarioId,
    scenarios,
    departments,
    lagEdges,
    industryPacks,
    industryModalOpen,
    dataHealthModalOpen,
    drawerState,
    loadBootstrapMeta,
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
    openEvidenceDrawer,
    closeEvidenceDrawer,
    formatBhd,
    formatPct,
    formatNum,
    formatRootCauseLabel,
  }
}
