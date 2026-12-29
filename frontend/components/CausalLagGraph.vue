<template>
  <section class="rounded-xl border border-slate-200 bg-white p-5">
    <div class="mb-3 flex flex-wrap items-start justify-between gap-3">
      <div>
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-semibold text-slate-900">Causal Metric-Tree &amp; Lag Propagation Graph</h2>
          <span
            class="rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
            :class="hasActiveChain
              ? 'border-rose-200 bg-rose-50 text-rose-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-800'"
          >
            {{ hasActiveChain ? `${activeEdgeCount} Active Lag Link${activeEdgeCount === 1 ? '' : 's'}` : 'All Causal Paths Normal' }}
          </span>
        </div>
        <p class="mt-0.5 text-xs text-slate-500">
          Deterministic cross-department dependency DAG from <code>metric_tree.yaml</code> with empirical lag propagation windows.
        </p>
      </div>

      <!-- Compact Visual Legend -->
      <div class="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
        <span class="inline-flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-sm bg-rose-600" />
          Root Anomaly
        </span>
        <span class="inline-flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-sm border border-amber-500 bg-amber-100" />
          Downstream Impacted
        </span>
        <span class="inline-flex items-center gap-1.5">
          <span
            class="h-2.5 w-2.5 rounded-sm border"
            :class="isCleanNormalGraph ? 'border-emerald-500 bg-emerald-50' : 'border-slate-300 bg-slate-100'"
          />
          {{ isCleanNormalGraph ? 'Normal Baseline' : 'Unaffected' }}
        </span>
      </div>
    </div>

    <!-- Active Chain Summary Strip -->
    <div
      v-if="activeEdges.length"
      class="mb-3 flex flex-wrap items-center gap-1.5 rounded-lg border border-rose-200/80 bg-rose-50/50 px-3.5 py-2 text-[11px]"
    >
      <span class="mr-1 font-semibold uppercase tracking-wide text-rose-800">Active Propagation:</span>
      <template v-for="(edge, idx) in activeEdges" :key="`${edge.from}-${edge.to}`">
        <span class="rounded border border-rose-200 bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-rose-900">
          {{ edge.from }}
        </span>
        <span class="font-mono text-[10px] font-semibold text-rose-700">
          —[{{ edge.lag_label }}]→
        </span>
        <span class="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-900">
          {{ edge.to }}
        </span>
        <span v-if="idx < activeEdges.length - 1" class="mx-1 text-slate-300">|</span>
      </template>
    </div>
    <div
      v-else
      class="mb-3 flex items-center gap-2 rounded-lg border border-emerald-200/80 bg-emerald-50/50 px-3.5 py-2 text-xs text-emerald-900"
    >
      <span class="h-2 w-2 rounded-full bg-emerald-600" />
      <span>
        All {{ normalizedEdges.length }} cross-department lag paths remain within normal GCC seasonal baseline thresholds — zero fault propagation detected.
      </span>
    </div>

    <EChartBox :option="graphOption" :height="680" />
  </section>
</template>

<script setup lang="ts">
import type { ActiveCausalEdge, ActiveCausalNode, ActiveCausalPath, LagEdgeMeta } from '~/composables/useBdiApi'

const props = defineProps<{
  activeCausalPath?: ActiveCausalPath | null
  lagEdges?: LagEdgeMeta[]
  anomalyConfirmed?: boolean
}>()

const METRIC_LABELS: Record<string, { label: string; dept: string; x: number; y: number }> = {
  market_demand_index: { label: 'Market Demand\nIndex', dept: 'external_market', x: 95, y: 34 },
  leads_generated: { label: 'Leads\nGenerated', dept: 'marketing', x: 375, y: 34 },
  avg_icp_score: { label: 'Avg ICP Fit\nScore', dept: 'marketing', x: 95, y: 102 },
  mql_to_sql_rate: { label: 'MQL → SQL\nRate', dept: 'marketing', x: 375, y: 102 },
  attributed_pipeline_bhd: { label: 'Attributed\nPipeline (BHD)', dept: 'marketing', x: 660, y: 102 },
  mrr_new_business: { label: 'New Business\nMRR (BHD)', dept: 'finance_outcomes', x: 945, y: 102 },
  vacancy_rate: { label: 'Desk Vacancy\nRate', dept: 'hr_capacity', x: 95, y: 176 },
  workload_to_capacity_ratio: { label: 'Workload /\nCapacity', dept: 'hr_capacity', x: 375, y: 176 },
  median_first_response_hours: { label: 'Median First\nResponse (hrs)', dept: 'sales', x: 660, y: 176 },
  proposal_to_win_rate: { label: 'Proposal → Win\nRate', dept: 'sales', x: 945, y: 176 },
  booked_new_arr: { label: 'Booked New\nARR (BHD)', dept: 'finance_outcomes', x: 1180, y: 176 },
  competitor_mention_loss_share: { label: 'Competitor\nLoss Share', dept: 'sales', x: 95, y: 248 },
  overall_win_rate: { label: 'Overall\nWin Rate', dept: 'sales', x: 375, y: 248 },
  avg_discount_pct: { label: 'Avg Invoice\nDiscount %', dept: 'finance', x: 660, y: 248 },
  gross_margin_pct: { label: 'Gross Margin\n%', dept: 'finance', x: 945, y: 248 },
  dso_days: { label: 'DSO\n(Days)', dept: 'finance', x: 660, y: 318 },
  ar_overdue_60d_pct: { label: 'AR Overdue\n60+ Days %', dept: 'finance', x: 945, y: 318 },
  onboarding_sla_breach_rate: { label: 'Onboarding SLA\nBreach Rate', dept: 'support', x: 95, y: 388 },
  onboarding_csat: { label: 'Onboarding\nCSAT', dept: 'support', x: 375, y: 344 },
  early_90d_churn_rate: { label: 'Early 90-Day\nChurn Rate', dept: 'support', x: 375, y: 416 },
  stockout_or_delay_rate: { label: 'Stockout /\nDelay Rate', dept: 'operations', x: 95, y: 486 },
  median_fulfillment_days: { label: 'Median\nFulfillment (d)', dept: 'operations', x: 375, y: 486 },
  delayed_delivery_early_churn_rate: { label: 'Delayed-Deliv\n90d Churn', dept: 'operations', x: 660, y: 486 },
  mrr_churn: { label: 'Churned MRR\n(BHD)', dept: 'finance_outcomes', x: 945, y: 452 },
  release_defect_rate_pct: { label: 'Release Defect\nRate %', dept: 'product', x: 95, y: 556 },
  active_seat_utilization_pct: { label: 'Active Seat\nUtilization %', dept: 'product', x: 375, y: 556 },
  api_p95_latency_ms: { label: 'API P95\nLatency (ms)', dept: 'it_infra', x: 660, y: 556 },
  it_sla_breach_rate: { label: 'IT SLA\nBreach Rate', dept: 'it_infra', x: 945, y: 556 },
  it_sla_credit_bhd: { label: 'IT SLA\nCredits (BHD)', dept: 'it_infra', x: 1180, y: 556 },
  vendor_lead_time_days: { label: 'Vendor Lead\nTime (Days)', dept: 'procurement', x: 95, y: 626 },
  unit_cost_variance_pct: { label: 'Unit Cost\nVariance %', dept: 'procurement', x: 375, y: 626 },
  legal_redline_cycle_days: { label: 'Legal Redline\nCycle (Days)', dept: 'legal_compliance', x: 660, y: 626 },
  legal_sla_breach_rate: { label: 'Legal SLA\nBreach Rate', dept: 'legal_compliance', x: 945, y: 626 },
}

const DEPT_DISPLAY: Record<string, string> = {
  external_market: 'External Market',
  marketing: 'Marketing',
  sales: 'Sales',
  support: 'Support & Onboarding',
  finance: 'Finance, Margin & AR',
  operations: 'Operations & Fulfillment',
  hr_capacity: 'HR & Workforce Capacity',
  product: 'Product & Engineering',
  it_infra: 'IT & Infrastructure',
  procurement: 'Procurement & Vendor Mgmt',
  legal_compliance: 'Legal, Risk & Compliance',
  finance_outcomes: 'Finance / MRR',
}

const formatLabel = (metricId: string, provided?: string) => {
  if (METRIC_LABELS[metricId]) return METRIC_LABELS[metricId].label
  const raw = provided || metricId.replace(/_/g, ' ')
  if (raw.length <= 16) return raw
  const words = raw.split(' ')
  const mid = Math.ceil(words.length / 2)
  return `${words.slice(0, mid).join(' ')}\n${words.slice(mid).join(' ')}`
}

const normalizedNodes = computed<ActiveCausalNode[]>(() => {
  if (props.activeCausalPath?.nodes?.length) {
    return props.activeCausalPath.nodes
  }
  const seen = new Map<string, ActiveCausalNode>()
  for (const e of props.lagEdges || []) {
    for (const mid of [e.from_metric, e.to_metric]) {
      if (!seen.has(mid)) {
        const preset = METRIC_LABELS[mid]
        seen.set(mid, {
          metric_id: mid,
          label: preset ? preset.label.replace('\n', ' ') : mid.replace(/_/g, ' '),
          department_id: preset?.dept || 'finance_outcomes',
          status: 'normal',
        })
      }
    }
  }
  return Array.from(seen.values())
})

const normalizedEdges = computed<ActiveCausalEdge[]>(() => {
  if (props.activeCausalPath?.edges?.length) {
    return props.activeCausalPath.edges
  }
  return (props.lagEdges || []).map(e => ({
    from: e.from_metric,
    to: e.to_metric,
    lag_label: `${e.lag_min_days}-${e.lag_max_days}d`,
    active: false,
    description: e.description,
  }))
})

const activeEdges = computed(() => normalizedEdges.value.filter(e => e.active))
const activeEdgeCount = computed(() => activeEdges.value.length)
const hasActiveChain = computed(
  () => activeEdgeCount.value > 0 || normalizedNodes.value.some(n => n.status !== 'normal'),
)
const isCleanNormalGraph = computed(() => !hasActiveChain.value && props.anomalyConfirmed === false)

const graphOption = computed(() => {
  const nodes = normalizedNodes.value
  const edges = normalizedEdges.value
  let fallbackIdx = 0

  const graphNodes = nodes.map((n) => {
    const preset = METRIC_LABELS[n.metric_id]
    const x = preset ? preset.x : 90 + (fallbackIdx % 4) * 285
    const y = preset ? preset.y : 520 + Math.floor(fallbackIdx / 4) * 80
    if (!preset) fallbackIdx += 1

    let bg = '#f8fafc'
    let border = '#cbd5e1'
    let textColor = '#334155'
    let borderWidth = 1.5
    let shadowBlur = 0
    let shadowColor = 'transparent'

    if (n.status === 'anomalous') {
      bg = '#e11d48'
      border = '#9f1239'
      textColor = '#ffffff'
      borderWidth = 2
      shadowBlur = 12
      shadowColor = 'rgba(225, 29, 72, 0.28)'
    } else if (n.status === 'impacted') {
      bg = '#fef3c7'
      border = '#d97706'
      textColor = '#92400e'
      borderWidth = 2
      shadowBlur = 8
      shadowColor = 'rgba(217, 119, 6, 0.22)'
    } else if (isCleanNormalGraph.value) {
      bg = '#ecfdf5'
      border = '#10b981'
      textColor = '#065f46'
      borderWidth = 1.5
    }

    return {
      id: n.metric_id,
      name: n.metric_id,
      x,
      y,
      symbol: 'roundRect',
      symbolSize: [148, 40],
      value: n.status,
      meta: n,
      itemStyle: {
        color: bg,
        borderColor: border,
        borderWidth,
        borderRadius: 8,
        shadowBlur,
        shadowColor,
      },
      label: {
        show: true,
        formatter: formatLabel(n.metric_id, n.label),
        color: textColor,
        fontSize: 10.5,
        fontWeight: n.status === 'normal' ? 500 : 700,
        fontFamily: 'Inter, system-ui, sans-serif',
        lineHeight: 14,
      },
    }
  })

  const graphLinks = edges.map((e) => {
    const isActive = Boolean(e.active)
    const inactiveStroke = isCleanNormalGraph.value ? '#6ee7b7' : '#cbd5e1'
    return {
      source: e.from,
      target: e.to,
      value: e.lag_label,
      meta: e,
      symbol: ['none', 'arrow'],
      symbolSize: isActive ? [0, 10] : [0, 7],
      lineStyle: {
        color: isActive ? '#e11d48' : inactiveStroke,
        width: isActive ? 2.8 : 1.3,
        type: isActive ? 'solid' : 'dashed',
        curveness: e.from === 'onboarding_sla_breach_rate' && e.to === 'onboarding_csat'
          ? 0.16
          : e.from === 'onboarding_sla_breach_rate' && e.to === 'early_90d_churn_rate'
            ? -0.16
            : 0,
        opacity: isActive ? 1 : 0.85,
      },
      label: {
        show: true,
        formatter: e.lag_label,
        fontSize: 9.5,
        fontFamily: 'JetBrains Mono, monospace',
        fontWeight: isActive ? 700 : 500,
        color: isActive ? '#be123c' : (isCleanNormalGraph.value ? '#047857' : '#64748b'),
        backgroundColor: '#ffffff',
        borderColor: isActive ? '#fecdd3' : (isCleanNormalGraph.value ? '#a7f3d0' : '#e2e8f0'),
        borderWidth: 1,
        borderRadius: 4,
        padding: [2, 5],
      },
    }
  })

  return {
    tooltip: {
      trigger: 'item',
      confine: true,
      backgroundColor: '#0f172a',
      borderColor: '#1e293b',
      textStyle: { color: '#f8fafc', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' },
      formatter: (params: any) => {
        if (params.dataType === 'node') {
          const meta: ActiveCausalNode = params.data.meta
          const deptLabel = DEPT_DISPLAY[meta.department_id] || meta.department_id
          const statusLabel = meta.status === 'anomalous'
            ? 'Root Anomaly'
            : meta.status === 'impacted'
              ? 'Downstream Impacted'
              : 'Normal Baseline'
          return [
            `<div style="font-weight:700;margin-bottom:3px">${meta.label}</div>`,
            `<div style="font-family:JetBrains Mono,monospace;font-size:10px;color:#94a3b8">${meta.metric_id}</div>`,
            `<div style="margin-top:4px">Department: <strong>${deptLabel}</strong></div>`,
            `<div>Status: <strong>${statusLabel}</strong></div>`,
          ].join('')
        }
        if (params.dataType === 'edge') {
          const meta: ActiveCausalEdge = params.data.meta
          return [
            `<div style="font-weight:700;margin-bottom:3px">${meta.from} → ${meta.to}</div>`,
            `<div>Propagation Lag: <strong>${meta.lag_label}</strong> · <strong>${meta.active ? 'ACTIVE CHAIN' : 'Baseline Link'}</strong></div>`,
            `<div style="margin-top:4px;max-width:280px;white-space:normal;color:#cbd5e1">${meta.description || ''}</div>`,
          ].join('')
        }
        return ''
      },
    },
    series: [
      {
        type: 'graph',
        layout: 'none',
        roam: false,
        left: 96,
        right: 96,
        top: 30,
        bottom: 30,
        edgeSymbol: ['none', 'arrow'],
        edgeSymbolSize: [0, 8],
        data: graphNodes,
        links: graphLinks,
        emphasis: {
          focus: 'adjacency',
          lineStyle: { width: 3.2 },
        },
      },
    ],
  }
})
</script>
