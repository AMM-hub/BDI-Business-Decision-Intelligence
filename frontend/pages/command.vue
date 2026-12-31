<template>
  <div class="space-y-6">
    <!-- Obsidian Header Banner -->
    <section class="relative overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-br from-[#0B1120] via-slate-900 to-indigo-950 p-6 text-white shadow-[0_14px_40px_-14px_rgba(15,23,42,0.5)]">
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span class="rounded-full border border-indigo-400/40 bg-indigo-500/20 px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wide text-indigo-200">
            Executive Command Center · Demo Role: {{ activeRole }}
          </span>
          <h1 class="mt-2 text-2xl font-semibold tracking-tight text-white">
            Closed-Loop Actions, What-If Simulator, Data Ingestion &amp; Governance
          </h1>
          <p class="mt-1 text-xs text-slate-300">
            Active Scenario: <code class="text-indigo-200">{{ selectedScenarioId }}</code> · All calculations run deterministically against PostgreSQL 16 (zero AI arithmetic). · <span class="text-amber-200">Demo role switcher (<code>X-BDI-Role</code> header) — not user login or authentication.</span>
          </p>
        </div>
        <div class="flex flex-wrap gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/80 p-1">
          <button
            v-for="tab in tabs"
            :key="tab.id"
            type="button"
            class="rounded-lg px-3 py-1.5 text-xs font-semibold transition"
            :class="activeTab === tab.id ? 'bg-white text-slate-950 shadow-sm' : 'text-slate-300 hover:bg-slate-800 hover:text-white'"
            @click="activeTab = tab.id"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>
    </section>

    <div v-if="notice" class="flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-xs"
      :class="notice.tone === 'success' ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : notice.tone === 'warning' ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-rose-200 bg-rose-50 text-rose-800'">
      <span>{{ notice.message }}</span>
      <button type="button" class="font-semibold underline" @click="notice = null">Dismiss</button>
    </div>

    <!-- TAB 5: Budget vs. Actuals, 90-Day Lag Risk Forecast & Board Deck -->
    <template v-else-if="activeTab === 'planning'">
      <section v-if="planning" class="space-y-5">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">
              Synthetic Board Plan Variance &amp; 90-Day Lag Risk Forecast ({{ selectedScenarioId }})
            </h2>
            <p class="text-xs text-slate-500">
              Analysis Window: <code>{{ planning.budget_vs_actuals.analysis_window }}</code> · Anchor Ending MRR: <strong>{{ formatBhd(planning.risk_forecast_90d.anchor_ending_mrr_bhd) }}</strong>
              · <span class="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">{{ planning.budget_vs_actuals.plan_source_label || 'Synthetic Board Plan (Seeded 202501)' }}</span>
            </p>
          </div>
          <button
            type="button"
            :disabled="exportingDeck"
            class="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-60"
            @click="handleDownloadDeck"
          >
            {{ exportingDeck ? 'Generating 6-Slide Deck…' : 'Download 6-Slide Board Deck (.pptx)' }}
          </button>
        </div>

        <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Net MRR vs. Synthetic Plan</p>
            <p class="mt-1.5 font-mono text-2xl font-bold tabular-nums" :class="planning.budget_vs_actuals.total_net_mrr_variance_bhd < 0 ? 'text-rose-700' : 'text-emerald-700'">
              {{ planning.budget_vs_actuals.total_net_mrr_variance_bhd >= 0 ? '+' : '' }}{{ formatBhd(planning.budget_vs_actuals.total_net_mrr_variance_bhd) }}
            </p>
            <p class="mt-0.5 text-[11px] text-slate-500 uppercase">{{ planning.budget_vs_actuals.board_budget_status.replace('_', ' ') }}</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">90d No-Action MRR Risk</p>
            <p class="mt-1.5 font-mono text-2xl font-bold tabular-nums" :class="planning.risk_forecast_90d.cumulative_90d_mrr_at_risk_bhd > 0 ? 'text-rose-700' : 'text-emerald-700'">
              {{ formatBhd(planning.risk_forecast_90d.cumulative_90d_mrr_at_risk_bhd) }}
            </p>
            <p class="mt-0.5 text-[11px] text-slate-500">Annualized: {{ formatBhd(planning.risk_forecast_90d.annualized_runrate_at_risk_bhd) }}</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">90d Gross Profit Risk</p>
            <p class="mt-1.5 font-mono text-2xl font-bold text-slate-900 tabular-nums">
              {{ formatBhd(planning.risk_forecast_90d.cumulative_90d_gp_at_risk_bhd) }}
            </p>
            <p class="mt-0.5 text-[11px] text-slate-500">At {{ planning.gross_margin_assumption }} gross margin</p>
          </div>
          <div class="bdi-card p-4">
            <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Value Protected (90d)</p>
            <p class="mt-1.5 font-mono text-2xl font-bold text-indigo-700 tabular-nums">
              {{ formatBhd(planning.risk_forecast_90d.remediation_value_saved_90d_bhd) }}
            </p>
            <p class="mt-0.5 text-[11px] text-slate-500">Staged recovery 25→65→85%</p>
          </div>
        </div>

        <div class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h3 class="mb-2 text-sm font-semibold text-slate-900">24-Month New Business MRR: Actual vs. Synthetic Board Plan</h3>
            <EChartBox :option="bvaChartOption" :height="280" />
          </div>
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h3 class="mb-2 text-sm font-semibold text-slate-900">90-Day Lag Risk Forecast (T+30d / T+60d / T+90d)</h3>
            <EChartBox :option="forecastChartOption" :height="280" />
          </div>
        </div>

        <div class="rounded-xl border border-slate-200 bg-white p-5">
          <h3 class="mb-3 text-sm font-semibold text-slate-900">Analysis Window Budget vs. Actuals Scorecard</h3>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-3 py-2">Executive KPI</th>
                  <th class="px-3 py-2">Dept</th>
                  <th class="px-3 py-2 text-right">Actual</th>
                  <th class="px-3 py-2 text-right">Synthetic Plan</th>
                  <th class="px-3 py-2 text-right">Variance</th>
                  <th class="px-3 py-2 text-right">Attainment</th>
                  <th class="px-3 py-2 text-center">Status</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr v-for="item in planning.budget_vs_actuals.window_scorecard" :key="item.kpi_id">
                  <td class="px-3 py-2 font-semibold text-slate-900">{{ item.label }}</td>
                  <td class="px-3 py-2 font-mono text-[10.5px] uppercase text-slate-500">{{ item.department_id }}</td>
                  <td class="px-3 py-2 text-right font-mono font-semibold">{{ fmtPlanVal(item.actual, item.unit) }}</td>
                  <td class="px-3 py-2 text-right font-mono text-slate-500">{{ fmtPlanVal(item.budget, item.unit) }}</td>
                  <td class="px-3 py-2 text-right font-mono font-semibold">{{ item.variance >= 0 ? '+' : '' }}{{ item.unit === 'BHD' ? formatBhd(item.variance) : `${item.variance}${item.unit}` }}</td>
                  <td class="px-3 py-2 text-right font-mono">{{ item.attainment_pct }}%</td>
                  <td class="px-3 py-2 text-center">
                    <span
                      class="rounded border px-2 py-0.5 font-mono text-[10px] font-bold uppercase"
                      :class="item.status === 'on_plan'
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                        : item.status === 'watch'
                          ? 'border-amber-200 bg-amber-50 text-amber-800'
                          : 'border-rose-200 bg-rose-50 text-rose-800'"
                    >
                      {{ item.status.replace('_', ' ') }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="grid gap-4 lg:grid-cols-2">
          <div class="rounded-xl border border-slate-200 bg-white p-5">
            <h3 class="mb-2 text-sm font-semibold text-slate-900">Active Risk Drivers (Lag-Weighted)</h3>
            <div v-if="!planning.risk_forecast_90d.active_risk_drivers.length" class="py-4 text-xs text-emerald-700 font-medium">
              Zero active causal risk drivers — seasonality/YoY baseline cleared all registered departments.
            </div>
            <ul v-else class="space-y-2 text-xs">
              <li v-for="drv in planning.risk_forecast_90d.active_risk_drivers" :key="drv.department_id" class="rounded-lg border border-rose-200 bg-rose-50/50 p-3">
                <div class="flex justify-between font-semibold text-slate-900">
                  <span>{{ drv.label }}</span>
                  <span class="font-mono text-rose-700">{{ formatBhd(drv.monthly_mrr_drag_bhd) }}/mo</span>
                </div>
                <p class="mt-1 font-mono text-[11px] text-slate-600">
                  T+30d: {{ formatBhd(drv.t30_drag_bhd) }} · T+60d: {{ formatBhd(drv.t60_drag_bhd) }} · T+90d: {{ formatBhd(drv.t90_drag_bhd) }}
                </p>
              </li>
            </ul>
          </div>

          <div class="rounded-xl border border-slate-200 bg-slate-50 p-5">
            <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-600">Forecast Methodology &amp; Disclosures</h3>
            <ul class="list-disc space-y-1.5 pl-5 text-xs text-slate-600">
              <li v-for="(note, i) in planning.risk_forecast_90d.methodology_notes" :key="i">{{ note }}</li>
            </ul>
          </div>
        </div>

        <div class="rounded-xl border border-slate-200 bg-white p-5">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-semibold text-slate-900">2026 Synthetic Board Plan Editor (Demo Header: CEO / CFO Only)</h3>
              <p class="text-xs text-slate-500">Independent seeded plan (seed=202501); manual saves set <code>plan_origin='manual_edit'</code> in PostgreSQL <code>operating_budgets</code> and append to <code>audit_log</code>.</p>
            </div>
          </div>
          <div class="overflow-x-auto">
            <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-2.5 py-2">Month</th>
                  <th class="px-2.5 py-2 text-right">Target New MRR (BHD)</th>
                  <th class="px-2.5 py-2 text-right">Target GM (%)</th>
                  <th class="px-2.5 py-2 text-right">Target DSO (d)</th>
                  <th class="px-2.5 py-2 text-right">Updated By</th>
                  <th class="px-2.5 py-2 text-right">Save</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr v-for="row in budgets2026" :key="row.budget_month">
                  <td class="px-2.5 py-1.5 font-mono font-semibold">{{ row.budget_month.slice(0, 7) }}</td>
                  <td class="px-2.5 py-1.5 text-right">
                    <input v-model.number="row.target_new_business_mrr_bhd" type="number" step="100" class="w-28 rounded border border-slate-300 px-2 py-1 text-right font-mono text-[11px]">
                  </td>
                  <td class="px-2.5 py-1.5 text-right">
                    <input v-model.number="row.target_gross_margin_pct" type="number" step="0.5" class="w-20 rounded border border-slate-300 px-2 py-1 text-right font-mono text-[11px]">
                  </td>
                  <td class="px-2.5 py-1.5 text-right">
                    <input v-model.number="row.target_dso_days" type="number" step="1" class="w-20 rounded border border-slate-300 px-2 py-1 text-right font-mono text-[11px]">
                  </td>
                  <td class="px-2.5 py-1.5 text-right font-mono text-[10.5px] text-slate-500">{{ row.updated_by_role }}</td>
                  <td class="px-2.5 py-1.5 text-right">
                    <button type="button" class="rounded border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-semibold text-indigo-800 hover:bg-indigo-100" @click="handleSaveBudget(row)">
                      Save
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
      <div v-else class="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
        Loading Budget vs. Actuals &amp; 90-Day Forecast from PostgreSQL…
      </div>
    </template>

    <!-- TAB 1: Action Tracker & Post-Incident SQL Verification -->
    <template v-else-if="activeTab === 'actions'">
      <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div class="bdi-card p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Total Actions</p>
          <p class="mt-1.5 font-mono text-2xl font-bold text-slate-900 tabular-nums">{{ actions.length }}</p>
        </div>
        <div class="bdi-card p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Open / In Progress</p>
          <p class="mt-1.5 font-mono text-2xl font-bold text-amber-700 tabular-nums">{{ actions.filter(a => a.status === 'open' || a.status === 'in_progress').length }}</p>
        </div>
        <div class="bdi-card p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Verified in SQL</p>
          <p class="mt-1.5 font-mono text-2xl font-bold text-emerald-700 tabular-nums">{{ actions.filter(a => a.verification_status === 'recovered').length }}</p>
        </div>
        <div class="bdi-card p-4">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Est. Impact Tracked</p>
          <p class="mt-1.5 font-mono text-2xl font-bold text-indigo-700 tabular-nums">{{ formatBhd(totalActionImpact) }}</p>
        </div>
      </section>

      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-slate-900">PostgreSQL Action Tracker &amp; T+60d SQL Verification</h2>
          <button
            type="button"
            class="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            @click="showNewActionForm = !showNewActionForm"
          >
            {{ showNewActionForm ? 'Close Form' : '+ New Action' }}
          </button>
        </div>

        <form v-if="showNewActionForm" class="mb-5 grid gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-3" @submit.prevent="handleCreateAction">
          <input v-model="newAction.title" required placeholder="Action title" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
          <select v-model="newAction.owner_dept" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
            <option v-for="d in departments" :key="d.department_id" :value="d.department_id">{{ d.display_name }}</option>
          </select>
          <input v-model="newAction.target_entity" placeholder="Target entity (e.g. CAM-02)" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
          <select v-model="newAction.target_metric_id" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
            <option value="mql_to_sql_rate">mql_to_sql_rate</option>
            <option value="median_first_response_hours">median_first_response_hours</option>
            <option value="proposal_to_win_rate">proposal_to_win_rate</option>
            <option value="onboarding_sla_breach_rate">onboarding_sla_breach_rate</option>
            <option value="gross_margin_pct">gross_margin_pct</option>
            <option value="dso_days">dso_days</option>
            <option value="on_time_delivery_rate">on_time_delivery_rate</option>
            <option value="workload_to_capacity_ratio">workload_to_capacity_ratio</option>
          </select>
          <input v-model.number="newAction.baseline_metric_value" type="number" step="0.01" placeholder="Baseline metric value" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
          <input v-model.number="newAction.target_metric_value" type="number" step="0.01" placeholder="Target metric value" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
          <input v-model.number="newAction.estimated_impact_bhd" type="number" step="100" placeholder="Estimated BHD impact" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
          <input v-model="newAction.description" placeholder="Action description" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs sm:col-span-2">
          <button type="submit" class="rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700">Save to PostgreSQL</button>
        </form>

        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
            <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
              <tr>
                <th class="px-2.5 py-2">ID / Case</th>
                <th class="px-2.5 py-2">Title &amp; Target</th>
                <th class="px-2.5 py-2">Dept</th>
                <th class="px-2.5 py-2">Status</th>
                <th class="px-2.5 py-2 text-right">Est. BHD</th>
                <th class="px-2.5 py-2">KPI Verification</th>
                <th class="px-2.5 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              <tr v-for="act in actions" :key="act.action_id" class="hover:bg-slate-50/70">
                <td class="px-2.5 py-2.5 font-mono text-[11px]">
                  <div class="font-bold text-slate-900">{{ act.action_id }}</div>
                  <div class="text-slate-500">{{ act.scenario_id }}</div>
                </td>
                <td class="max-w-xs px-2.5 py-2.5">
                  <div class="font-semibold text-slate-900">{{ act.title }}</div>
                  <div class="text-[11px] text-slate-500">{{ act.target_entity }} · KPI: <code>{{ act.target_metric_id }}</code></div>
                  <div v-if="act.verification_note" class="mt-1 rounded bg-slate-50 px-2 py-1 text-[10.5px] text-slate-600">
                    {{ act.verification_note }}
                  </div>
                </td>
                <td class="px-2.5 py-2.5 uppercase text-[10px] font-semibold text-slate-600">{{ act.owner_dept }}</td>
                <td class="px-2.5 py-2.5">
                  <select
                    :value="act.status"
                    class="rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold"
                    @change="handleUpdateStatus(act, ($event.target as HTMLSelectElement).value)"
                  >
                    <option value="open">open</option>
                    <option value="in_progress">in_progress</option>
                    <option value="implemented">implemented</option>
                    <option value="verified">verified</option>
                    <option value="closed">closed</option>
                  </select>
                </td>
                <td class="px-2.5 py-2.5 text-right font-semibold text-slate-900">{{ formatBhd(act.estimated_impact_bhd) }}</td>
                <td class="px-2.5 py-2.5">
                  <span
                    class="rounded border px-2 py-0.5 font-mono text-[10px] font-bold uppercase"
                    :class="act.verification_status === 'recovered'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : act.verification_status === 'on_track'
                        ? 'border-amber-200 bg-amber-50 text-amber-800'
                        : act.verification_status === 'not_recovered'
                          ? 'border-rose-200 bg-rose-50 text-rose-800'
                          : 'border-slate-200 bg-slate-50 text-slate-600'"
                  >
                    {{ act.verification_status }}
                  </span>
                  <div v-if="act.verified_metric_value !== null && act.verified_metric_value !== undefined" class="mt-0.5 font-mono text-[10px] text-slate-500">
                    {{ act.baseline_metric_value }} → {{ act.verified_metric_value }}
                  </div>
                </td>
                <td class="px-2.5 py-2.5 text-right">
                  <button
                    type="button"
                    class="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-semibold text-indigo-800 hover:bg-indigo-100"
                    @click="handleVerifyAction(act)"
                  >
                    Verify in SQL
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <!-- TAB 2: Deterministic What-If Financial Simulator -->
    <template v-else-if="activeTab === 'simulator'">
      <section class="grid gap-4 lg:grid-cols-3">
        <div class="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
          <div>
            <label class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Simulation Model</label>
            <select v-model="simType" class="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold">
              <option value="pricing_discount">Pricing Discount vs. Gross Margin</option>
              <option value="headcount_capacity">Headcount &amp; Desk Capacity ROI</option>
              <option value="marketing_reallocation">Marketing Budget Reallocation</option>
              <option value="working_capital_ops">DSO &amp; Fulfillment Cash/Churn Impact</option>
            </select>
          </div>

          <div v-if="simType === 'pricing_discount'" class="space-y-3 text-xs">
            <label class="block">
              <span class="flex justify-between"><span>Extra Discount (%)</span><strong class="font-mono">+{{ simParams.discount_pct }}%</strong></span>
              <input v-model.number="simParams.discount_pct" type="range" min="0" max="25" step="1" class="mt-1 w-full">
            </label>
            <label class="block">
              <span class="flex justify-between"><span>Expected Win-Rate Lift (pp)</span><strong class="font-mono">+{{ simParams.win_rate_lift_pp }}pp</strong></span>
              <input v-model.number="simParams.win_rate_lift_pp" type="range" min="0" max="20" step="1" class="mt-1 w-full">
            </label>
          </div>
          <div v-else-if="simType === 'headcount_capacity'" class="space-y-3 text-xs">
            <label class="block">
              <span class="flex justify-between"><span>Added FTEs</span><strong class="font-mono">{{ simParams.added_ftes }}</strong></span>
              <input v-model.number="simParams.added_ftes" type="range" min="1" max="6" step="1" class="mt-1 w-full">
            </label>
            <label class="block">
              <span class="flex justify-between"><span>Monthly Cost / FTE (BHD)</span><strong class="font-mono">{{ simParams.monthly_cost_bhd }}</strong></span>
              <input v-model.number="simParams.monthly_cost_bhd" type="range" min="800" max="3500" step="100" class="mt-1 w-full">
            </label>
            <label class="block">
              <span class="flex justify-between"><span>Ramp Time (Months)</span><strong class="font-mono">{{ simParams.ramp_months }}</strong></span>
              <input v-model.number="simParams.ramp_months" type="range" min="1" max="6" step="0.5" class="mt-1 w-full">
            </label>
          </div>
          <div v-else-if="simType === 'marketing_reallocation'" class="space-y-3 text-xs">
            <label class="block">
              <span class="flex justify-between"><span>Budget Shift from Low-SQL (%)</span><strong class="font-mono">{{ simParams.shift_pct }}%</strong></span>
              <input v-model.number="simParams.shift_pct" type="range" min="10" max="75" step="5" class="mt-1 w-full">
            </label>
          </div>
          <div v-else class="space-y-3 text-xs">
            <label class="block">
              <span class="flex justify-between"><span>DSO Reduction (Days)</span><strong class="font-mono">-{{ simParams.dso_reduction_days }}d</strong></span>
              <input v-model.number="simParams.dso_reduction_days" type="range" min="5" max="45" step="5" class="mt-1 w-full">
            </label>
            <label class="block">
              <span class="flex justify-between"><span>Delivery Delay Reduction (%)</span><strong class="font-mono">-{{ simParams.delay_reduction_pct }}%</strong></span>
              <input v-model.number="simParams.delay_reduction_pct" type="range" min="10" max="85" step="5" class="mt-1 w-full">
            </label>
          </div>

          <button type="button" class="w-full rounded-lg bg-slate-900 py-2 text-xs font-semibold text-white hover:bg-indigo-700" @click="handleRunSimulation">
            Run Deterministic SQL Simulation ({{ selectedScenarioId }})
          </button>
        </div>

        <div class="space-y-4 rounded-xl border border-slate-200 bg-white p-5 lg:col-span-2">
          <div v-if="!simResult" class="py-12 text-center text-xs text-slate-500">
            Select a model and click Run to compute exact BHD sensitivity anchored to PostgreSQL.
          </div>
          <template v-else>
            <EChartBox :option="simChartOption" :height="280" />
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <p class="font-semibold text-slate-700">Baseline Metrics</p>
                <dl class="mt-2 space-y-1 font-mono text-[11px]">
                  <div v-for="(v, k) in simResult.baseline_metrics" :key="k" class="flex justify-between">
                    <dt class="text-slate-500">{{ k }}</dt><dd class="font-semibold text-slate-900">{{ v }}</dd>
                  </div>
                </dl>
              </div>
              <div class="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3 text-xs">
                <p class="font-semibold text-indigo-900">Simulated Projection</p>
                <dl class="mt-2 space-y-1 font-mono text-[11px]">
                  <div v-for="(v, k) in simResult.simulated_metrics" :key="k" class="flex justify-between">
                    <dt class="text-indigo-700">{{ k }}</dt><dd class="font-bold text-indigo-950">{{ v }}</dd>
                  </div>
                </dl>
              </div>
            </div>
            <div v-if="simResult.assumptions?.length" class="rounded-lg border border-amber-200 bg-amber-50/50 p-3">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-amber-900">Assumed Multipliers &amp; Model Constants</p>
              <table class="mt-2 min-w-full divide-y divide-amber-200/70 text-[11px]">
                <thead class="text-left text-[10px] font-semibold uppercase text-amber-800">
                  <tr>
                    <th class="py-1 pr-3">Parameter / Constant</th>
                    <th class="py-1 pr-3 font-mono">Value</th>
                    <th class="py-1">Source / Basis</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-amber-100">
                  <tr v-for="(a, i) in simResult.assumptions" :key="i">
                    <td class="py-1 pr-3 font-medium text-slate-900">{{ a.name }}</td>
                    <td class="py-1 pr-3 font-mono text-amber-950">{{ a.value }}</td>
                    <td class="py-1 text-slate-600">{{ a.source }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <ul class="list-disc space-y-1 pl-5 text-[11px] text-slate-600">
              <li v-for="(f, i) in simResult.formula_disclosures" :key="i">{{ f }}</li>
            </ul>
          </template>
        </div>
      </section>
    </template>

    <!-- TAB 3: Self-Service CSV Data Upload -->
    <template v-else-if="activeTab === 'upload'">
      <section class="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">Self-Service CSV Validation &amp; Workspace Ingestion</h2>
            <p class="text-xs text-slate-500">Upload finance, operations, HR desk, or CRM exports into an isolated LIVE_* PostgreSQL workspace.</p>
          </div>
          <button type="button" class="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50" @click="handleLoadTemplate">
            Load Sample CSV Template
          </button>
        </div>

        <div class="grid gap-3 sm:grid-cols-3">
          <div>
            <label class="text-[11px] font-semibold uppercase text-slate-500">Target Table</label>
            <select v-model="uploadTable" class="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs">
              <option v-for="t in uploadTables" :key="t.table" :value="t.table">{{ t.table }}</option>
            </select>
          </div>
          <div>
            <label class="text-[11px] font-semibold uppercase text-slate-500">Workspace ID</label>
            <input v-model="uploadWorkspaceId" placeholder="LIVE_Q2_OPS" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs uppercase">
          </div>
          <div>
            <label class="text-[11px] font-semibold uppercase text-slate-500">Workspace Display Name</label>
            <input v-model="uploadWorkspaceName" placeholder="Live Q2 Operations Audit" class="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs">
          </div>
        </div>

        <div>
          <label class="text-[11px] font-semibold uppercase text-slate-500">CSV Content (or pick a .csv file)</label>
          <input type="file" accept=".csv,text/csv" class="mt-1 block text-xs" @change="handleCsvFilePick">
          <textarea v-model="uploadCsvText" rows="7" placeholder="Paste CSV header and rows here..." class="mt-2 w-full rounded-lg border border-slate-300 p-3 font-mono text-[11px]" />
        </div>

        <div class="flex flex-wrap gap-2">
          <button type="button" class="rounded-lg border border-slate-900 bg-white px-4 py-2 text-xs font-semibold text-slate-900 hover:bg-slate-50" @click="handleValidateCsv">
            Validate CSV
          </button>
          <button type="button" class="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700" @click="handleIngestCsv">
            Ingest into PostgreSQL
          </button>
        </div>

        <div v-if="uploadValidation" class="rounded-lg border p-3 text-xs" :class="uploadValidation.valid ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-rose-200 bg-rose-50 text-rose-800'">
          <p class="font-semibold">{{ uploadValidation.valid ? `Valid CSV (${uploadValidation.row_count} rows detected)` : 'Validation Failed' }}</p>
          <ul v-if="uploadValidation.errors?.length" class="mt-1 list-disc pl-5">
            <li v-for="(err, i) in uploadValidation.errors" :key="i">{{ err }}</li>
          </ul>
          <ul v-if="uploadValidation.warnings?.length" class="mt-1 list-disc pl-5 text-amber-800">
            <li v-for="(w, i) in uploadValidation.warnings" :key="i">{{ w }}</li>
          </ul>
        </div>
      </section>
    </template>

    <!-- TAB 4: Alerts, RBAC Governance & Audit Log -->
    <template v-else-if="activeTab === 'governance'">
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">Proactive Alert Rules (RBAC: CEO / CFO Editable)</h2>
            <p class="text-xs text-slate-500">Seasonality guard suppresses alert fatigue automatically when YoY baseline clears the scenario (e.g., S6).</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button
              type="button"
              :disabled="runningDigest"
              class="rounded-lg border border-indigo-600 bg-indigo-50 px-3.5 py-1.5 text-xs font-semibold text-indigo-900 hover:bg-indigo-100 disabled:opacity-60"
              @click="handleRunDigest"
            >
              {{ runningDigest ? 'Running Digest…' : 'Run 12-Scenario Executive Digest' }}
            </button>
            <button type="button" class="rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700" @click="handleScanAlerts">
              Scan {{ selectedScenarioId }} Now
            </button>
          </div>
        </div>
        <div v-if="digestResult" class="mb-4 rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 text-xs">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="font-semibold text-indigo-950">
              Executive Digest Complete — Scanned {{ digestResult.scenarios_scanned }} scenarios ·
              {{ digestResult.incidents_detected }} incidents ·
              {{ digestResult.seasonality_suppressed }} suppressed (S6 guard) ·
              {{ digestResult.total_alerts_triggered }} alerts triggered
            </div>
            <span class="rounded border border-indigo-200 bg-white px-2 py-0.5 font-mono text-[10px] font-semibold uppercase text-indigo-700">
              {{ digestResult.webhooks_enabled ? 'Live Webhooks ON' : 'Preview Mode' }}
            </span>
          </div>
          <pre class="mt-2 max-h-48 overflow-auto rounded-lg border border-indigo-100 bg-white p-3 font-mono text-[10.5px] text-slate-800">{{ digestResult.markdown_digest }}</pre>
        </div>
        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-xs tabular-nums">
            <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
              <tr>
                <th class="px-3 py-2">Rule</th>
                <th class="px-3 py-2">Dept / Metric</th>
                <th class="px-3 py-2">Threshold</th>
                <th class="px-3 py-2">Channel</th>
                <th class="px-3 py-2">Enabled</th>
                <th class="px-3 py-2 text-right">Governance</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              <tr v-for="r in alertRules" :key="r.rule_id">
                <td class="px-3 py-2 font-semibold text-slate-900">{{ r.name }} <code class="block text-[10px] text-slate-500">{{ r.rule_id }}</code></td>
                <td class="px-3 py-2 font-mono text-[11px]">{{ r.department_id }} · {{ r.metric_id }}</td>
                <td class="px-3 py-2 font-mono">{{ r.operator }} {{ r.threshold_value }}</td>
                <td class="px-3 py-2 uppercase text-[10px] font-semibold">{{ r.channel }} → {{ r.recipient_role }}</td>
                <td class="px-3 py-2">{{ r.enabled ? 'ON' : 'OFF' }}</td>
                <td class="px-3 py-2 text-right">
                  <button type="button" class="rounded border border-slate-300 px-2.5 py-1 text-[11px] font-semibold hover:bg-slate-50" @click="handleToggleRule(r)">
                    {{ r.enabled ? 'Disable' : 'Enable' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="grid gap-4 lg:grid-cols-2">
        <div class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Triggered Alert Events (Teams / Slack / Email)</h2>
          <div v-if="!alertEvents.length" class="py-6 text-xs text-slate-500">No alert events recorded yet. Click "Scan {{ selectedScenarioId }} Now".</div>
          <div v-else class="space-y-2.5">
            <article v-for="ev in alertEvents" :key="ev.event_id" class="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
              <div class="flex items-center justify-between gap-2">
                <span class="font-mono font-bold text-slate-900">{{ ev.scenario_id }} · {{ ev.channel.toUpperCase() }} · {{ ev.severity.toUpperCase() }}</span>
                <div class="flex items-center gap-1.5">
                  <button
                    type="button"
                    class="rounded border border-indigo-300 bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-800 hover:bg-indigo-100"
                    @click="handleDispatchEvent(ev)"
                  >
                    Webhook Preview
                  </button>
                  <button v-if="!ev.acknowledged" type="button" class="rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-semibold" @click="handleAckEvent(ev)">
                    Acknowledge
                  </button>
                  <span v-else class="text-[10px] font-semibold text-emerald-700">ACK ✓</span>
                </div>
              </div>
              <p class="mt-1 text-slate-700">{{ ev.summary }}</p>
              <pre v-if="dispatchPreviews[ev.event_id]" class="mt-2 max-h-36 overflow-auto rounded border border-slate-200 bg-white p-2 font-mono text-[10px] text-slate-700">{{ JSON.stringify(dispatchPreviews[ev.event_id], null, 2) }}</pre>
            </article>
          </div>
        </div>

        <div class="rounded-xl border border-slate-200 bg-white p-5">
          <h2 class="mb-3 text-sm font-semibold text-slate-900">Append-Only Governance Audit Log (DB Trigger Enforced)</h2>
          <div class="max-h-96 overflow-y-auto">
            <table class="min-w-full divide-y divide-slate-200 text-[11px] tabular-nums">
              <thead class="bg-slate-50 text-left text-[10px] font-semibold uppercase text-slate-500">
                <tr>
                  <th class="px-2 py-1.5">Role</th>
                  <th class="px-2 py-1.5">Action</th>
                  <th class="px-2 py-1.5">Ref</th>
                  <th class="px-2 py-1.5">Time</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">
                <tr v-for="entry in auditEntries" :key="entry.audit_id">
                  <td class="px-2 py-1.5 font-mono font-semibold">{{ entry.actor_role }}</td>
                  <td class="px-2 py-1.5">{{ entry.action_type }}</td>
                  <td class="px-2 py-1.5 font-mono text-slate-600">{{ entry.scenario_id || '' }} {{ entry.resource_ref || '' }}</td>
                  <td class="px-2 py-1.5 font-mono text-slate-500">{{ String(entry.created_at).slice(11, 19) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
const {
  selectedScenarioId,
  activeRole,
  departments,
  reloadScenarios,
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
  formatBhd,
} = useBdiApi()

const route = useRoute()

const tabs = [
  { id: 'planning', label: 'Budget & 90d Forecast' },
  { id: 'actions', label: 'Action Tracker' },
  { id: 'simulator', label: 'What-If Simulator' },
  { id: 'upload', label: 'CSV Upload' },
  { id: 'governance', label: 'Alerts & Audit' },
]

const activeTab = ref(String(route.query.tab || 'planning'))
const notice = ref<{ tone: 'success' | 'warning' | 'error'; message: string } | null>(null)

// Planning state
const planning = ref<any>(null)
const budgets = ref<any[]>([])
const exportingDeck = ref(false)
const budgets2026 = computed(() => budgets.value.filter(b => String(b.budget_month).startsWith('2026-')))
const fmtPlanVal = (val: number, unit: string) => unit === 'BHD' ? formatBhd(val) : (unit === '%' ? `${val.toFixed(1)}%` : `${val.toFixed(1)}d`)

// Actions state
const actions = ref<any[]>([])
const showNewActionForm = ref(false)
const newAction = ref({
  title: '',
  owner_dept: 'finance',
  target_entity: 'AE Mid-Market',
  target_metric_id: 'gross_margin_pct',
  baseline_metric_value: 71.5,
  target_metric_value: 77.0,
  estimated_impact_bhd: 22000,
  description: '',
})
const totalActionImpact = computed(() => actions.value.reduce((acc, a) => acc + Number(a.estimated_impact_bhd || 0), 0))

// Simulator state
const simType = ref('pricing_discount')
const simParams = ref({
  discount_pct: 10,
  win_rate_lift_pp: 6,
  added_ftes: 2,
  monthly_cost_bhd: 1600,
  ramp_months: 3,
  shift_pct: 30,
  dso_reduction_days: 15,
  delay_reduction_pct: 50,
})
const simResult = ref<any>(null)

// Upload state
const uploadTables = ref<any[]>([])
const uploadTable = ref('finance_invoices')
const uploadWorkspaceId = ref('LIVE_Q2_OPS')
const uploadWorkspaceName = ref('Live Q2 Operations Audit')
const uploadCsvText = ref('')
const uploadValidation = ref<any>(null)

// Governance state
const alertRules = ref<any[]>([])
const alertEvents = ref<any[]>([])
const auditEntries = ref<any[]>([])
const runningDigest = ref(false)
const digestResult = ref<any>(null)
const dispatchPreviews = ref<Record<string, any>>({})

const loadAll = async () => {
  const [actRes, tblRes, ruleRes, evRes, audRes, planRes, budRes] = await Promise.all([
    fetchActions(),
    fetchUploadTables(),
    fetchAlertRules(),
    fetchAlertEvents(),
    fetchAuditLog(60),
    fetchScenarioPlanning(selectedScenarioId.value).catch(() => null),
    fetchOperatingBudgets().catch(() => ({ budgets: [] })),
  ])
  actions.value = actRes.actions || []
  uploadTables.value = tblRes.tables || []
  alertRules.value = ruleRes.rules || []
  alertEvents.value = evRes.events || []
  auditEntries.value = audRes.entries || []
  planning.value = planRes
  budgets.value = budRes.budgets || []
}

const bvaChartOption = computed(() => {
  const rows = planning.value?.budget_vs_actuals?.monthly_series || []
  return {
    tooltip: { trigger: 'axis', backgroundColor: '#0f172a', borderColor: '#1e293b', textStyle: { color: '#f8fafc', fontSize: 11 } },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 20, right: 20, top: 56, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: rows.map((r: any) => r.month), axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: { type: 'value', name: 'BHD', nameGap: 12, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      { name: 'Actual New MRR', type: 'bar', data: rows.map((r: any) => r.actual_new_business_mrr_bhd), itemStyle: { color: '#0f172a', borderRadius: [2, 2, 0, 0] } },
      { name: 'Board Plan New MRR', type: 'line', smooth: true, data: rows.map((r: any) => r.budget_new_business_mrr_bhd), lineStyle: { color: '#4f46e5', width: 2 }, itemStyle: { color: '#4f46e5' } },
    ],
  }
})

const forecastChartOption = computed(() => {
  const hz = planning.value?.risk_forecast_90d?.horizons || []
  return {
    tooltip: { trigger: 'axis', backgroundColor: '#0f172a', borderColor: '#1e293b', textStyle: { color: '#f8fafc', fontSize: 11 } },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 20, right: 20, top: 56, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: hz.map((h: any) => `${h.horizon} (${h.target_month})`), axisLabel: { color: '#475569', fontSize: 10 } },
    yAxis: { type: 'value', name: 'Ending MRR (BHD)', nameGap: 12, nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' }, scale: true, axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      { name: 'Board Plan', type: 'line', data: hz.map((h: any) => h.board_plan_mrr_bhd), lineStyle: { color: '#4f46e5', width: 2, type: 'dashed' }, itemStyle: { color: '#4f46e5' } },
      { name: 'With Remediation', type: 'line', data: hz.map((h: any) => h.with_remediation_mrr_bhd), lineStyle: { color: '#059669', width: 2.5 }, itemStyle: { color: '#059669' } },
      { name: 'No Action (Risk Path)', type: 'line', data: hz.map((h: any) => h.no_action_mrr_bhd), lineStyle: { color: '#e11d48', width: 2.5 }, itemStyle: { color: '#e11d48' } },
    ],
  }
})

const handleDownloadDeck = async () => {
  exportingDeck.value = true
  try {
    await downloadBoardDeckPptx(selectedScenarioId.value)
    notice.value = { tone: 'success', message: `Downloaded BDI_Board_Deck_${selectedScenarioId.value}.pptx (6 slides, PostgreSQL verified).` }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.message || 'Board deck export failed.' }
  } finally {
    exportingDeck.value = false
  }
}

const handleSaveBudget = async (row: any) => {
  try {
    await updateOperatingBudget(row.budget_month, {
      target_new_business_mrr_bhd: row.target_new_business_mrr_bhd,
      target_gross_margin_pct: row.target_gross_margin_pct,
      target_dso_days: row.target_dso_days,
    })
    notice.value = { tone: 'success', message: `Saved Board operating budget for ${row.budget_month.slice(0, 7)}.` }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Permission denied (requires CEO or CFO role).' }
  }
}

watch(selectedScenarioId, async () => {
  await loadAll()
  await handleRunSimulation()
})

const handleCreateAction = async () => {
  try {
    await createAction({ ...newAction.value, scenario_id: selectedScenarioId.value })
    showNewActionForm.value = false
    newAction.value.title = ''
    notice.value = { tone: 'success', message: 'Action saved to PostgreSQL.' }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Permission denied or invalid action.' }
  }
}

const handleUpdateStatus = async (act: any, status: string) => {
  try {
    await updateAction(act.action_id, { status })
    notice.value = { tone: 'success', message: `${act.action_id} updated to ${status}.` }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Role permission denied.' }
  }
}

const handleVerifyAction = async (act: any) => {
  try {
    const res: any = await verifyAction(act.action_id)
    notice.value = { tone: 'success', message: res.action.verification_note }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'warning', message: e?.data?.detail || e?.message || 'Unable to verify metric in post-window.' }
  }
}

const buildSimPayload = () => {
  const p = simParams.value
  if (simType.value === 'pricing_discount') {
    return { discount_pct: p.discount_pct, win_rate_lift_pp: p.win_rate_lift_pp }
  }
  if (simType.value === 'headcount_capacity') {
    return { added_ftes: p.added_ftes, monthly_cost_bhd: p.monthly_cost_bhd, ramp_months: p.ramp_months }
  }
  if (simType.value === 'marketing_reallocation') {
    return { shift_pct: p.shift_pct }
  }
  return { dso_reduction_days: p.dso_reduction_days, delay_reduction_pct: p.delay_reduction_pct }
}

const handleRunSimulation = async () => {
  try {
    simResult.value = await runSimulation(selectedScenarioId.value, simType.value, buildSimPayload())
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Simulation failed.' }
  }
}

const simChartOption = computed(() => {
  const cs = simResult.value?.chart_series
  if (!cs) return {}
  return {
    tooltip: { trigger: 'axis', backgroundColor: '#0f172a', borderColor: '#1e293b', textStyle: { color: '#f8fafc', fontSize: 11 } },
    legend: { top: 0, textStyle: { fontSize: 11 } },
    grid: { left: 20, right: 20, top: 38, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: cs.labels, axisLabel: { color: '#475569', fontSize: 11 } },
    yAxis: { type: 'value', name: 'BHD', axisLabel: { color: '#64748b', fontSize: 10 } },
    series: [
      { name: 'Baseline', type: 'bar', data: cs.baseline, itemStyle: { color: '#94a3b8', borderRadius: [3, 3, 0, 0] } },
      { name: 'Simulated', type: 'bar', data: cs.simulated, itemStyle: { color: '#4f46e5', borderRadius: [3, 3, 0, 0] } },
    ],
  }
})

const handleLoadTemplate = async () => {
  uploadCsvText.value = await fetchUploadTemplate(uploadTable.value)
  uploadValidation.value = null
}

const handleCsvFilePick = async (event: Event) => {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) uploadCsvText.value = await file.text()
}

const handleValidateCsv = async () => {
  uploadValidation.value = await validateCsvUpload({
    table: uploadTable.value,
    csv_text: uploadCsvText.value,
    workspace_id: uploadWorkspaceId.value,
  })
}

const handleIngestCsv = async () => {
  try {
    const res: any = await ingestCsvUpload({
      table: uploadTable.value,
      csv_text: uploadCsvText.value,
      workspace_id: uploadWorkspaceId.value,
      workspace_name: uploadWorkspaceName.value,
    })
    await reloadScenarios()
    selectedScenarioId.value = res.scenario_id
    notice.value = { tone: 'success', message: `Loaded ${res.rows_loaded} rows into PostgreSQL workspace ${res.scenario_id}.${res.table}.` }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'CSV ingestion failed.' }
  }
}

const handleToggleRule = async (r: any) => {
  try {
    await updateAlertRule(r.rule_id, { enabled: !r.enabled })
    notice.value = { tone: 'success', message: `Updated alert rule ${r.rule_id}.` }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Permission denied.' }
  }
}

const handleScanAlerts = async () => {
  const res: any = await scanAlerts(selectedScenarioId.value)
  notice.value = {
    tone: res.suppressed_by_seasonality_guard ? 'success' : 'warning',
    message: res.suppressed_by_seasonality_guard
      ? `Seasonality guard suppressed alerts for ${selectedScenarioId.value} — zero false alarms.`
      : `Scanned ${selectedScenarioId.value}: triggered ${res.alerts_triggered} alert event(s).`,
  }
  await loadAll()
}

const handleAckEvent = async (ev: any) => {
  await ackAlertEvent(ev.event_id)
  await loadAll()
}

const handleRunDigest = async () => {
  runningDigest.value = true
  try {
    digestResult.value = await runAlertDigest({ dispatch_webhooks: false })
    notice.value = {
      tone: 'success',
      message: `Digest scanned ${digestResult.value.scenarios_scanned} scenarios (${digestResult.value.seasonality_suppressed} suppressed by seasonality guard, ${digestResult.value.total_alerts_triggered} alerts triggered).`,
    }
    await loadAll()
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Executive digest requires CEO or CFO role.' }
  } finally {
    runningDigest.value = false
  }
}

const handleDispatchEvent = async (ev: any) => {
  try {
    const res = await dispatchAlertEvent(ev.event_id)
    dispatchPreviews.value = { ...dispatchPreviews.value, [ev.event_id]: res }
    notice.value = {
      tone: res.dispatched ? 'success' : 'warning',
      message: res.dispatched
        ? `Dispatched webhook for ${ev.event_id} (HTTP ${res.http_status}).`
        : `Preview mode: ${res.reason}`,
    }
  } catch (e: any) {
    notice.value = { tone: 'error', message: e?.data?.detail || e?.message || 'Webhook dispatch failed (requires CEO or CFO).' }
  }
}

onMounted(async () => {
  await loadAll()
  await handleRunSimulation()
})
</script>
