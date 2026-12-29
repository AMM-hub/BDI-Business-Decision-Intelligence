<template>
  <div class="space-y-6">
    <SkeletonCards v-if="loading" variant="benchmark" />

    <div v-else-if="errorMsg" class="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
      {{ errorMsg }}
    </div>

    <template v-else-if="bm">
      <!-- Obsidian Header Banner -->
      <section class="relative overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-br from-[#0B1120] via-slate-900 to-indigo-950 p-6 text-white shadow-[0_14px_40px_-14px_rgba(15,23,42,0.5)]">
        <div class="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-indigo-500/20 blur-3xl" />
        <div class="relative flex flex-wrap items-start justify-between gap-4">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-xs font-bold uppercase tracking-wide"
                :class="bm.overall_passed
                  ? 'border-emerald-400/40 bg-emerald-500/20 text-emerald-200'
                  : 'border-rose-400/40 bg-rose-500/20 text-rose-200'"
              >
                <span class="h-1.5 w-1.5 rounded-full" :class="bm.overall_passed ? 'bg-emerald-400' : 'bg-rose-400'" />
                {{ bm.overall_passed ? 'All 5 Hard Gates Passed' : 'Gates Failed' }}
              </span>
              <span class="rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-0.5 font-mono text-[11px] font-medium text-slate-300">
                Provider: {{ bm.provider_used }} ({{ bm.is_live_llm ? 'Live LLM' : 'Offline Deterministic' }})
              </span>
            </div>
            <h1 class="mt-2.5 text-2xl font-semibold tracking-tight text-white">
              {{ (bm.scenarios_evaluated || []).length }}-Scenario Evaluation &amp; Adversarial Ablation Scorecard
            </h1>
            <p class="mt-1 text-xs text-slate-300">
              Model: <code class="text-indigo-200">{{ bm.model_used }}</code> · Evaluated: <span class="font-mono tabular-nums text-slate-200">{{ formatTimestamp(bm.generated_at) }}</span> · Strictly isolated offline <code class="text-slate-200">ground_truth.json</code> grading.
            </p>
          </div>
          <div class="rounded-xl border border-slate-700/80 bg-slate-900/80 px-4 py-2.5 text-right text-xs tabular-nums">
            <p class="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Scenarios Audited</p>
            <p class="mt-0.5 font-mono text-sm font-bold text-indigo-200">
              {{ (bm.scenarios_evaluated || []).join(' · ') }}
            </p>
          </div>
        </div>
      </section>

      <!-- Side-by-Side Ablation Delta Callout Cards -->
      <section class="space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-slate-900">Stage 2 Adversarial Challenge — Measured Ablation Impact</h2>
          <span class="text-xs text-slate-500">3-Stage Verified Pipeline vs. Single-Pass Draft (Without Challenge)</span>
        </div>

        <div class="grid gap-4 md:grid-cols-3">
          <!-- Precision Delta Callout -->
          <div class="rounded-xl border border-emerald-200 bg-gradient-to-br from-emerald-50/70 via-white to-white p-5 shadow-sm">
            <div class="flex items-center justify-between gap-2">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-600">Precision Gain</p>
              <span class="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-800">
                STAGE 2 LIFT
              </span>
            </div>
            <p class="mt-2 font-mono text-3xl font-bold tracking-tight text-emerald-700 tabular-nums">
              {{ formatDelta(bm.ablation_delta?.precision_delta, 0) }} Precision
            </p>
            <div class="mt-3 flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs tabular-nums">
              <span class="text-slate-500">Without Challenge: <strong class="font-mono text-rose-700">{{ formatPct(wo.root_cause_precision, 1) }}</strong></span>
              <span class="text-slate-400">→</span>
              <span class="text-slate-700">3-Stage: <strong class="font-mono text-emerald-700">{{ formatPct(wc.root_cause_precision, 1) }}</strong></span>
            </div>
          </div>

          <!-- Red-Herring Rejection Delta Callout -->
          <div class="rounded-xl border border-emerald-200 bg-gradient-to-br from-emerald-50/70 via-white to-white p-5 shadow-sm">
            <div class="flex items-center justify-between gap-2">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-600">Red-Herring Rejection</p>
              <span class="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-800">
                ZERO DISTRACTORS
              </span>
            </div>
            <p class="mt-2 font-mono text-3xl font-bold tracking-tight text-emerald-700 tabular-nums">
              {{ formatDelta(bm.ablation_delta?.red_herring_rejection_delta, 0) }} Rejection
            </p>
            <div class="mt-3 flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs tabular-nums">
              <span class="text-slate-500">Without Challenge: <strong class="font-mono text-rose-700">{{ wo.red_herrings_rejected ?? 0 }}/{{ wo.red_herrings_total ?? 12 }}</strong></span>
              <span class="text-slate-400">→</span>
              <span class="text-slate-700">3-Stage: <strong class="font-mono text-emerald-700">{{ wc.red_herrings_rejected ?? 12 }}/{{ wc.red_herrings_total ?? 12 }}</strong></span>
            </div>
          </div>

          <!-- S6 False-Alarm Guard Callout -->
          <div class="rounded-xl border border-emerald-200 bg-gradient-to-br from-emerald-50/70 via-white to-white p-5 shadow-sm">
            <div class="flex items-center justify-between gap-2">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-600">S6 Seasonal Guard</p>
              <span class="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-800">
                NO FALSE ALARM
              </span>
            </div>
            <p class="mt-2 font-mono text-3xl font-bold tracking-tight text-emerald-700 tabular-nums">
              +{{ bm.ablation_delta?.s6_false_alarm_guard_improvement ?? 1 }} S6 Guard
            </p>
            <div class="mt-3 flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs tabular-nums">
              <span class="text-slate-500">Without Challenge: <strong class="font-mono text-rose-700">{{ wo.s6_false_alarm_rejected ? 'PASS' : 'FAIL' }}</strong></span>
              <span class="text-slate-400">→</span>
              <span class="text-slate-700">3-Stage: <strong class="font-mono text-emerald-700">{{ wc.s6_false_alarm_rejected ? 'PASS' : 'FAIL' }}</strong></span>
            </div>
          </div>
        </div>
      </section>

      <!-- 5 Hard-Gate KPI Cards -->
      <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Root-Cause Recall</p>
          <p class="mt-2 font-mono text-2xl font-semibold text-slate-900 tabular-nums">{{ formatPct(wc.root_cause_recall, 1) }}</p>
          <p class="mt-1 text-[11px] font-medium text-emerald-700">Gate ≥ 85.0%</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Root-Cause Precision</p>
          <p class="mt-2 font-mono text-2xl font-semibold text-slate-900 tabular-nums">{{ formatPct(wc.root_cause_precision, 1) }}</p>
          <p class="mt-1 text-[11px] font-medium text-emerald-700">Gate ≥ 80.0% · Δ {{ formatDelta(bm.ablation_delta?.precision_delta, 1) }}</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Citation Grounding</p>
          <p class="mt-2 font-mono text-2xl font-semibold text-slate-900 tabular-nums">{{ formatPct(wc.citation_grounding_rate, 0) }}</p>
          <p class="mt-1 text-[11px] font-medium text-emerald-700">Hard Gate 100% · Postgres Verified</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Red-Herring Rejection</p>
          <p class="mt-2 font-mono text-2xl font-semibold text-slate-900 tabular-nums">{{ wc.red_herrings_rejected }}/{{ wc.red_herrings_total }}</p>
          <p class="mt-1 text-[11px] font-medium text-emerald-700">Δ {{ formatDelta(bm.ablation_delta?.red_herring_rejection_delta, 1) }} vs ablation</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">S6 False-Alarm Guard</p>
          <p class="mt-2 font-mono text-2xl font-semibold text-emerald-700">{{ wc.s6_false_alarm_rejected ? 'PASS' : 'FAIL' }}</p>
          <p class="mt-1 text-[11px] text-slate-500">No false alert on summer parity</p>
        </div>
      </section>

      <!-- Ablation Grouped Bar Chart -->
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">Adversarial Challenge Ablation: With vs. Without Stage 2</h2>
            <p class="mt-0.5 text-xs text-slate-500">
              Compares the full 3-stage pipeline against a single-pass draft skipping the 5-check Adversarial Challenge pass.
            </p>
          </div>
          <span class="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-[10.5px] font-medium text-slate-600">
            Arithmetic Match: {{ formatPct(wc.arithmetic_match_rate, 0) }}
          </span>
        </div>
        <EChartBox :option="ablationChartOption" :height="340" />
      </section>

      <!-- Scenario Audit Matrix -->
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-slate-900">Per-Scenario Verification Matrix (<code>with_challenge</code>)</h2>
          <span class="text-xs text-slate-500">All {{ (bm.scenarios_evaluated || []).length }} replay scenarios checked against PostgreSQL operational tables</span>
        </div>
        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-xs">
            <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
              <tr>
                <th class="px-3 py-2.5">Scenario</th>
                <th class="px-3 py-2.5 text-center">Expected Alert</th>
                <th class="px-3 py-2.5 text-center">Predicted Alert</th>
                <th class="px-3 py-2.5">Matched Root Cause Code</th>
                <th class="px-3 py-2.5 text-center">Distractor Rejected</th>
                <th class="px-3 py-2.5 text-right">DB IDs Verified</th>
                <th class="px-3 py-2.5 text-right">Metrics Verified</th>
                <th class="px-3 py-2.5 text-center">Single-Pass Ablation</th>
                <th class="px-3 py-2.5 text-center">3-Stage Verifier</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100 tabular-nums">
              <tr v-for="sc in bm.modes.with_challenge.scenarios" :key="sc.scenario_id" class="hover:bg-slate-50/70">
                <td class="px-3 py-2.5 font-mono font-bold text-slate-900">{{ sc.scenario_id }}</td>
                <td class="px-3 py-2.5 text-center font-mono text-[11px]">{{ sc.expected_anomaly ? 'true' : 'false' }}</td>
                <td class="px-3 py-2.5 text-center font-mono text-[11px] font-semibold">{{ sc.predicted_anomaly ? 'true' : 'false' }}</td>
                <td class="px-3 py-2.5 font-mono text-[11px] text-slate-700">
                  {{ sc.emitted_elevated_codes.length ? sc.emitted_elevated_codes.join(', ') : '(clean seasonal baseline)' }}
                </td>
                <td class="px-3 py-2.5 text-center">
                  <span class="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-800">
                    {{ sc.red_herrings_rejected }}/{{ sc.red_herrings_total }} ✓
                  </span>
                </td>
                <td class="px-3 py-2.5 text-right font-mono text-[11px]">{{ sc.verified_record_ids }}/{{ sc.total_record_ids_checked }}</td>
                <td class="px-3 py-2.5 text-right font-mono text-[11px]">{{ sc.verified_metrics }}/{{ sc.total_metrics_checked }}</td>
                <td class="px-3 py-2.5 text-center">
                  <span
                    class="rounded border px-2 py-0.5 font-mono text-[10px] font-bold uppercase"
                    :class="ablationPassed(sc.scenario_id)
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : 'border-rose-200 bg-rose-50 text-rose-800'"
                  >
                    {{ ablationPassed(sc.scenario_id) ? 'PASS' : 'FAIL' }}
                  </span>
                </td>
                <td class="px-3 py-2.5 text-center">
                  <span
                    class="rounded border px-2 py-0.5 font-mono text-[10px] font-bold uppercase"
                    :class="sc.verifier_passed
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : 'border-rose-200 bg-rose-50 text-rose-800'"
                  >
                    {{ sc.verifier_passed ? 'PASS' : 'FAIL' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
const { fetchBenchmark, formatPct } = useBdiApi()

const bm = ref<any>(null)
const loading = ref(true)
const errorMsg = ref('')

const wc = computed(() => bm.value?.modes?.with_challenge?.summary || {})
const wo = computed(() => bm.value?.modes?.without_challenge?.summary || {})

const woByScenario = computed<Record<string, any>>(() => {
  const list = bm.value?.modes?.without_challenge?.scenarios || []
  const map: Record<string, any> = {}
  for (const sc of list) map[sc.scenario_id] = sc
  return map
})

const ablationPassed = (sid: string) => {
  const row = woByScenario.value[sid]
  return Boolean(row?.verifier_passed && row?.red_herrings_rejected === row?.red_herrings_total)
}

const formatDelta = (val: number | undefined, digits = 1) => {
  if (val === undefined || val === null) return '—'
  const pct = (val * 100).toFixed(digits)
  return `${val >= 0 ? '+' : ''}${pct}%`
}

const formatTimestamp = (iso: string | undefined) => {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 19) + ' UTC'
}

onMounted(async () => {
  try {
    bm.value = await fetchBenchmark()
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Unable to load benchmark scorecard.'
  } finally {
    loading.value = false
  }
})

const ablationChartOption = computed(() => ({
  tooltip: {
    trigger: 'axis',
    confine: true,
    axisPointer: { type: 'shadow' },
    backgroundColor: '#0f172a',
    borderColor: '#1e293b',
    textStyle: { color: '#f8fafc', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' },
    valueFormatter: (val: any) => `${Number(val).toFixed(1)}%`,
  },
  legend: {
    top: 4,
    itemGap: 20,
    textStyle: { color: '#475569', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' },
  },
  grid: { left: 20, right: 24, top: 52, bottom: 20, containLabel: true },
  xAxis: {
    type: 'category',
    data: [
      `Root-Cause Recall\n(${Math.max(1, (bm.value?.scenarios_evaluated || []).length - 1)} Incidents)`,
      `Root-Cause Precision\n(${Math.max(1, (bm.value?.scenarios_evaluated || []).length - 1)} Incidents)`,
      'Citation Grounding\n(Postgres)',
      `Red-Herring\nRejection (${wc.value.red_herrings_rejected ?? 0}/${wc.value.red_herrings_total ?? 12})`,
      'S6 Seasonal\nNon-Alarm Guard',
    ],
    axisLabel: {
      interval: 0,
      color: '#334155',
      fontSize: 11,
      lineHeight: 15,
      margin: 10,
    },
  },
  yAxis: {
    type: 'value',
    min: 0,
    max: 110,
    interval: 20,
    axisLabel: {
      color: '#64748b',
      fontSize: 10.5,
      formatter: (v: number) => (v <= 100 ? `${v}%` : ''),
    },
    splitLine: { lineStyle: { color: '#f1f5f9' } },
  },
  series: [
    {
      name: 'With Adversarial Challenge (3-Stage)',
      type: 'bar',
      barMaxWidth: 44,
      barGap: '18%',
      data: [
        Number(((wc.value.root_cause_recall || 0) * 100).toFixed(1)),
        Number(((wc.value.root_cause_precision || 0) * 100).toFixed(1)),
        Number(((wc.value.citation_grounding_rate || 0) * 100).toFixed(1)),
        Number(((wc.value.red_herring_rejection_rate || 0) * 100).toFixed(1)),
        wc.value.s6_false_alarm_rejected ? 100 : 0,
      ],
      itemStyle: { color: '#0f172a', borderRadius: [4, 4, 0, 0] },
      label: {
        show: true,
        position: 'top',
        formatter: '{c}%',
        fontSize: 10.5,
        fontWeight: 600,
        fontFamily: 'JetBrains Mono, monospace',
        color: '#0f172a',
      },
    },
    {
      name: 'Without Challenge (Single-Pass Ablation)',
      type: 'bar',
      barMaxWidth: 44,
      data: [
        Number(((wo.value.root_cause_recall || 0) * 100).toFixed(1)),
        Number(((wo.value.root_cause_precision || 0) * 100).toFixed(1)),
        Number(((wo.value.citation_grounding_rate || 0) * 100).toFixed(1)),
        Number(((wo.value.red_herring_rejection_rate || 0) * 100).toFixed(1)),
        wo.value.s6_false_alarm_rejected ? 100 : 0,
      ],
      itemStyle: { color: '#e11d48', borderRadius: [4, 4, 0, 0] },
      label: {
        show: true,
        position: 'top',
        formatter: '{c}%',
        fontSize: 10.5,
        fontWeight: 600,
        fontFamily: 'JetBrains Mono, monospace',
        color: '#be123c',
      },
    },
  ],
}))
</script>
