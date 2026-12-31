<template>
  <Transition name="drawer">
    <div
      v-if="drawerState.open"
      class="no-print fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
      @click.self="closeEvidenceDrawer"
    >
      <div class="drawer-panel relative flex h-full w-full max-w-4xl flex-col border-l border-slate-200 bg-white shadow-2xl">
        <!-- Header -->
        <div class="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide"
                :class="tierClass(drawerState.claim?.evidence_tier)"
              >
                {{ formatTier(drawerState.claim?.evidence_tier) }}
              </span>
              <span class="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                <svg class="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7" />
                </svg>
                Verified Against PostgreSQL
              </span>
            </div>
            <h2 class="mt-2 text-base font-semibold text-slate-900">
              {{ drawerState.title }}
            </h2>
            <p class="mt-1 text-xs leading-relaxed text-slate-600">
              {{ drawerState.claim?.statement }}
            </p>
          </div>
          <button
            type="button"
            class="shrink-0 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
            @click="closeEvidenceDrawer"
          >
            Close
          </button>
        </div>

        <!-- Body -->
        <div class="flex-1 space-y-6 overflow-y-auto px-6 py-5">
          <!-- SQL Metric Deltas -->
          <section v-if="drawerState.claim?.metric_citations?.length">
            <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Deterministic Metric Evidence
            </h3>
            <div class="overflow-x-auto rounded-lg border border-slate-200">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50 text-left text-[11px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th class="px-3 py-2">Metric</th>
                    <th class="px-3 py-2">Scope</th>
                    <th class="px-3 py-2 text-right">Current</th>
                    <th class="px-3 py-2 text-right">Baseline</th>
                    <th class="px-3 py-2 text-right">Delta</th>
                    <th class="px-3 py-2 text-right">Z-Score</th>
                    <th class="px-3 py-2 text-right">p-value</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 bg-white tabular-nums">
                  <tr v-for="m in drawerState.claim.metric_citations" :key="m.metric_key">
                    <td class="px-3 py-2 font-mono text-[11px] text-slate-900">{{ m.metric_id }}</td>
                    <td class="px-3 py-2 text-slate-600">{{ m.scope_label }}</td>
                    <td class="px-3 py-2 text-right font-medium text-slate-900">{{ formatNum(m.current_value, 4) }}</td>
                    <td class="px-3 py-2 text-right text-slate-600">{{ formatNum(m.baseline_value, 4) }}</td>
                    <td class="px-3 py-2 text-right font-medium text-slate-900">
                      {{ m.delta >= 0 ? '+' : '' }}{{ formatNum(m.delta, 4) }}
                    </td>
                    <td class="px-3 py-2 text-right text-slate-700">
                      {{ m.stat_test_value !== null && m.stat_test_value !== undefined ? formatNum(m.stat_test_value, 2) : '—' }}
                    </td>
                    <td class="px-3 py-2 text-right text-slate-600">
                      {{ m.p_value !== null && m.p_value !== undefined ? formatNum(m.p_value, 5) : '—' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <!-- Live PostgreSQL Records -->
          <section v-if="citations.length" class="space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Live PostgreSQL Record Rows ({{ selectedScenarioId }})
              </h3>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="cit in citations"
                  :key="cit.table"
                  type="button"
                  class="rounded border px-2.5 py-1 text-[11px] font-medium transition"
                  :class="activeTable === cit.table
                    ? 'border-slate-900 bg-slate-900 text-white'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'"
                  @click="selectCitation(cit)"
                >
                  {{ cit.table }} ({{ cit.ids.length }})
                </button>
              </div>
            </div>

            <!-- Row Lookup Query Preview -->
            <div
              v-if="activeTable"
              class="space-y-1.5 rounded-lg border border-slate-200 bg-slate-900 px-3.5 py-2.5 text-[11px] text-slate-100"
            >
              <div class="flex flex-wrap items-center gap-2">
                <span class="rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide text-emerald-300">
                  Row Lookup Query (Cited IDs)
                </span>
                <code class="break-all font-mono text-[10.5px] text-slate-200">
                  {{ sqlProvenanceQuery }}
                </code>
              </div>
              <p class="text-[10px] text-slate-400">
                Note: This query fetches cited rows for inspection only — KPI aggregations and statistical tests are computed separately in the Python/SQL analytics engine.
              </p>
            </div>

            <!-- Filter & Copy CSV Toolbar -->
            <div v-if="!loading && !errorMsg && rows.length" class="flex flex-wrap items-center justify-between gap-2">
              <div class="relative flex-1 min-w-[220px]">
                <input
                  v-model="searchQuery"
                  type="text"
                  placeholder="Filter returned PostgreSQL rows (ID, rep, region, status, loss reason…)"
                  class="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-3 pr-16 text-xs text-slate-800 placeholder-slate-400 focus:border-slate-400 focus:outline-none"
                >
                <button
                  v-if="searchQuery"
                  type="button"
                  class="absolute right-2 top-1/2 -translate-y-1/2 rounded px-1.5 py-0.5 text-[10px] font-semibold text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                  @click="searchQuery = ''"
                >
                  Clear
                </button>
              </div>

              <div class="flex items-center gap-2">
                <span class="text-[11px] text-slate-500 tabular-nums">
                  Showing <strong class="text-slate-800">{{ filteredRows.length }}</strong> of {{ rows.length }} rows
                </span>
                <button
                  type="button"
                  :disabled="!filteredRows.length"
                  class="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-800 transition hover:bg-slate-900 hover:text-white disabled:opacity-50"
                  @click="copyCsv"
                >
                  <span>{{ csvCopied ? 'Copied CSV ✓' : 'Copy CSV' }}</span>
                </button>
              </div>
            </div>

            <!-- Loading Shimmer -->
            <div v-if="loading" class="space-y-2 rounded-lg border border-slate-200 bg-white p-4">
              <div class="h-6 w-full rounded skeleton-shimmer" />
              <div v-for="n in 4" :key="n" class="h-8 w-full rounded skeleton-shimmer" />
            </div>

            <div v-else-if="errorMsg" class="rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700">
              {{ errorMsg }}
            </div>

            <div v-else-if="filteredRows.length" class="overflow-x-auto rounded-lg border border-slate-200">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th v-for="col in columns" :key="col" class="whitespace-nowrap px-3 py-2">
                      {{ col }}
                    </th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 bg-white tabular-nums">
                  <tr v-for="(row, idx) in filteredRows" :key="idx" class="hover:bg-slate-50">
                    <td
                      v-for="col in columns"
                      :key="col"
                      class="max-w-[260px] truncate whitespace-nowrap px-3 py-2 text-[11px] text-slate-800"
                      :title="formatCell(row[col])"
                    >
                      {{ formatCell(row[col]) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-else-if="rows.length && !filteredRows.length" class="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
              No PostgreSQL rows match filter "<strong>{{ searchQuery }}</strong>".
            </div>

            <div v-else class="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
              No matching records returned.
            </div>
          </section>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
const { drawerState, closeEvidenceDrawer, selectedScenarioId, fetchEvidence, formatNum } = useBdiApi()

const activeTable = ref('')
const activeIds = ref<string[]>([])
const rows = ref<Record<string, any>[]>([])
const loading = ref(false)
const errorMsg = ref('')
const searchQuery = ref('')
const csvCopied = ref(false)

const TABLE_PK_MAP: Record<string, string> = {
  scenarios: 'scenario_id',
  competitors: 'competitor_id',
  accounts: 'account_id',
  campaigns: 'campaign_id',
  leads: 'lead_id',
  lead_stage_events: 'event_id',
  opportunities: 'opportunity_id',
  opportunity_stage_events: 'event_id',
  subscriptions: 'subscription_id',
  support_tickets: 'ticket_id',
  external_signals: 'signal_id',
  mrr_ledger: 'ledger_id',
  finance_invoices: 'invoice_id',
  service_deliveries: 'delivery_id',
  team_capacity_monthly: 'capacity_id',
  product_releases: 'release_id',
  it_incidents: 'incident_id',
  procurement_orders: 'po_id',
  legal_contracts: 'contract_id',
  action_items: 'action_id',
}

const citations = computed<Array<{ table: string; ids: string[] }>>(() => {
  return drawerState.value.claim?.record_citations || []
})

const columns = computed<string[]>(() => {
  if (!rows.value.length) return []
  return Object.keys(rows.value[0]).filter(k => k !== 'scenario_id')
})

const filteredRows = computed(() => {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return rows.value
  return rows.value.filter(row =>
    columns.value.some(col => String(row[col] ?? '').toLowerCase().includes(q)),
  )
})

const sqlProvenanceQuery = computed(() => {
  if (!activeTable.value) return ''
  const pkCol = TABLE_PK_MAP[activeTable.value] || 'id'
  const idCount = activeIds.value.length
  const samplePreview = activeIds.value.slice(0, 3).map(id => `'${id}'`).join(', ')
  const suffix = idCount > 3 ? `, … /* ${idCount} cited IDs */` : ''
  return `SELECT * FROM ${activeTable.value} WHERE scenario_id = '${selectedScenarioId.value}' AND ${pkCol} IN (${samplePreview}${suffix}) LIMIT 100;`
})

const selectCitation = async (cit: { table: string; ids: string[] }) => {
  activeTable.value = cit.table
  activeIds.value = cit.ids || []
  searchQuery.value = ''
  csvCopied.value = false
  loading.value = true
  errorMsg.value = ''
  rows.value = []
  try {
    const res = await fetchEvidence(selectedScenarioId.value, cit.table, cit.ids)
    rows.value = res.rows || []
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Failed to fetch evidence records from PostgreSQL.'
  } finally {
    loading.value = false
  }
}

const escapeCsv = (val: any) => {
  const str = val === null || val === undefined ? '' : String(val)
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

const copyCsv = async () => {
  if (!filteredRows.value.length || !columns.value.length) return
  const header = columns.value.map(escapeCsv).join(',')
  const body = filteredRows.value
    .map(row => columns.value.map(col => escapeCsv(row[col])).join(','))
    .join('\n')
  const csv = `${header}\n${body}`
  try {
    await navigator.clipboard.writeText(csv)
    csvCopied.value = true
    setTimeout(() => {
      csvCopied.value = false
    }, 2400)
  } catch {
    // Fallback textarea copy if clipboard API is unavailable
    const ta = document.createElement('textarea')
    ta.value = csv
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    csvCopied.value = true
    setTimeout(() => {
      csvCopied.value = false
    }, 2400)
  }
}

const onKeyDown = (e: KeyboardEvent) => {
  if (e.key === 'Escape' && drawerState.value.open) {
    closeEvidenceDrawer()
  }
}

onMounted(() => window.addEventListener('keydown', onKeyDown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeyDown))

watch(
  () => [drawerState.value.open, drawerState.value.claim, selectedScenarioId.value],
  () => {
    if (drawerState.value.open && citations.value.length) {
      selectCitation(citations.value[0])
    } else if (!drawerState.value.open) {
      rows.value = []
      errorMsg.value = ''
      searchQuery.value = ''
    }
  },
)

const formatTier = (tier?: string) => {
  const m: Record<string, string> = {
    confirmed_cause: 'Confirmed Cause',
    contributing_factor: 'Contributing Factor',
    hypothesis: 'Hypothesis',
    unknown: 'Unknown',
  }
  return tier ? (m[tier] || tier) : 'Evidence'
}

const tierClass = (tier?: string) => {
  if (tier === 'confirmed_cause') return 'border-rose-200 bg-rose-50 text-rose-800'
  if (tier === 'contributing_factor') return 'border-amber-200 bg-amber-50 text-amber-800'
  if (tier === 'hypothesis') return 'border-sky-200 bg-sky-50 text-sky-800'
  return 'border-slate-200 bg-slate-100 text-slate-700'
}

const formatCell = (val: any) => {
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'boolean') return val ? 'true' : 'false'
  return String(val)
}
</script>
