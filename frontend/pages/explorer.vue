<template>
  <div class="space-y-6">
    <!-- Metadata-Driven Sub-Navigation Tabs -->
    <div class="bdi-card flex flex-wrap items-center justify-between gap-3 p-3">
      <div class="flex flex-wrap gap-1.5">
        <button
          v-for="dept in departments"
          :key="dept.department_id"
          type="button"
          class="inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition"
          :class="activeTab === dept.department_id
            ? 'bg-gradient-to-r from-slate-950 to-indigo-950 text-white shadow-sm'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'"
          @click="activeTab = dept.department_id"
        >
          <span>{{ dept.display_name }}</span>
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition"
          :class="activeTab === 'competitors'
            ? 'bg-gradient-to-r from-slate-950 to-indigo-950 text-white shadow-sm'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'"
          @click="activeTab = 'competitors'"
        >
          <span>Competitors &amp; External Signals</span>
        </button>
      </div>
      <div class="flex items-center gap-2">
        <span class="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-[11px] text-slate-600">
          Case: <strong class="text-slate-900">{{ selectedScenarioId }}</strong>
        </span>
      </div>
    </div>

    <!-- Inline Department-Scoped AI Case Analyst -->
    <CaseAiPanel
      class="no-print"
      :scenario-id="selectedScenarioId"
      :department-scope="activeTab"
      compact
      :title="`Ask AI — ${activeTabLabel}`"
      :subtitle="`Discuss ${activeTabLabel} findings, metrics, and PostgreSQL evidence for ${selectedScenarioId}.`"
    />

    <SkeletonCards v-if="loading" variant="explorer" />

    <div v-else-if="errorMsg" class="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
      {{ errorMsg }}
    </div>

    <!-- Competitors & External Signals Tab -->
    <template v-else-if="activeTab === 'competitors' && compData">
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">Regional Market Demand &amp; Search Indices</h2>
            <p class="text-xs text-slate-500">YoY / seasonality-adjusted demand indices across BH, SA, and AE.</p>
          </div>
          <span
            class="rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase"
            :class="compData.cross_region_demand_shock
              ? 'border-rose-200 bg-rose-50 text-rose-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-800'"
          >
            {{ compData.cross_region_demand_shock ? 'Cross-Region Shock Detected' : 'Regional Demand Normal' }}
          </span>
        </div>
        <EChartBox :option="marketChartOption" :height="280" />
      </section>

      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <h2 class="mb-3 text-sm font-semibold text-slate-900">Selectable Competitor Watchlist</h2>
        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-xs">
            <thead class="bg-slate-50 text-left text-[11px] font-semibold uppercase text-slate-500">
              <tr>
                <th class="px-3 py-2">Competitor</th>
                <th class="px-3 py-2">Regions</th>
                <th class="px-3 py-2">Segments</th>
                <th class="px-3 py-2">Positioning</th>
                <th class="px-3 py-2 text-right">Watchlist</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              <tr v-for="c in compData.competitors" :key="c.competitor_id" class="hover:bg-slate-50/70">
                <td class="px-3 py-2.5">
                  <div class="font-semibold text-slate-900">{{ c.name }}</div>
                  <code class="text-[10px] text-slate-500">{{ c.competitor_id }}</code>
                </td>
                <td class="px-3 py-2.5 text-slate-700">{{ c.primary_regions }}</td>
                <td class="px-3 py-2.5 text-slate-700">{{ c.target_segments }}</td>
                <td class="max-w-md px-3 py-2.5 text-slate-600">{{ c.positioning }}</td>
                <td class="px-3 py-2.5 text-right">
                  <button
                    type="button"
                    class="rounded-md border px-3 py-1 text-[11px] font-semibold transition"
                    :class="c.is_watched
                      ? 'border-slate-900 bg-slate-900 text-white hover:bg-slate-700'
                      : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'"
                    @click="handleToggleWatch(c)"
                  >
                    {{ c.is_watched ? 'Watching' : 'Watch' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">Active External Signals &amp; Deterministic Corroboration</h2>
            <p class="text-xs text-slate-500">
              External market and competitor headlines are tested against CRM loss mentions, region/segment overlap, and statistical lift.
            </p>
          </div>
          <button
            type="button"
            :disabled="syncingSignals"
            class="inline-flex items-center gap-1.5 rounded-lg border border-slate-900 bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-60"
            @click="handleSyncLiveSignals"
          >
            <span>{{ syncingSignals ? 'Syncing GCC Feeds…' : 'Sync Live GCC & Competitor News' }}</span>
          </button>
        </div>

        <!-- Live Sync Banner / Toast Feedback -->
        <div
          v-if="syncFeedback"
          class="flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-xs"
          :class="syncFeedback.tone === 'success'
            ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
            : syncFeedback.tone === 'info'
              ? 'border-amber-200 bg-amber-50 text-amber-900'
              : 'border-rose-200 bg-rose-50 text-rose-800'"
        >
          <div class="space-y-0.5">
            <p class="font-semibold">{{ syncFeedback.title }}</p>
            <p class="leading-relaxed opacity-90">{{ syncFeedback.message }}</p>
          </div>
          <button
            type="button"
            class="shrink-0 text-[11px] font-semibold opacity-70 hover:opacity-100"
            @click="syncFeedback = null"
          >
            Dismiss
          </button>
        </div>

        <div class="grid gap-3 md:grid-cols-2">
          <article
            v-for="sig in compData.signal_assessments"
            :key="sig.signal_id"
            class="rounded-xl border border-slate-200 bg-white p-4"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <code class="text-[11px] font-semibold text-slate-800">{{ sig.signal_id }}</code>
                <span class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-600">
                  {{ sig.signal_scope.replace(/_/g, ' ') }}
                </span>
                <span class="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] text-slate-600">
                  {{ sig.region }} · {{ sig.segment }}
                </span>
              </div>
              <span
                class="rounded border px-2 py-0.5 text-[10px] font-bold uppercase"
                :class="sig.corroboration_status === 'corroborated'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-slate-200 bg-slate-100 text-slate-600'"
              >
                {{ sig.corroboration_status.replace('_', ' ') }}
              </span>
            </div>
            <h3 class="mt-2 text-xs font-semibold text-slate-900">{{ sig.title }}</h3>
            <p class="mt-1 text-xs text-slate-600">{{ sig.summary }}</p>
            <p class="mt-2 rounded bg-slate-50 p-2 text-[11px] text-slate-700">
              {{ sig.corroboration_reason }}
            </p>
            <div class="mt-2 flex items-center justify-between text-[10px] text-slate-500">
              <span>{{ sig.source_name }} · {{ sig.published_date }}</span>
              <span v-if="sig.competitor_id" class="font-mono">{{ sig.competitor_id }}</span>
            </div>
          </article>
        </div>
      </section>
    </template>

    <!-- Dynamic Department Pack Views -->
    <template v-else-if="deptData">
      <!-- Marketing Pack -->
      <template v-if="activeTab === 'marketing'">
        <div class="rounded-lg border border-slate-200 bg-slate-100 px-4 py-2.5 text-xs text-slate-700">
          <strong>Accounting Basis:</strong> Campaign return is labeled <strong>Booked New ARR / Spend (non-recognized ROAS)</strong>.
          CAC payback uses explicit gross margin assumption <strong>{{ deptData.explorer.accounting_notes.gross_margin_assumption }}</strong>.
        </div>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <div class="mb-3">
            <h2 class="text-sm font-semibold text-slate-900">Campaign Media Spend vs. ICP Fit &amp; MQL→SQL Conversion</h2>
            <p class="text-xs text-slate-500">Isolates media spend concentration against downstream lead qualification efficiency.</p>
          </div>
          <EChartBox :option="marketingChartOption" :height="320" />
        </section>

        <!-- Monthly Spend vs MQL->SQL Trend Chart (when backend monthly_trend is present) -->
        <section v-if="marketingMonthlyTrend.length" class="rounded-xl border border-slate-200 bg-white p-5">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 class="text-sm font-semibold text-slate-900">Monthly Spend vs. MQL→SQL Conversion Trend</h2>
              <p class="text-xs text-slate-500">
                Tracks monthly paid spend alongside MQL→SQL conversion rate and average lead ICP score across the scenario timeline.
              </p>
            </div>
            <span class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10.5px] font-medium text-slate-600 tabular-nums">
              {{ marketingMonthlyTrend.length }} Months
            </span>
          </div>
          <EChartBox :option="marketingTrendOption" :height="300" />
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Per-Campaign Performance Breakdown</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-2.5 py-2">Campaign</th>
                  <th class="px-2.5 py-2">Channel</th>
                  <th class="px-2.5 py-2 text-right">Spend</th>
                  <th class="px-2.5 py-2 text-right">Clicks</th>
                  <th class="px-2.5 py-2 text-right">Leads</th>
                  <th class="px-2.5 py-2 text-right">Avg ICP</th>
                  <th class="px-2.5 py-2 text-right">MQL→SQL</th>
                  <th class="px-2.5 py-2 text-right">Cost/SQL</th>
                  <th class="px-2.5 py-2 text-right">Pipeline</th>
                  <th class="px-2.5 py-2 text-right">Booked ARR/Spend</th>
                  <th class="px-2.5 py-2 text-right">CAC Payback</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100 tabular-nums">
                <tr
                  v-for="c in deptData.explorer.campaigns"
                  :key="c.campaign_id"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === c.campaign_id) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-2.5 py-2">
                    <div class="font-mono font-semibold text-slate-900">{{ c.campaign_id }}</div>
                    <div class="max-w-[180px] truncate text-[10px] text-slate-500" :title="c.name">{{ c.name }}</div>
                  </td>
                  <td class="px-2.5 py-2 text-slate-600">{{ c.channel }}</td>
                  <td class="px-2.5 py-2 text-right">{{ formatBhd(c.spend_bhd) }}</td>
                  <td class="px-2.5 py-2 text-right">{{ c.clicks.toLocaleString() }}</td>
                  <td class="px-2.5 py-2 text-right">{{ c.leads_generated }}</td>
                  <td class="px-2.5 py-2 text-right font-medium">{{ formatNum(c.avg_icp_score, 1) }}</td>
                  <td class="px-2.5 py-2 text-right font-semibold">{{ formatPct(c.mql_to_sql_rate) }}</td>
                  <td class="px-2.5 py-2 text-right">{{ c.cost_per_sql_bhd ? formatBhd(c.cost_per_sql_bhd) : '—' }}</td>
                  <td class="px-2.5 py-2 text-right">{{ formatBhd(c.attributed_pipeline_bhd) }}</td>
                  <td class="px-2.5 py-2 text-right">{{ c.booked_new_arr_to_spend !== null ? `${formatNum(c.booked_new_arr_to_spend, 2)}x` : '—' }}</td>
                  <td class="px-2.5 py-2 text-right">{{ c.cac_payback_months !== null ? `${formatNum(c.cac_payback_months, 1)}m` : '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Sales Pack -->
      <template v-else-if="activeTab === 'sales'">
        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-1 text-sm font-semibold text-slate-900">Rep First-Response Time vs. Proposal-to-Win Rate</h2>
          <p class="mb-3 text-xs text-slate-500">Isolates controllable execution latency (high response hours) from external competitor pressure.</p>
          <EChartBox :option="salesChartOption" :height="310" />
        </section>

        <!-- Regional Team Performance Summary (Team-BH, Team-KSA, Team-UAE) -->
        <section v-if="salesTeams.length" class="rounded-xl border border-slate-200 bg-white p-5">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 class="text-sm font-semibold text-slate-900">Regional Team Performance Summary</h2>
              <p class="text-xs text-slate-500">
                Rolls up GCC regional desks (Team-BH, Team-KSA, Team-UAE) side-by-side before inspecting individual rep outliers.
              </p>
            </div>
            <span class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10.5px] font-medium text-slate-600">
              {{ salesTeams.length }} Regional Desks
            </span>
          </div>

          <div class="grid gap-3 md:grid-cols-3">
            <div
              v-for="tm in salesTeams"
              :key="tm.team"
              class="relative overflow-hidden rounded-2xl border p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md"
              :class="isTeamFlagged(tm)
                ? 'border-rose-200 bg-rose-50/40'
                : 'border-slate-200 bg-slate-50/60'"
            >
              <div class="absolute inset-x-0 top-0 h-1" :class="isTeamFlagged(tm) ? 'bg-rose-500' : 'bg-emerald-500'" />
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-2">
                  <span class="font-mono text-sm font-bold text-slate-900">{{ tm.team }}</span>
                  <span class="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-600 tabular-nums">
                    {{ tm.rep_count }} Reps
                  </span>
                </div>
                <span
                  class="rounded border px-2 py-0.5 text-[10px] font-bold uppercase"
                  :class="isTeamFlagged(tm)
                    ? 'border-rose-200 bg-rose-50 text-rose-800'
                    : 'border-emerald-200 bg-emerald-50 text-emerald-800'"
                >
                  {{ isTeamFlagged(tm) ? 'Bottleneck Watch' : 'On Target' }}
                </span>
              </div>

              <dl class="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs tabular-nums">
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Med / P90 Resp</dt>
                  <dd
                    class="font-mono font-semibold"
                    :class="(tm.median_first_response_hours || 0) > 10 ? 'text-rose-700' : 'text-slate-900'"
                  >
                    {{ formatNum(tm.median_first_response_hours, 1) }}h / {{ formatNum(tm.p90_first_response_hours, 1) }}h
                  </dd>
                </div>
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Prop→Win / Overall</dt>
                  <dd class="font-mono font-semibold text-slate-900">
                    {{ formatPct(tm.proposal_to_win_rate) }} / {{ formatPct(tm.overall_win_rate) }}
                  </dd>
                </div>
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Avg Lead ICP</dt>
                  <dd class="font-mono font-medium text-slate-800">{{ formatNum(tm.avg_icp_score, 1) }} ({{ tm.leads_count }} leads)</dd>
                </div>
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Booked New ARR</dt>
                  <dd class="font-mono font-semibold text-slate-900">{{ formatBhd(tm.booked_new_arr_bhd) }}</dd>
                </div>
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Slow-Follow Loss</dt>
                  <dd
                    class="font-mono font-medium"
                    :class="(tm.slow_follow_up_loss_share || 0) >= 0.25 ? 'text-rose-700 font-semibold' : 'text-slate-700'"
                  >
                    {{ formatPct(tm.slow_follow_up_loss_share) }}
                  </dd>
                </div>
                <div>
                  <dt class="text-[10px] uppercase tracking-wide text-slate-500">Comp-Price Loss</dt>
                  <dd
                    class="font-mono font-medium"
                    :class="(tm.competitor_pricing_loss_share || 0) >= 0.30 ? 'text-amber-700 font-semibold' : 'text-slate-700'"
                  >
                    {{ formatPct(tm.competitor_pricing_loss_share) }}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </section>

        <section class="grid gap-6 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Rep Execution &amp; Lead Quality Fairness Matrix</h2>
            <div class="overflow-x-auto">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th class="px-2 py-2">Rep</th>
                    <th class="px-2 py-2 text-right">Lead ICP</th>
                    <th class="px-2 py-2 text-right">Med Resp</th>
                    <th class="px-2 py-2 text-right">P90 Resp</th>
                    <th class="px-2 py-2 text-right">Prop→Win</th>
                    <th class="px-2 py-2 text-right">Slow Loss</th>
                    <th class="px-2 py-2 text-right">Comp Loss</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 tabular-nums">
                  <tr
                    v-for="r in deptData.explorer.reps"
                    :key="r.rep_id"
                    :class="(r.median_first_response_hours || 0) > 10 ? 'bg-rose-50/50' : 'hover:bg-slate-50/70'"
                  >
                    <td class="px-2 py-2 font-mono font-semibold text-slate-900">{{ r.rep_id }}</td>
                    <td class="px-2 py-2 text-right">{{ formatNum(r.avg_icp_score, 1) }}</td>
                    <td
                      class="px-2 py-2 text-right font-medium"
                      :class="(r.median_first_response_hours || 0) > 10 ? 'text-rose-700 font-semibold' : 'text-slate-800'"
                    >
                      {{ formatNum(r.median_first_response_hours, 1) }}h
                    </td>
                    <td class="px-2 py-2 text-right">{{ formatNum(r.p90_first_response_hours, 1) }}h</td>
                    <td class="px-2 py-2 text-right font-semibold">{{ formatPct(r.proposal_to_win_rate) }}</td>
                    <td class="px-2 py-2 text-right">{{ formatPct(r.slow_follow_up_loss_share) }}</td>
                    <td class="px-2 py-2 text-right">{{ formatPct(r.competitor_pricing_loss_share) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Region × Segment Win Rate &amp; Pricing Pressure</h2>
            <div class="overflow-x-auto">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th class="px-2 py-2">Region</th>
                    <th class="px-2 py-2">Segment</th>
                    <th class="px-2 py-2 text-right">Closed</th>
                    <th class="px-2 py-2 text-right">Win Rate</th>
                    <th class="px-2 py-2 text-right">Comp Price Loss</th>
                    <th class="px-2 py-2 text-right">Won ARR</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 tabular-nums">
                  <tr
                    v-for="s in deptData.explorer.region_segments"
                    :key="`${s.region}-${s.segment}`"
                    :class="(s.competitor_pricing_loss_share || 0) >= 0.35 ? 'bg-amber-50/50' : 'hover:bg-slate-50/70'"
                  >
                    <td class="px-2 py-2 font-mono font-semibold text-slate-900">{{ s.region }}</td>
                    <td class="px-2 py-2 text-slate-700">{{ s.segment }}</td>
                    <td class="px-2 py-2 text-right">{{ s.closed_opps }}</td>
                    <td class="px-2 py-2 text-right font-semibold">{{ formatPct(s.overall_win_rate) }}</td>
                    <td class="px-2 py-2 text-right">{{ formatPct(s.competitor_pricing_loss_share) }}</td>
                    <td class="px-2 py-2 text-right">{{ formatBhd(s.booked_new_arr_bhd) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </template>

      <!-- Support Pack -->
      <template v-else-if="activeTab === 'support'">
        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Monthly Onboarding SLA Breach Rate vs. CSAT</h2>
          <EChartBox :option="supportChartOption" :height="300" />
        </section>

        <section class="grid gap-6 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Ticket Performance by Category</h2>
            <div class="overflow-x-auto">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th class="px-2.5 py-2">Category</th>
                    <th class="px-2.5 py-2 text-right">Volume</th>
                    <th class="px-2.5 py-2 text-right">Med Res</th>
                    <th class="px-2.5 py-2 text-right">P90 Res</th>
                    <th class="px-2.5 py-2 text-right">SLA Breach</th>
                    <th class="px-2.5 py-2 text-right">CSAT</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100 tabular-nums">
                  <tr v-for="cat in deptData.explorer.categories" :key="cat.category" class="hover:bg-slate-50/70">
                    <td class="px-2.5 py-2 font-semibold capitalize text-slate-900">{{ cat.category.replace('_', ' ') }}</td>
                    <td class="px-2.5 py-2 text-right">{{ cat.ticket_count }}</td>
                    <td class="px-2.5 py-2 text-right">{{ formatNum(cat.median_resolution_hours, 1) }}h</td>
                    <td class="px-2.5 py-2 text-right">{{ formatNum(cat.p90_resolution_hours, 1) }}h</td>
                    <td class="px-2.5 py-2 text-right font-semibold">{{ formatPct(cat.sla_breach_rate) }}</td>
                    <td class="px-2.5 py-2 text-right">{{ formatNum(cat.mean_csat, 2) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Matured Cohort Early Churn Summary</h2>
            <dl class="grid grid-cols-2 gap-3 text-xs tabular-nums">
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt class="text-slate-500">Early 30d Churn</dt>
                <dd class="mt-1 text-lg font-semibold text-slate-900">{{ formatPct(deptData.diagnostics.summary_kpis.early_30d_churn_rate) }}</dd>
              </div>
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt class="text-slate-500">Early 90d Churn</dt>
                <dd class="mt-1 text-lg font-semibold text-slate-900">{{ formatPct(deptData.diagnostics.summary_kpis.early_90d_churn_rate) }}</dd>
              </div>
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt class="text-slate-500">Early Churned Subs</dt>
                <dd class="mt-1 text-lg font-semibold text-slate-900">{{ deptData.diagnostics.summary_kpis.early_90d_churned_subs }}</dd>
              </div>
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <dt class="text-slate-500">SLA-Breach Churn Lift</dt>
                <dd class="mt-1 text-lg font-semibold text-slate-900">
                  {{ deptData.diagnostics.summary_kpis.support_correlated_churn_lift >= 0 ? '+' : '' }}{{ formatPct(deptData.diagnostics.summary_kpis.support_correlated_churn_lift) }}
                </dd>
              </div>
            </dl>
          </div>
        </section>
      </template>

      <!-- Finance, Margin & AR Pack -->
      <template v-else-if="activeTab === 'finance'">
        <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Recognized Revenue</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ formatBhd(deptData.diagnostics.summary_kpis.recognized_revenue_bhd) }}</p>
            <p class="mt-1 text-[11px] text-slate-500">Gross Profit: {{ formatBhd(deptData.diagnostics.summary_kpis.gross_profit_bhd) }}</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Realized Gross Margin</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ deptData.diagnostics.summary_kpis.gross_margin_pct }}%</p>
            <p class="mt-1 text-[11px] text-slate-500">Avg Discount: {{ deptData.diagnostics.summary_kpis.avg_discount_pct }}%</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">DSO (Collection Days)</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ deptData.diagnostics.summary_kpis.dso_days }}d</p>
            <p class="mt-1 text-[11px] text-slate-500">Invoices: {{ deptData.diagnostics.summary_kpis.invoice_count }}</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">AR Overdue 60d+</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-rose-700 tabular-nums">{{ formatPct(deptData.diagnostics.summary_kpis.ar_overdue_60d_pct) }}</p>
            <p class="mt-1 text-[11px] text-slate-500">Trapped: {{ formatBhd(deptData.diagnostics.summary_kpis.overdue_60d_bhd) }}</p>
          </div>
        </section>

        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">24-Month Discount Rate vs. Gross Margin %</h2>
            <EChartBox :option="financeTrendOption" :height="280" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Accounts Receivable Aging Buckets (BHD)</h2>
            <EChartBox :option="financeAgingOption" :height="280" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Region × Segment Margin &amp; Collections</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2">Segment</th>
                  <th class="px-3 py-2 text-right">Invoices</th>
                  <th class="px-3 py-2 text-right">Recognized Rev</th>
                  <th class="px-3 py-2 text-right">Avg Discount</th>
                  <th class="px-3 py-2 text-right">Gross Margin</th>
                  <th class="px-3 py-2 text-right">DSO</th>
                  <th class="px-3 py-2 text-right">Overdue 60d+</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="r in deptData.explorer.region_segment_summary"
                  :key="`${r.region}-${r.segment}`"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id.startsWith(`${r.region}::${r.segment}`)) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2 font-mono font-semibold">{{ r.region }}</td>
                  <td class="px-3 py-2">{{ r.segment }}</td>
                  <td class="px-3 py-2 text-right">{{ r.invoice_count }}</td>
                  <td class="px-3 py-2 text-right">{{ formatBhd(r.recognized_revenue_bhd) }}</td>
                  <td class="px-3 py-2 text-right">{{ r.avg_discount_pct }}%</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ r.gross_margin_pct }}%</td>
                  <td class="px-3 py-2 text-right">{{ r.dso_days ?? '—' }}d</td>
                  <td class="px-3 py-2 text-right">{{ formatPct(r.ar_overdue_60d_pct) }} ({{ formatBhd(r.overdue_60d_bhd) }})</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Top Margin-Erosion &amp; Overdue Invoices</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-2.5 py-2">Invoice ID</th>
                  <th class="px-2.5 py-2">Region / Seg</th>
                  <th class="px-2.5 py-2">Issued</th>
                  <th class="px-2.5 py-2 text-right">List BHD</th>
                  <th class="px-2.5 py-2 text-right">Discount %</th>
                  <th class="px-2.5 py-2 text-right">Gross Margin %</th>
                  <th class="px-2.5 py-2 text-right">Days Overdue</th>
                  <th class="px-2.5 py-2">Status</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr v-for="inv in deptData.explorer.top_margin_erosion_invoices" :key="inv.invoice_id" class="hover:bg-slate-50/70">
                  <td class="px-2.5 py-2 font-mono text-[11px] font-semibold">{{ inv.invoice_id }}</td>
                  <td class="px-2.5 py-2">{{ inv.region }} · {{ inv.segment }}</td>
                  <td class="px-2.5 py-2 font-mono text-[11px]">{{ inv.issued_date }}</td>
                  <td class="px-2.5 py-2 text-right">{{ formatBhd(inv.list_amount_bhd) }}</td>
                  <td class="px-2.5 py-2 text-right font-semibold text-rose-700">{{ inv.discount_pct }}%</td>
                  <td class="px-2.5 py-2 text-right">{{ inv.gross_margin_pct }}%</td>
                  <td class="px-2.5 py-2 text-right">{{ inv.days_overdue }}d</td>
                  <td class="px-2.5 py-2 font-mono text-[10px] uppercase">{{ inv.ar_status }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Operations & Fulfillment Pack -->
      <template v-else-if="activeTab === 'operations'">
        <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Deliveries</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ deptData.diagnostics.summary_kpis.delivery_volume }}</p>
            <p class="mt-1 text-[11px] text-slate-500">Window fulfillment orders</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">On-Time SLA Rate</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ formatPct(deptData.diagnostics.summary_kpis.on_time_delivery_rate) }}</p>
            <p class="mt-1 text-[11px] text-slate-500">Delayed: {{ formatPct(deptData.diagnostics.summary_kpis.stockout_or_delay_rate) }}</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Median Cycle Time</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-slate-900 tabular-nums">{{ deptData.diagnostics.summary_kpis.median_fulfillment_days }}d</p>
            <p class="mt-1 text-[11px] text-slate-500">Order to delivery</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Delayed 90d Early Churn</p>
            <p class="mt-1.5 font-mono text-xl font-bold text-rose-700 tabular-nums">{{ formatPct(deptData.diagnostics.summary_kpis.delayed_delivery_early_churn_rate) }}</p>
            <p class="mt-1 text-[11px] text-slate-500">Churned subs: {{ deptData.diagnostics.summary_kpis.delayed_churned_subs }}</p>
          </div>
        </section>

        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">24-Month On-Time SLA % vs. Median Fulfillment Days</h2>
            <EChartBox :option="opsTrendOption" :height="280" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Delayed vs. On-Time 90-Day Early Churn by Region</h2>
            <EChartBox :option="opsChurnOption" :height="280" />
          </div>
        </section>

        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Regional Fulfillment Health</h2>
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2 text-right">Deliveries</th>
                  <th class="px-3 py-2 text-right">On-Time %</th>
                  <th class="px-3 py-2 text-right">Med Days</th>
                  <th class="px-3 py-2 text-right">P90 Days</th>
                  <th class="px-3 py-2 text-right">Delayed Churn</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="r in deptData.explorer.regional_fulfillment"
                  :key="r.region"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.metrics?.region === r.region) ? 'bg-rose-50/60' : ''"
                >
                  <td class="px-3 py-2 font-mono font-semibold">{{ r.region }}</td>
                  <td class="px-3 py-2 text-right">{{ r.delivery_count }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatPct(r.on_time_delivery_rate) }}</td>
                  <td class="px-3 py-2 text-right">{{ r.med_fulfill_days }}d</td>
                  <td class="px-3 py-2 text-right">{{ r.p90_fulfill_days }}d</td>
                  <td class="px-3 py-2 text-right text-rose-700">{{ formatPct(r.delayed_churn_90d_rate) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Delay &amp; Stockout Root Reasons</h2>
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Delay Reason</th>
                  <th class="px-3 py-2 text-right">Count</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr v-for="dr in deptData.explorer.delay_reason_breakdown" :key="dr.delay_reason">
                  <td class="px-3 py-2 font-mono text-[11px]">{{ dr.delay_reason }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ dr.cnt }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- HR & Workforce Capacity Pack (strictly team/desk-level) -->
      <template v-else-if="activeTab === 'hr_capacity'">
        <div class="rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-900">
          <strong>Governance Guardrail:</strong> {{ deptData.explorer.governance_policy_note }}
        </div>

        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Desk Vacancy Rate % vs. Workload / Capacity Ratio</h2>
            <EChartBox :option="hrTeamOption" :height="300" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">24-Month Regional Desk Utilization Trend</h2>
            <EChartBox :option="hrTrendOption" :height="300" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Regional Desk / Team Capacity Breakdown</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Team / Desk</th>
                  <th class="px-3 py-2">Dept</th>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2 text-right">Planned FTE</th>
                  <th class="px-3 py-2 text-right">Active FTE</th>
                  <th class="px-3 py-2 text-right">Vacancy %</th>
                  <th class="px-3 py-2 text-right">Workload/Cap</th>
                  <th class="px-3 py-2 text-right">Avg Ramp</th>
                  <th class="px-3 py-2 text-right">Attrition</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="t in deptData.explorer.team_capacity_table"
                  :key="`${t.department_id}-${t.team_name}`"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === t.team_name) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2 font-mono font-semibold text-slate-900">{{ t.team_name }}</td>
                  <td class="px-3 py-2 uppercase text-[10px] text-slate-600">{{ t.department_id }}</td>
                  <td class="px-3 py-2 font-mono">{{ t.region }}</td>
                  <td class="px-3 py-2 text-right">{{ t.avg_planned }}</td>
                  <td class="px-3 py-2 text-right">{{ t.avg_active }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatPct(t.vacancy_rate) }}</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="t.workload_to_capacity_ratio > 1.15 ? 'text-rose-700' : ''">{{ t.workload_to_capacity_ratio }}x</td>
                  <td class="px-3 py-2 text-right">{{ t.avg_ramp_months }} mo</td>
                  <td class="px-3 py-2 text-right">{{ t.attrition_events }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Product & Engineering Pack -->
      <template v-else-if="activeTab === 'product'">
        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Release Defect Rate % vs. Active Seat Utilization %</h2>
            <EChartBox :option="productTrendOption" :height="300" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Defect Root-Cause Breakdown</h2>
            <EChartBox :option="productCauseOption" :height="300" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Module × Region Release Quality Matrix</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Module</th>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2 text-right">Releases</th>
                  <th class="px-3 py-2 text-right">Defect %</th>
                  <th class="px-3 py-2 text-right">Seat Util %</th>
                  <th class="px-3 py-2 text-right">Adoption %</th>
                  <th class="px-3 py-2 text-right">Bug MTTR</th>
                  <th class="px-3 py-2 text-right">Major Defect %</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="m in deptData.explorer.modules"
                  :key="`${m.module_name}-${m.region}`"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === `${m.module_name}::${m.region}`) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2 font-mono font-semibold text-slate-900">{{ m.module_name }}</td>
                  <td class="px-3 py-2 font-mono">{{ m.region }}</td>
                  <td class="px-3 py-2 text-right">{{ m.releases }}</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="m.defect_rate_pct >= 10 ? 'text-rose-700' : ''">{{ formatNum(m.defect_rate_pct, 1) }}%</td>
                  <td class="px-3 py-2 text-right">{{ formatNum(m.active_seat_utilization_pct, 1) }}%</td>
                  <td class="px-3 py-2 text-right">{{ formatNum(m.feature_adoption_pct, 1) }}%</td>
                  <td class="px-3 py-2 text-right">{{ formatNum(m.bug_mttr_hours, 1) }}h</td>
                  <td class="px-3 py-2 text-right">{{ formatPct(m.major_defect_rate) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- IT & Infrastructure Pack -->
      <template v-else-if="activeTab === 'it_infra'">
        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">API P95 Latency (ms) vs. SLA Breach Rate %</h2>
            <EChartBox :option="itTrendOption" :height="300" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Infrastructure Incident Type Breakdown</h2>
            <EChartBox :option="itTypeOption" :height="300" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Service × Region Latency &amp; SLA Credits</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Service</th>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2 text-right">Events</th>
                  <th class="px-3 py-2 text-right">Avg P95 (ms)</th>
                  <th class="px-3 py-2 text-right">Downtime (min)</th>
                  <th class="px-3 py-2 text-right">SLA Breach</th>
                  <th class="px-3 py-2 text-right">SLA Credits</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="s in deptData.explorer.services"
                  :key="`${s.service_name}-${s.region}`"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === `${s.service_name}::${s.region}`) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2 font-mono font-semibold text-slate-900">{{ s.service_name }}</td>
                  <td class="px-3 py-2 font-mono">{{ s.region }}</td>
                  <td class="px-3 py-2 text-right">{{ s.incident_count }}</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="s.avg_p95_latency_ms >= 350 ? 'text-rose-700' : ''">{{ formatNum(s.avg_p95_latency_ms, 0) }} ms</td>
                  <td class="px-3 py-2 text-right">{{ formatNum(s.avg_downtime_minutes, 1) }}m</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatPct(s.sla_breach_rate) }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatBhd(s.sla_credit_bhd) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Procurement & Vendor Management Pack -->
      <template v-else-if="activeTab === 'procurement'">
        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Vendor Lead Time (Days) vs. Cost Variance %</h2>
            <EChartBox :option="procTrendOption" :height="300" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Supplier Delay Cause Breakdown</h2>
            <EChartBox :option="procDelayOption" :height="300" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Hardware Supplier SLA &amp; Cost Overrun Matrix</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Supplier</th>
                  <th class="px-3 py-2">Category</th>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2 text-right">POs</th>
                  <th class="px-3 py-2 text-right">Avg / Promised</th>
                  <th class="px-3 py-2 text-right">On-Time %</th>
                  <th class="px-3 py-2 text-right">Cost Var %</th>
                  <th class="px-3 py-2 text-right">Overrun</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="s in deptData.explorer.suppliers"
                  :key="s.supplier_id"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === s.supplier_id) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2">
                    <div class="font-mono font-semibold text-slate-900">{{ s.supplier_id }}</div>
                    <div class="text-[10px] text-slate-500">{{ s.supplier_name }}</div>
                  </td>
                  <td class="px-3 py-2 text-slate-600">{{ s.item_category }}</td>
                  <td class="px-3 py-2 font-mono">{{ s.region }}</td>
                  <td class="px-3 py-2 text-right">{{ s.po_count }}</td>
                  <td class="px-3 py-2 text-right">{{ formatNum(s.avg_lead_days, 1) }}d / {{ formatNum(s.promised_lead_days, 1) }}d</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="s.on_time_rate < 0.78 ? 'text-rose-700' : ''">{{ formatPct(s.on_time_rate) }}</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="s.unit_cost_variance_pct >= 10 ? 'text-rose-700' : ''">{{ s.unit_cost_variance_pct >= 0 ? '+' : '' }}{{ formatNum(s.unit_cost_variance_pct, 1) }}%</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatBhd(s.cost_overrun_bhd) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Legal, Risk & Compliance Pack -->
      <template v-else-if="activeTab === 'legal_compliance'">
        <section class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Median Redline Days vs. Legal SLA Breach %</h2>
            <EChartBox :option="legalTrendOption" :height="300" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h2 class="mb-2 text-sm font-semibold text-slate-900">Contract Clause Blocker Breakdown</h2>
            <EChartBox :option="legalBlockerOption" :height="300" />
          </div>
        </section>

        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Region × Segment Contract Review &amp; Blocked ACV</h2>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Region</th>
                  <th class="px-3 py-2">Segment</th>
                  <th class="px-3 py-2 text-right">Contracts</th>
                  <th class="px-3 py-2 text-right">Med Redline / SLA</th>
                  <th class="px-3 py-2 text-right">SLA Breach %</th>
                  <th class="px-3 py-2 text-right">Exception %</th>
                  <th class="px-3 py-2 text-right">Breached ACV</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr
                  v-for="c in deptData.explorer.cohorts"
                  :key="`${c.region}-${c.segment}`"
                  :class="deptData.diagnostics.bottlenecks?.some((b: any) => b.entity_id === `${c.region}::${c.segment}`) ? 'bg-rose-50/60' : 'hover:bg-slate-50/70'"
                >
                  <td class="px-3 py-2 font-mono font-semibold text-slate-900">{{ c.region }}</td>
                  <td class="px-3 py-2 text-slate-700">{{ c.segment }}</td>
                  <td class="px-3 py-2 text-right">{{ c.contract_count }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatNum(c.med_redline_days, 1) }}d / {{ formatNum(c.sla_target_days, 1) }}d</td>
                  <td class="px-3 py-2 text-right font-semibold" :class="c.sla_breach_rate >= 0.30 ? 'text-rose-700' : ''">{{ formatPct(c.sla_breach_rate) }}</td>
                  <td class="px-3 py-2 text-right">{{ formatPct(c.compliance_exception_rate) }}</td>
                  <td class="px-3 py-2 text-right font-semibold">{{ formatBhd(c.breached_acv_bhd) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <!-- Generic Fallback for Future Pluggable Departments -->
      <template v-else>
        <section class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="text-sm font-semibold text-slate-900">{{ deptData.metadata.display_name }}</h2>
          <pre class="mt-3 overflow-x-auto rounded bg-slate-50 p-4 text-xs">{{ JSON.stringify(deptData.diagnostics.summary_kpis, null, 2) }}</pre>
        </section>
      </template>

      <!-- Cross-Month Lagged Cohort Propagation Chart -->
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3">
          <h2 class="text-sm font-semibold text-slate-900">Lagged Cohort Propagation Timeline</h2>
          <p class="text-xs text-slate-500">
            Traces monthly cohorts across T-3..T0 so upstream shifts (e.g., campaign ICP or onboarding SLA) connect cleanly to downstream pipeline and churn.
          </p>
        </div>
        <EChartBox :option="cohortChartOption" :height="280" />
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
const {
  selectedScenarioId,
  departments,
  fetchDepartmentExplorer,
  fetchCompetitors,
  toggleCompetitorWatch,
  syncLiveSignals,
  formatBhd,
  formatPct,
  formatNum,
} = useBdiApi()

const activeTab = ref<string>('marketing')
const activeTabLabel = computed(() => {
  if (activeTab.value === 'competitors') return 'Competitors & External Signals'
  const match = departments.value.find(d => d.department_id === activeTab.value)
  return match?.display_name || activeTab.value
})
const deptData = ref<any>(null)
const compData = ref<any>(null)
const loading = ref(true)
const errorMsg = ref('')
const syncingSignals = ref(false)
const syncFeedback = ref<{ tone: 'success' | 'info' | 'error'; title: string; message: string } | null>(null)

const REP_TEAM_FALLBACK: Record<string, string> = {
  'REP-01': 'Team-BH',
  'REP-02': 'Team-BH',
  'REP-03': 'Team-KSA',
  'REP-04': 'Team-KSA',
  'REP-05': 'Team-KSA',
  'REP-06': 'Team-UAE',
  'REP-07': 'Team-UAE',
  'REP-08': 'Team-UAE',
}

const loadTab = async () => {
  loading.value = true
  errorMsg.value = ''
  syncFeedback.value = null
  try {
    if (activeTab.value === 'competitors') {
      compData.value = await fetchCompetitors(selectedScenarioId.value)
      deptData.value = null
    } else {
      deptData.value = await fetchDepartmentExplorer(selectedScenarioId.value, activeTab.value)
      compData.value = null
    }
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Failed to load explorer payload.'
  } finally {
    loading.value = false
  }
}

const handleToggleWatch = async (comp: any) => {
  try {
    const res = await toggleCompetitorWatch(selectedScenarioId.value, comp.competitor_id, !comp.is_watched)
    comp.is_watched = res.competitor.is_watched
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Failed to update competitor watchlist.'
  }
}

const handleSyncLiveSignals = async () => {
  syncingSignals.value = true
  syncFeedback.value = null
  try {
    const res = await syncLiveSignals(selectedScenarioId.value, { rss_urls: [], max_items: 10 })
    const inserted = res?.inserted_count ?? res?.synced_count ?? 0
    syncFeedback.value = {
      tone: 'success',
      title: 'Live GCC & Competitor News Synced',
      message: `Synchronized ${inserted} new external signal(s) into ${selectedScenarioId.value}. Re-evaluating CRM corroboration…`,
    }
    compData.value = await fetchCompetitors(selectedScenarioId.value)
  } catch (e: any) {
    const status = e?.response?.status || e?.statusCode || e?.status
    const detail = e?.data?.detail || e?.message || 'Unable to sync live news feeds.'
    if (status === 403 || String(detail).includes('ENABLE_LIVE_SIGNALS')) {
      syncFeedback.value = {
        tone: 'info',
        title: 'Benchmark Replay Isolation Active (ENABLE_LIVE_SIGNALS=false)',
        message: 'Live RSS/GDELT ingestion is intentionally disabled during structured benchmark replay to keep S1–S12 external signal corroboration deterministic. Set ENABLE_LIVE_SIGNALS=true on the FastAPI server to ingest live GCC feeds.',
      }
    } else {
      syncFeedback.value = {
        tone: 'error',
        title: 'Live Signal Sync Failed',
        message: detail,
      }
    }
  } finally {
    syncingSignals.value = false
  }
}

watch([selectedScenarioId, activeTab], loadTab, { immediate: true })

const salesTeams = computed<any[]>(() => {
  const apiTeams = deptData.value?.explorer?.teams
  if (Array.isArray(apiTeams) && apiTeams.length) {
    return apiTeams
  }
  const reps: any[] = deptData.value?.explorer?.reps || []
  if (!reps.length) return []
  const buckets = new Map<string, any[]>()
  for (const r of reps) {
    const team = r.team || REP_TEAM_FALLBACK[r.rep_id] || 'GCC Desk'
    if (!buckets.has(team)) buckets.set(team, [])
    buckets.get(team)!.push(r)
  }
  const avg = (vals: number[]) => (vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null)
  return Array.from(buckets.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([team, members]) => {
      const leadsCount = members.reduce((s, m) => s + (Number(m.leads_count) || 0), 0)
      const closedOpps = members.reduce((s, m) => s + (Number(m.closed_opps) || 0), 0)
      const wonOpps = members.reduce((s, m) => s + (Number(m.won_opps) || 0), 0)
      const bookedArr = members.reduce((s, m) => s + (Number(m.booked_new_arr_bhd) || 0), 0)
      const icps = members.map(m => m.avg_icp_score).filter((v): v is number => v !== null && v !== undefined)
      const medResps = members.map(m => m.median_first_response_hours).filter((v): v is number => v !== null && v !== undefined)
      const p90Resps = members.map(m => m.p90_first_response_hours).filter((v): v is number => v !== null && v !== undefined)
      const propWins = members.map(m => m.proposal_to_win_rate).filter((v): v is number => v !== null && v !== undefined)
      const slowShares = members.map(m => m.slow_follow_up_loss_share).filter((v): v is number => v !== null && v !== undefined)
      const compShares = members.map(m => m.competitor_pricing_loss_share).filter((v): v is number => v !== null && v !== undefined)
      return {
        team,
        rep_count: members.length,
        leads_count: leadsCount,
        avg_icp_score: avg(icps),
        median_first_response_hours: avg(medResps),
        p90_first_response_hours: p90Resps.length ? Math.max(...p90Resps) : null,
        closed_opps: closedOpps,
        won_opps: wonOpps,
        proposal_to_win_rate: avg(propWins),
        overall_win_rate: closedOpps > 0 ? wonOpps / closedOpps : null,
        slow_follow_up_loss_share: avg(slowShares),
        competitor_pricing_loss_share: avg(compShares),
        booked_new_arr_bhd: bookedArr,
      }
    })
})

const isTeamFlagged = (tm: any) => {
  return (
    (Number(tm.median_first_response_hours) || 0) > 10 ||
    (Number(tm.slow_follow_up_loss_share) || 0) >= 0.25 ||
    (Number(tm.competitor_pricing_loss_share) || 0) >= 0.35
  )
}

const marketingMonthlyTrend = computed<any[]>(() => {
  const rows = deptData.value?.explorer?.monthly_trend
  return Array.isArray(rows) ? rows : []
})

const darkTooltip = {
  confine: true,
  backgroundColor: '#0f172a',
  borderColor: '#1e293b',
  textStyle: { color: '#f8fafc', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' },
}

const marketingChartOption = computed(() => {
  const rows = deptData.value?.explorer?.campaigns || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 44, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.campaign_id), axisLabel: { fontSize: 11, color: '#475569' } },
    yAxis: [
      { type: 'value', name: 'Spend (BHD)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { fontSize: 10, color: '#64748b' } },
      { type: 'value', name: 'ICP / MQL→SQL %', min: 0, max: 100, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { fontSize: 10, color: '#64748b' }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Spend (BHD)', type: 'bar', data: rows.map((r: any) => r.spend_bhd), itemStyle: { color: '#cbd5e1', borderRadius: [3, 3, 0, 0] } },
      { name: 'Avg ICP Score', type: 'line', yAxisIndex: 1, data: rows.map((r: any) => r.avg_icp_score), lineStyle: { color: '#0f172a', width: 2 }, itemStyle: { color: '#0f172a' } },
      {
        name: 'MQL→SQL (%)',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r: any) => r.mql_to_sql_rate !== null ? Number((r.mql_to_sql_rate * 100).toFixed(1)) : null),
        lineStyle: { color: '#e11d48', width: 2 },
        itemStyle: { color: '#e11d48' },
      },
    ],
  }
})

const marketingTrendOption = computed(() => {
  const rows = marketingMonthlyTrend.value
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 44, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { fontSize: 10, color: '#64748b' } },
    yAxis: [
      { type: 'value', name: 'Monthly Spend (BHD)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { fontSize: 10, color: '#64748b' } },
      { type: 'value', name: 'Rate % / ICP', min: 0, max: 100, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { fontSize: 10, color: '#64748b' }, splitLine: { show: false } },
    ],
    series: [
      {
        name: 'Spend (BHD)',
        type: 'bar',
        data: rows.map((r: any) => r.spend_bhd),
        itemStyle: { color: '#cbd5e1', borderRadius: [2, 2, 0, 0] },
      },
      {
        name: 'MQL→SQL (%)',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: rows.map((r: any) => r.mql_to_sql_rate !== null && r.mql_to_sql_rate !== undefined ? Number((r.mql_to_sql_rate * 100).toFixed(1)) : null),
        lineStyle: { color: '#e11d48', width: 2.2 },
        itemStyle: { color: '#e11d48' },
      },
      {
        name: 'Avg ICP Score',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: rows.map((r: any) => r.avg_icp_score),
        lineStyle: { color: '#0f172a', width: 2, type: 'dashed' },
        itemStyle: { color: '#0f172a' },
      },
    ],
  }
})

const salesChartOption = computed(() => {
  const reps = deptData.value?.explorer?.reps || []
  return {
    tooltip: {
      ...darkTooltip,
      trigger: 'item',
      formatter: (p: any) => `<strong>${p.data[2]}</strong><br/>Med Response: ${p.data[0]}h<br/>Proposal→Win: ${p.data[1]}%`,
    },
    grid: { left: 20, right: 64, top: 32, bottom: 42, containLabel: true },
    xAxis: { type: 'value', name: 'Median First Response (hrs)', nameLocation: 'middle', nameGap: 26, axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: {
      type: 'value',
      name: 'Proposal → Win (%)',
      nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' },
      min: 0,
      max: 105,
      interval: 20,
      axisLabel: { color: '#64748b', fontSize: 10, formatter: (v: number) => (v <= 100 ? `${v}` : '') },
    },
    series: [
      {
        type: 'scatter',
        symbolSize: 16,
        data: reps.map((r: any) => [
          r.median_first_response_hours || 0,
          r.proposal_to_win_rate !== null ? Number((r.proposal_to_win_rate * 100).toFixed(1)) : 0,
          r.rep_id,
        ]),
        label: {
          show: true,
          position: 'right',
          distance: 7,
          formatter: (p: any) => p.data[2],
          fontSize: 10.5,
          fontWeight: 600,
          fontFamily: 'JetBrains Mono, monospace',
          color: '#0f172a',
          backgroundColor: 'rgba(255, 255, 255, 0.88)',
          borderRadius: 3,
          padding: [1, 4],
        },
        labelLayout: {
          moveOverlap: 'shiftY',
        },
        itemStyle: {
          color: (p: any) => (p.data[0] > 10 ? '#e11d48' : '#0f172a'),
        },
      },
    ],
  }
})

const supportChartOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_onboarding_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 44, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { fontSize: 10, color: '#64748b' } },
    yAxis: [
      { type: 'value', name: 'SLA Breach %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, min: 0, max: 100, axisLabel: { fontSize: 10, color: '#64748b' } },
      { type: 'value', name: 'CSAT (1-5)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, min: 1, max: 5, axisLabel: { fontSize: 10, color: '#64748b' }, splitLine: { show: false } },
    ],
    series: [
      {
        name: 'Onboarding SLA Breach %',
        type: 'bar',
        data: rows.map((r: any) => Number((r.onb_sla_breach_rate * 100).toFixed(1))),
        itemStyle: { color: '#e11d48', borderRadius: [2, 2, 0, 0] },
      },
      {
        name: 'Onboarding CSAT',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: rows.map((r: any) => r.onb_csat),
        lineStyle: { color: '#0f172a', width: 2 },
        itemStyle: { color: '#0f172a' },
      },
    ],
  }
})

const financeTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Discount %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Margin %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, min: 45, max: 90, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Avg Discount %', type: 'bar', data: rows.map((r: any) => r.avg_discount_pct), itemStyle: { color: '#e11d48', borderRadius: [2, 2, 0, 0] } },
      { name: 'Gross Margin %', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => r.gross_margin_pct), lineStyle: { color: '#0f172a', width: 2 }, itemStyle: { color: '#0f172a' } },
    ],
  }
})

const financeAgingOption = computed(() => {
  const rows = deptData.value?.explorer?.ar_aging_buckets || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    grid: { left: 20, right: 20, top: 24, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.ar_status), axisLabel: { color: '#475569', fontSize: 10 } },
    yAxis: { type: 'value', name: 'BHD', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      {
        name: 'Billed BHD',
        type: 'bar',
        data: rows.map((r: any) => ({
          value: r.total_bhd,
          itemStyle: { color: r.ar_status === 'overdue_60d_plus' ? '#e11d48' : r.ar_status === 'overdue_30d' ? '#d97706' : '#0f172a', borderRadius: [3, 3, 0, 0] },
        })),
      },
    ],
  }
})

const opsTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'On-Time %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, min: 0, max: 100, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Med Days', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'On-Time %', type: 'bar', data: rows.map((r: any) => Number((r.on_time_delivery_rate * 100).toFixed(1))), itemStyle: { color: '#4f46e5', borderRadius: [2, 2, 0, 0] } },
      { name: 'Median Cycle Days', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => r.med_fulfill_days), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})

const opsChurnOption = computed(() => {
  const rows = deptData.value?.explorer?.delayed_vs_ontime_churn || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 20, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.cohort), axisLabel: { color: '#475569', fontSize: 11 } },
    yAxis: { type: 'value', name: '90d Churn %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, min: 0, max: 100, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      { name: 'Delayed Delivery Churn %', type: 'bar', data: rows.map((r: any) => Number((r.delayed_churn_90d_rate * 100).toFixed(1))), itemStyle: { color: '#e11d48', borderRadius: [3, 3, 0, 0] } },
      { name: 'On-Time Delivery Churn %', type: 'bar', data: rows.map((r: any) => Number((r.ontime_churn_90d_rate * 100).toFixed(1))), itemStyle: { color: '#10b981', borderRadius: [3, 3, 0, 0] } },
    ],
  }
})

const hrTeamOption = computed(() => {
  const rows = deptData.value?.explorer?.team_capacity_table || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 42, bottom: 32, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.team_name), axisLabel: { color: '#475569', fontSize: 10, rotate: 20 } },
    yAxis: [
      { type: 'value', name: 'Vacancy %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Util (x)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Vacancy %', type: 'bar', data: rows.map((r: any) => Number((r.vacancy_rate * 100).toFixed(1))), itemStyle: { color: '#e11d48', borderRadius: [3, 3, 0, 0] } },
      { name: 'Workload / Capacity', type: 'line', yAxisIndex: 1, data: rows.map((r: any) => r.workload_to_capacity_ratio), lineStyle: { color: '#0f172a', width: 2 }, itemStyle: { color: '#0f172a' } },
    ],
  }
})

const hrTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Util (x)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Vacancy %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Utilization (x)', type: 'line', smooth: true, data: rows.map((r: any) => r.workload_to_capacity_ratio), lineStyle: { color: '#4f46e5', width: 2 }, itemStyle: { color: '#4f46e5' } },
      { name: 'Vacancy %', type: 'bar', yAxisIndex: 1, data: rows.map((r: any) => Number((r.vacancy_rate * 100).toFixed(1))), itemStyle: { color: '#cbd5e1', borderRadius: [2, 2, 0, 0] } },
    ],
  }
})

const marketChartOption = computed(() => {
  const checks = compData.value?.regional_market_checks || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 20, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: checks.map((c: any) => c.region), axisLabel: { color: '#475569', fontSize: 11 } },
    yAxis: { type: 'value', name: 'Index', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      { name: 'Demand (Current)', type: 'bar', data: checks.map((c: any) => c.demand_test.current_value), itemStyle: { color: '#0f172a', borderRadius: [3, 3, 0, 0] } },
      { name: 'Demand (Baseline)', type: 'bar', data: checks.map((c: any) => c.demand_test.baseline_value), itemStyle: { color: '#94a3b8', borderRadius: [3, 3, 0, 0] } },
      { name: 'Search (Current)', type: 'bar', data: checks.map((c: any) => c.search_test.current_value), itemStyle: { color: '#e11d48', borderRadius: [3, 3, 0, 0] } },
    ],
  }
})

const productTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 42, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Defect %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Seat Util %', min: 30, max: 100, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Release Defect %', type: 'bar', data: rows.map((r: any) => r.avg_defect_pct), itemStyle: { color: '#e11d48', borderRadius: [2, 2, 0, 0] } },
      { name: 'Seat Utilization %', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => r.avg_seat_util_pct), lineStyle: { color: '#0f172a', width: 2 }, itemStyle: { color: '#0f172a' } },
    ],
  }
})

const productCauseOption = computed(() => {
  const rows = deptData.value?.explorer?.defect_cause_breakdown || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    grid: { left: 42, right: 20, top: 28, bottom: 26, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.defect_cause), axisLabel: { color: '#475569', fontSize: 10, rotate: 18, interval: 0 } },
    yAxis: { type: 'value', name: 'Releases', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [{ name: 'Releases', type: 'bar', data: rows.map((r: any) => r.release_count), itemStyle: { color: '#4f46e5', borderRadius: [3, 3, 0, 0] } }],
  }
})

const itTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 52, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'P95 ms', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'SLA Breach %', min: 0, max: 100, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'API P95 Latency (ms)', type: 'bar', data: rows.map((r: any) => r.avg_p95_ms), itemStyle: { color: '#0f172a', borderRadius: [2, 2, 0, 0] } },
      { name: 'SLA Breach %', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => Number((r.sla_breach_rate * 100).toFixed(1))), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})

const itTypeOption = computed(() => {
  const rows = deptData.value?.explorer?.incident_type_breakdown || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    grid: { left: 42, right: 20, top: 28, bottom: 26, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.incident_type), axisLabel: { color: '#475569', fontSize: 10, rotate: 18, interval: 0 } },
    yAxis: { type: 'value', name: 'Incidents', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [{ name: 'Incidents', type: 'bar', data: rows.map((r: any) => r.incident_count), itemStyle: { color: '#0f172a', borderRadius: [3, 3, 0, 0] } }],
  }
})

const procTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 52, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Lead Days', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'Cost Var %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Avg Lead Days', type: 'bar', data: rows.map((r: any) => r.avg_lead_days), itemStyle: { color: '#4f46e5', borderRadius: [2, 2, 0, 0] } },
      { name: 'Unit Cost Var %', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => r.cost_var_pct), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})

const procDelayOption = computed(() => {
  const rows = deptData.value?.explorer?.delay_cause_breakdown || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    grid: { left: 56, right: 20, top: 28, bottom: 26, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.delay_cause), axisLabel: { color: '#475569', fontSize: 10, rotate: 18, interval: 0 } },
    yAxis: { type: 'value', name: 'POs', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [{ name: 'Delayed POs', type: 'bar', data: rows.map((r: any) => r.po_count), itemStyle: { color: '#e11d48', borderRadius: [3, 3, 0, 0] } }],
  }
})

const legalTrendOption = computed(() => {
  const rows = deptData.value?.explorer?.monthly_trend || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 52, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Med Days', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'SLA Breach %', min: 0, max: 100, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Median Redline Days', type: 'bar', data: rows.map((r: any) => r.med_redline_days), itemStyle: { color: '#0f172a', borderRadius: [2, 2, 0, 0] } },
      { name: 'SLA Breach %', type: 'line', yAxisIndex: 1, smooth: true, data: rows.map((r: any) => Number((r.sla_breach_rate * 100).toFixed(1))), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})

const legalBlockerOption = computed(() => {
  const rows = deptData.value?.explorer?.blocker_type_breakdown || []
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    grid: { left: 56, right: 20, top: 28, bottom: 26, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.blocker_type), axisLabel: { color: '#475569', fontSize: 10, rotate: 18, interval: 0 } },
    yAxis: { type: 'value', name: 'Contracts', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [{ name: 'Blocked Contracts', type: 'bar', data: rows.map((r: any) => r.contract_count), itemStyle: { color: '#d97706', borderRadius: [3, 3, 0, 0] } }],
  }
})

const cohortChartOption = computed(() => {
  const ct = deptData.value?.cohort_traces
  if (!ct) return {}
  if (activeTab.value === 'support') {
    const rows = ct.subscription_cohort_timeline || []
    return {
      tooltip: { ...darkTooltip, trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
      grid: { left: 20, right: 32, top: 44, bottom: 16, containLabel: true },
      xAxis: { type: 'category', data: rows.map((r: any) => r.cohort_month), axisLabel: { color: '#64748b', fontSize: 10 } },
      yAxis: [
        { type: 'value', name: 'Rate (%)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, min: 0, max: 100, axisLabel: { color: '#64748b', fontSize: 10 } },
        { type: 'value', name: 'Churned MRR (BHD)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
      ],
      series: [
        { name: 'Onboarding SLA Breach %', type: 'bar', data: rows.map((r: any) => r.onboarding_sla_breach_rate !== null ? Number((r.onboarding_sla_breach_rate * 100).toFixed(1)) : 0), itemStyle: { color: '#cbd5e1', borderRadius: [2, 2, 0, 0] } },
        { name: 'Early 90d Churn %', type: 'line', data: rows.map((r: any) => r.early_90d_churn_rate !== null ? Number((r.early_90d_churn_rate * 100).toFixed(1)) : 0), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
        { name: 'Churned MRR (BHD)', type: 'line', yAxisIndex: 1, data: rows.map((r: any) => r.attributed_mrr_churn_bhd), lineStyle: { color: '#0f172a', width: 2 }, itemStyle: { color: '#0f172a' } },
      ],
    }
  }
  const rows = (ct.flagged_campaign_cohorts && ct.flagged_campaign_cohorts.length)
    ? ct.flagged_campaign_cohorts
    : (ct.acquisition_cohort_timeline || [])
  return {
    tooltip: { ...darkTooltip, trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 11, color: '#475569' } },
    grid: { left: 20, right: 32, top: 44, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.cohort_month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      { type: 'value', name: 'Pipeline / Won ARR (BHD)', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
      { type: 'value', name: 'MQL→SQL %', nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' }, min: 0, max: 100, axisLabel: { color: '#64748b', fontSize: 10 }, splitLine: { show: false } },
    ],
    series: [
      { name: 'Pipeline ACV (BHD)', type: 'bar', data: rows.map((r: any) => r.pipeline_acv_bhd), itemStyle: { color: '#94a3b8', borderRadius: [2, 2, 0, 0] } },
      { name: 'Won ACV (BHD)', type: 'bar', data: rows.map((r: any) => r.won_acv_bhd), itemStyle: { color: '#0f172a', borderRadius: [2, 2, 0, 0] } },
      { name: 'MQL→SQL %', type: 'line', yAxisIndex: 1, data: rows.map((r: any) => r.mql_to_sql_rate !== null ? Number((r.mql_to_sql_rate * 100).toFixed(1)) : 0), lineStyle: { color: '#e11d48', width: 2 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})
</script>
