<template>
  <div class="space-y-6">
    <SkeletonCards v-if="loading" variant="brief" />

    <div v-else-if="errorMsg" class="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
      {{ errorMsg }}
    </div>

    <template v-else-if="brief && overview">
      <!-- Obsidian Executive Verdict Hero Card -->
      <section
        :dir="briefLang === 'ar' ? 'rtl' : 'ltr'"
        class="relative overflow-hidden rounded-2xl border bg-gradient-to-br from-[#0B1120] via-slate-900 to-slate-800 p-6 text-white shadow-[0_14px_40px_-14px_rgba(15,23,42,0.5)]"
        :class="brief.insufficient_data ? 'border-amber-500/40' : (brief.anomaly_confirmed ? 'border-rose-500/40' : 'border-emerald-500/40')"
      >
        <div
          class="pointer-events-none absolute -right-16 -top-16 h-56 w-56 rounded-full blur-3xl"
          :class="brief.insufficient_data ? 'bg-amber-500/20' : (brief.anomaly_confirmed ? 'bg-rose-500/20' : 'bg-emerald-500/20')"
        />
        <div class="relative flex flex-wrap items-start justify-between gap-4">
          <div class="max-w-3xl space-y-2.5">
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold uppercase tracking-wide"
                :class="brief.insufficient_data
                  ? 'border-amber-400/40 bg-amber-500/20 text-amber-200'
                  : (brief.anomaly_confirmed
                    ? 'border-rose-400/40 bg-rose-500/20 text-rose-200'
                    : 'border-emerald-400/40 bg-emerald-500/20 text-emerald-200')"
              >
                <span
                  class="h-2 w-2 rounded-full"
                  :class="brief.insufficient_data ? 'bg-amber-400' : (brief.anomaly_confirmed ? 'bg-rose-400' : 'bg-emerald-400')"
                />
                {{ briefLang === 'ar'
                  ? (brief.insufficient_data
                    ? 'بيانات غير كافية — لا يوجد حكم'
                    : (brief.anomaly_confirmed ? 'تم تأكيد وجود خلل تشغيلي' : 'موسمية طبيعية — لا يلزم أي إجراء'))
                  : (brief.insufficient_data
                    ? 'Insufficient Data — No Verdict'
                    : (brief.anomaly_confirmed ? 'Incident Confirmed' : 'Normal Seasonality — No Action Required')) }}
              </span>
              <span
                v-if="brief.verification_report?.passed"
                class="inline-flex items-center gap-1 rounded-full border border-emerald-400/30 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 tabular-nums"
              >
                ✓ {{ formatPct(brief.verification_report.citation_grounding_rate, 0) }} {{ briefLang === 'ar' ? 'موثق من PostgreSQL' : 'Postgres Grounded' }}
                ({{ brief.verification_report.verified_record_ids }}/{{ brief.verification_report.total_record_ids_checked }} IDs ·
                {{ brief.verification_report.verified_metrics }}/{{ brief.verification_report.total_metrics_checked }} Metrics)
              </span>
              <span class="rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-1 font-mono text-[11px] font-medium text-slate-300">
                {{ brief.provider_used }} · {{ brief.model_used }}
              </span>
            </div>

            <h1 class="text-2xl font-semibold tracking-tight text-white">
              {{ briefLang === 'ar' ? `${overview.scenario_id} — الملخص التنفيذي للتحقيق` : overview.name }}
            </h1>
            <p class="text-sm font-medium text-indigo-100">{{ brief.trigger_question }}</p>
            <p class="text-sm leading-relaxed text-slate-300">
              {{ briefLang === 'ar' ? arabicHeadlineSummary : brief.headline_summary }}
            </p>
            <div class="flex flex-wrap gap-4 pt-1 text-xs text-slate-400 tabular-nums">
              <span><strong class="text-slate-200">{{ briefLang === 'ar' ? 'فترة التحليل:' : 'Analysis Window:' }}</strong> <code class="text-[11px] text-indigo-200">{{ brief.analysis_window }}</code></span>
              <span><strong class="text-slate-200">{{ briefLang === 'ar' ? 'فترة المقارنة:' : 'Baseline Window:' }}</strong> <code class="text-[11px] text-slate-200">{{ brief.baseline_window }}</code></span>
              <span><strong class="text-slate-200">{{ briefLang === 'ar' ? 'نطاق الدخول:' : 'Entry Mode:' }}</strong> <code class="text-[11px] text-slate-200">{{ brief.entry_mode }}</code></span>
            </div>
          </div>

          <!-- Primary Hero Actions -->
          <div class="no-print flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg bg-indigo-500 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-400"
              @click="openCaseAi(null)"
            >
              <span>Ask AI About Case</span>
            </button>
            <button
              type="button"
              :disabled="exportingPptx"
              class="inline-flex items-center gap-1.5 rounded-lg border border-indigo-400/50 bg-indigo-950/80 px-3 py-2 text-xs font-semibold text-indigo-100 transition hover:bg-indigo-900 disabled:opacity-60"
              @click="handleExportPptx"
            >
              <span>{{ exportedPptx ? 'Deck Saved ✓' : (exportingPptx ? 'Building .pptx…' : 'Board Deck (.pptx)') }}</span>
            </button>
            <button
              type="button"
              :disabled="exportingMd"
              class="inline-flex items-center gap-1.5 rounded-lg border border-slate-600 bg-slate-800/80 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:bg-slate-700 disabled:opacity-60"
              @click="handleExportMarkdown"
            >
              <span>{{ exportedMd ? 'Exported .md ✓' : (exportingMd ? 'Exporting…' : 'Export Brief (.md)') }}</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-slate-600 bg-slate-800/80 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:bg-slate-700"
              @click="handlePrintPdf"
            >
              <span>Print / PDF</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/80 px-3 py-2 text-xs font-semibold text-slate-300 transition hover:bg-slate-800 hover:text-white"
              @click="controlsExpanded = !controlsExpanded"
            >
              <span>{{ controlsExpanded ? 'Hide Controls ▲' : 'Audit Controls ▼' }}</span>
            </button>
          </div>
        </div>

        <!-- Entry Mode & Custom Audit Controls Toolbar -->
        <div
          v-if="controlsExpanded"
          class="no-print relative mt-5 rounded-xl border border-slate-700/80 bg-slate-950/60 p-3.5 backdrop-blur"
        >
          <div class="flex flex-wrap items-end gap-3">
            <div class="min-w-[180px] flex-1 sm:flex-initial">
              <label for="bdi-entry-mode" class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Entry Mode
              </label>
              <select
                id="bdi-entry-mode"
                v-model="selectedEntryMode"
                class="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-100 focus:border-indigo-400 focus:outline-none"
              >
                <option value="outcome_first">outcome_first (MRR Bridge)</option>
                <option v-for="d in departments" :key="d.department_id" :value="d.entry_mode">
                  {{ d.entry_mode }} ({{ d.display_name }})
                </option>
              </select>
            </div>

            <div>
              <label class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Analysis Start</label>
              <input v-model="customAnalysisStart" type="date" class="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-[11px] text-slate-100 focus:border-indigo-400 focus:outline-none">
            </div>
            <div>
              <label class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Analysis End</label>
              <input v-model="customAnalysisEnd" type="date" class="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-[11px] text-slate-100 focus:border-indigo-400 focus:outline-none">
            </div>
            <div>
              <label class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Baseline Start</label>
              <input v-model="customBaselineStart" type="date" class="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-[11px] text-slate-100 focus:border-indigo-400 focus:outline-none">
            </div>
            <div>
              <label class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Baseline End</label>
              <input v-model="customBaselineEnd" type="date" class="mt-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-[11px] text-slate-100 focus:border-indigo-400 focus:outline-none">
            </div>

            <div class="min-w-[210px] flex-1 sm:flex-initial">
              <label for="bdi-provider" class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Synthesis Provider
              </label>
              <select
                id="bdi-provider"
                v-model="selectedProvider"
                class="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-100 focus:border-indigo-400 focus:outline-none"
              >
                <option value="offline_deterministic">offline_deterministic (3-Stage Verified)</option>
                <option value="ollama">ollama (Local Open-Weights)</option>
                <option value="openai_compatible">openai_compatible (Custom Endpoint)</option>
                <option value="gemini">gemini (Google Gemini)</option>
                <option value="anthropic">anthropic (Anthropic Claude)</option>
              </select>
            </div>

            <div v-if="selectedProvider !== 'offline_deterministic'" class="min-w-[180px] flex-1 sm:flex-initial">
              <label for="bdi-model-override" class="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Model Override (Optional)
              </label>
              <input
                id="bdi-model-override"
                v-model="modelOverride"
                type="text"
                placeholder="e.g. llama3.1:8b / gemini-2.5-pro"
                class="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
              >
            </div>

            <div class="flex items-center gap-2">
              <button
                type="button"
                :disabled="rerunning"
                class="rounded-lg bg-white px-4 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-indigo-100 disabled:opacity-60"
                @click="handleRunCustomAudit"
              >
                {{ rerunning ? 'Running Verification…' : 'Run On-Demand Audit' }}
              </button>
            </div>
          </div>

          <!-- Inline Audit Status / Live-LLM Gate Notice -->
          <div
            v-if="auditStatus"
            class="mt-3 flex items-start justify-between gap-3 rounded-lg border px-3 py-2 text-xs"
            :class="auditStatus.tone === 'success'
              ? 'border-emerald-400/40 bg-emerald-500/15 text-emerald-100'
              : auditStatus.tone === 'warning'
                ? 'border-amber-400/40 bg-amber-500/15 text-amber-100'
                : 'border-rose-400/40 bg-rose-500/15 text-rose-100'"
          >
            <span>{{ auditStatus.message }}</span>
            <button
              type="button"
              class="shrink-0 text-[11px] font-semibold opacity-80 hover:opacity-100"
              @click="auditStatus = null"
            >
              Dismiss
            </button>
          </div>
        </div>
      </section>

      <!-- Elevated Executive KPI Strip -->
      <section class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div class="bdi-card relative overflow-hidden p-5">
          <div class="absolute inset-x-0 top-0 h-1 bg-indigo-500" />
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Avg New Business MRR / Mo</p>
          <p class="mt-2 font-mono text-2xl font-bold text-slate-900 tabular-nums">
            {{ formatBhd(overview.mrr_bridge.analysis_avg_new_business_bhd) }}
          </p>
          <p class="mt-1.5 text-xs text-slate-500 tabular-nums">
            vs {{ formatBhd(overview.mrr_bridge.baseline_avg_new_business_bhd) }} baseline
            <span
              class="ml-1 inline-flex rounded px-1.5 py-0.5 font-mono text-[10.5px] font-semibold"
              :class="newBizMeanDelta < 0 ? 'bg-rose-50 text-rose-700' : 'bg-emerald-50 text-emerald-700'"
            >
              {{ newBizMeanDelta >= 0 ? '▲ +' : '▼ ' }}{{ formatBhd(newBizMeanDelta) }}
            </span>
          </p>
        </div>

        <div class="bdi-card relative overflow-hidden p-5">
          <div class="absolute inset-x-0 top-0 h-1 bg-rose-500" />
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Avg Churn MRR &amp; GRR</p>
          <p class="mt-2 font-mono text-2xl font-bold text-slate-900 tabular-nums">
            {{ formatBhd(overview.mrr_bridge.analysis_avg_churn_bhd) }}
          </p>
          <p class="mt-1.5 text-xs text-slate-500 tabular-nums">
            vs {{ formatBhd(overview.mrr_bridge.baseline_avg_churn_bhd) }} baseline
            <span
              class="ml-1 inline-flex rounded px-1.5 py-0.5 font-mono text-[10.5px] font-semibold"
              :class="churnMeanDelta > 0 ? 'bg-rose-50 text-rose-700' : 'bg-emerald-50 text-emerald-700'"
            >
              {{ churnMeanDelta >= 0 ? '▲ +' : '▼ ' }}{{ formatBhd(churnMeanDelta) }}
            </span>
            · GRR <strong class="font-mono text-slate-900">{{ formatPct(overview.mrr_bridge.analysis_avg_grr, 2) }}</strong>
            ({{ formatPct(overview.mrr_bridge.baseline_avg_grr, 2) }})
          </p>
        </div>

        <div class="bdi-card relative overflow-hidden p-5">
          <div class="absolute inset-x-0 top-0 h-1 bg-slate-800" />
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Net MRR Change (Window)</p>
          <p class="mt-2 font-mono text-2xl font-bold text-slate-900 tabular-nums">
            {{ overview.mrr_bridge.analysis_net_change_bhd >= 0 ? '+' : '' }}{{ formatBhd(overview.mrr_bridge.analysis_net_change_bhd) }}
          </p>
          <p class="mt-1.5 text-xs text-slate-500 tabular-nums">
            Reconciled from PostgreSQL <code>mrr_ledger</code>
          </p>
        </div>

        <div class="bdi-card relative overflow-hidden p-5">
          <div class="absolute inset-x-0 top-0 h-1" :class="brief.anomaly_confirmed ? 'bg-amber-500' : 'bg-emerald-500'" />
          <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">SQL Recoverable ARR Impact</p>
          <p class="mt-2 font-mono text-2xl font-bold text-slate-900 tabular-nums">
            {{ formatBhd(totalRecoverableArr) }}
          </p>
          <p class="mt-1.5 text-xs text-slate-500">
            {{ brief.anomaly_confirmed ? 'Quantified across confirmed bottlenecks' : 'Zero actionable shortfall' }}
          </p>
        </div>
      </section>

      <!-- V3 Board Plan & 90-Day Lag Risk Strip -->
      <section v-if="planning" class="grid gap-4 md:grid-cols-3">
        <div class="bdi-card flex items-center justify-between gap-3 p-4">
          <div>
            <p class="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">Net MRR vs. Synthetic Board Plan</p>
            <p
              class="mt-1 font-mono text-xl font-bold tabular-nums"
              :class="planning.budget_vs_actuals.total_net_mrr_variance_bhd < 0 ? 'text-rose-700' : 'text-emerald-700'"
            >
              {{ planning.budget_vs_actuals.total_net_mrr_variance_bhd >= 0 ? '+' : '' }}{{ formatBhd(planning.budget_vs_actuals.total_net_mrr_variance_bhd) }}
            </p>
            <p class="mt-0.5 text-[11px] text-slate-500">
              Status: <strong class="uppercase">{{ planning.budget_vs_actuals.board_budget_status.replace('_', ' ') }}</strong>
            </p>
          </div>
          <NuxtLink to="/command?tab=planning" class="shrink-0 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50">
            Open Plan →
          </NuxtLink>
        </div>

        <div class="bdi-card p-4">
          <p class="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">90-Day No-Action MRR at Risk</p>
          <p
            class="mt-1 font-mono text-xl font-bold tabular-nums"
            :class="planning.risk_forecast_90d.cumulative_90d_mrr_at_risk_bhd > 0 ? 'text-rose-700' : 'text-emerald-700'"
          >
            {{ formatBhd(planning.risk_forecast_90d.cumulative_90d_mrr_at_risk_bhd) }}
          </p>
          <p class="mt-0.5 text-[11px] text-slate-500 tabular-nums">
            Gross Profit Risk (0.78 GM): <strong>{{ formatBhd(planning.risk_forecast_90d.cumulative_90d_gp_at_risk_bhd) }}</strong>
          </p>
        </div>

        <div class="bdi-card p-4">
          <p class="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">Remediation Value Protected (90d)</p>
          <p class="mt-1 font-mono text-xl font-bold text-indigo-700 tabular-nums">
            {{ formatBhd(planning.risk_forecast_90d.remediation_value_saved_90d_bhd) }}
          </p>
          <p class="mt-0.5 text-[11px] text-slate-500">
            Staged lag recovery: 25% (30d) → 65% (60d) → 85% (90d)
          </p>
        </div>
      </section>

      <!-- MRR Movement Waterfall Chart -->
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 class="text-sm font-semibold text-slate-900">24-Month MRR Movement Bridge (BHD)</h2>
            <p class="text-xs text-slate-500">Shaded region highlights the active investigation window ({{ brief.analysis_window }}).</p>
          </div>
          <span class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600">
            Ending MRR + Monthly New Business / Churn
          </span>
        </div>
        <EChartBox :option="mrrChartOption" :height="320" />
      </section>

      <!-- Interactive Causal Metric-Tree & Lag Propagation Graph -->
      <CausalLagGraph
        :active-causal-path="overview.active_causal_path"
        :lag-edges="lagEdges"
        :anomaly-confirmed="brief.anomaly_confirmed"
      />

      <!-- Evidence-Tiered Findings -->
      <section class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-slate-900">Evidence-Tiered Root-Cause Findings</h2>
          <span class="text-xs text-slate-500">Click any finding to inspect raw PostgreSQL rows</span>
        </div>

        <div
          v-if="!brief.claims.length && brief.insufficient_data"
          class="rounded-xl border border-amber-200 bg-amber-50/70 p-6"
        >
          <h3 class="text-sm font-semibold text-amber-900">Insufficient Data for Analysis Window</h3>
          <p class="mt-1 text-xs leading-relaxed text-amber-800">
            Zero operational records exist in PostgreSQL for <code>{{ brief.analysis_window }}</code> under scenario <code>{{ brief.scenario_id }}</code>. No incident alert or seasonal clearance verdict can be issued. Choose a window overlapping loaded data.
          </p>
        </div>

        <div
          v-else-if="!brief.claims.length"
          class="rounded-xl border border-emerald-200 bg-emerald-50/70 p-6"
        >
          <h3 class="text-sm font-semibold text-emerald-900">No Operational Fault Detected</h3>
          <p class="mt-1 text-xs leading-relaxed text-emerald-800">
            Year-over-year and seasonality-adjusted tests across registered departments and external market indices stayed inside normal baseline ranges. All uncorroborated external headlines were explicitly tested and rejected below.
          </p>
        </div>

        <div v-else class="grid gap-4">
          <article
            v-for="claim in brief.claims"
            :key="claim.claim_id"
            class="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 transition hover:border-slate-400 hover:shadow-sm"
            @click="openEvidenceDrawer(claim, formatRootCauseLabel(claim.root_cause_code))"
          >
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div class="space-y-1.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span
                    class="rounded border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide"
                    :class="claimTierClass(claim.evidence_tier)"
                  >
                    {{ claim.evidence_tier.replace('_', ' ') }}
                  </span>
                  <span class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                    {{ claim.department_scope }}
                  </span>
                  <code class="text-[11px] text-slate-500">{{ claim.root_cause_code }}</code>
                </div>
                <h3 class="text-sm font-semibold text-slate-900">
                  {{ formatRootCauseLabel(claim.root_cause_code) }}
                </h3>
              </div>

              <div class="flex items-center gap-2">
                <span
                  v-if="claim.recoverable_impact_bhd"
                  class="rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-900 tabular-nums"
                >
                  Impact: {{ formatBhd(claim.recoverable_impact_bhd) }}
                </span>
                <button
                  type="button"
                  class="no-print rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 transition hover:bg-slate-900 hover:text-white"
                  @click.stop="openEvidenceDrawer(claim, formatRootCauseLabel(claim.root_cause_code))"
                >
                  Inspect Evidence ({{ countRecords(claim) }} rows)
                </button>
              </div>
            </div>

            <p class="mt-2 text-xs leading-relaxed text-slate-700">{{ claim.statement }}</p>

            <div v-if="claim.metric_citations?.length" class="mt-3 flex flex-wrap gap-2">
              <span
                v-for="m in claim.metric_citations"
                :key="m.metric_key"
                class="rounded border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-[10px] text-slate-700 tabular-nums"
              >
                {{ m.scope_label }} · {{ m.metric_id }}: {{ formatNum(m.baseline_value, 3) }} → {{ formatNum(m.current_value, 3) }}
                <template v-if="m.stat_test_value !== null"> (z={{ formatNum(m.stat_test_value, 2) }})</template>
              </span>
            </div>
          </article>
        </div>
      </section>

      <!-- Inline PostgreSQL-Grounded Case Q&A Panel -->
      <CaseAiPanel
        class="no-print"
        :scenario-id="selectedScenarioId"
        :title="liveLlmEnabled ? `Ask AI About ${selectedScenarioId}` : `Ask Case Q&A About ${selectedScenarioId}`"
        :subtitle="liveLlmEnabled ? 'Question the root causes, rejected headlines, or recommended actions — every ID verified against PostgreSQL.' : 'Keyword-based Q&A over deterministic PostgreSQL evidence (no live LLM active).'"
      />

      <!-- Competitor Counter-Move Playbook (shown when corroborated) -->
      <section v-if="brief.competitor_counter_moves?.length" class="rounded-xl border border-amber-200 bg-amber-50/50 p-5">
        <h2 class="text-sm font-semibold text-slate-900">Corroborated Competitor Counter-Move Playbook</h2>
        <div class="mt-3 grid gap-4">
          <div
            v-for="cm in brief.competitor_counter_moves"
            :key="cm.signal_id"
            class="rounded-lg border border-amber-200 bg-white p-4"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-2">
                <span class="rounded bg-slate-900 px-2 py-0.5 font-mono text-[11px] font-bold text-white">{{ cm.competitor_id }}</span>
                <span class="text-xs font-semibold text-slate-800">{{ cm.affected_region }} · {{ cm.affected_segment }}</span>
                <span class="rounded border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-800 tabular-nums">
                  Corroborated Loss Share: {{ formatPct(cm.corroborated_loss_share) }}
                </span>
              </div>
              <button
                type="button"
                class="no-print rounded border border-slate-300 px-2.5 py-1 text-[11px] font-semibold text-slate-700 transition hover:bg-slate-900 hover:text-white"
                @click="inspectSignal(cm)"
              >
                Inspect Signal {{ cm.signal_id }}
              </button>
            </div>
            <p class="mt-2 text-xs leading-relaxed text-slate-700">{{ cm.counter_strategy }}</p>
            <p class="mt-2 text-[11px] text-slate-500">
              Owner: <strong class="text-slate-700">{{ cm.owner_dept }}</strong> · Verification KPI: <code>{{ cm.verification_kpi }}</code>
            </p>
          </div>
        </div>
      </section>

      <!-- Team & Entity Execution Feedback -->
      <section v-if="brief.team_execution_feedback?.length" class="space-y-3">
        <h2 class="text-sm font-semibold text-slate-900">Fair Team &amp; Entity Bottleneck Feedback</h2>
        <div class="grid gap-3 md:grid-cols-2">
          <div
            v-for="fb in brief.team_execution_feedback"
            :key="`${fb.department_id}-${fb.entity_id}`"
            class="rounded-xl border border-slate-200 bg-white p-4"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span class="font-mono text-sm font-semibold text-slate-900">{{ fb.entity_id }}</span>
                <span class="rounded border px-2 py-0.5 text-[10px] font-semibold uppercase" :class="feedbackClass(fb.classification)">
                  {{ fb.classification.replace(/_/g, ' ') }}
                </span>
              </div>
              <span v-if="fb.recoverable_bhd" class="text-xs font-semibold text-slate-700 tabular-nums">
                {{ formatBhd(fb.recoverable_bhd) }}
              </span>
            </div>
            <p class="mt-2 text-xs leading-relaxed text-slate-600">{{ fb.coaching_or_action_feedback }}</p>
          </div>
        </div>
      </section>

      <!-- Adversarial Challenge Log -->
      <ChallengeLogPanel :items="brief.challenge_log || []" />

      <!-- Recommended Actions -->
      <section class="rounded-xl border border-slate-200 bg-white p-5">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 class="text-sm font-semibold text-slate-900">
            {{ briefLang === 'ar' ? 'الإجراءات الإدارية ذات الأولوية' : 'Prioritized Management Actions' }}
          </h2>
          <NuxtLink to="/command" class="text-xs font-semibold text-indigo-700 hover:underline">
            Open Action Tracker &amp; SQL Verification →
          </NuxtLink>
        </div>
        <div class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200 text-xs">
            <thead class="bg-slate-50 text-left text-[11px] font-semibold uppercase text-slate-500">
              <tr>
                <th class="px-3 py-2">Priority</th>
                <th class="px-3 py-2">Owner</th>
                <th class="px-3 py-2">Target</th>
                <th class="px-3 py-2">Action</th>
                <th class="px-3 py-2 text-right">Recoverable ARR</th>
                <th class="px-3 py-2">Verify KPI</th>
                <th class="px-3 py-2 text-right">Lag</th>
                <th class="px-3 py-2 text-right no-print">Track</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100 tabular-nums">
              <tr v-for="(act, idx) in brief.recommended_actions" :key="idx">
                <td class="px-3 py-2.5">
                  <span
                    class="rounded border px-2 py-0.5 text-[10px] font-bold uppercase"
                    :class="act.priority === 'high'
                      ? 'border-rose-200 bg-rose-50 text-rose-800'
                      : act.priority === 'medium'
                        ? 'border-amber-200 bg-amber-50 text-amber-800'
                        : 'border-slate-200 bg-slate-100 text-slate-700'"
                  >
                    {{ act.priority }}
                  </span>
                </td>
                <td class="px-3 py-2.5 font-medium uppercase text-slate-700">{{ act.owner_dept }}</td>
                <td class="px-3 py-2.5 font-medium text-slate-900">{{ act.target_entity }}</td>
                <td class="max-w-md px-3 py-2.5 text-slate-700">{{ act.action }}</td>
                <td class="px-3 py-2.5 text-right font-medium text-slate-900">
                  {{ act.recoverable_impact_bhd ? formatBhd(act.recoverable_impact_bhd) : '—' }}
                </td>
                <td class="px-3 py-2.5 font-mono text-[11px] text-slate-600">{{ act.expected_verification_metric }}</td>
                <td class="px-3 py-2.5 text-right text-slate-700">{{ act.expected_lag_days }}d</td>
                <td class="px-3 py-2.5 text-right no-print">
                  <button
                    type="button"
                    :disabled="trackedActionIdx[idx] === 'saving' || trackedActionIdx[idx] === 'saved'"
                    class="rounded-md border px-2.5 py-1 text-[11px] font-semibold transition"
                    :class="trackedActionIdx[idx] === 'saved'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                      : 'border-indigo-200 bg-indigo-50 text-indigo-800 hover:bg-indigo-100'"
                    @click="handleTrackAction(act, idx)"
                  >
                    {{ trackedActionIdx[idx] === 'saved' ? 'Tracked ✓' : (trackedActionIdx[idx] === 'saving' ? 'Saving…' : 'Track Action') }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="trackFeedback" class="mt-2 text-xs text-slate-600">{{ trackFeedback }}</p>
      </section>

      <!-- Unknowns & Limitations -->
      <section v-if="brief.unknowns_and_limitations?.length" class="rounded-xl border border-slate-200 bg-slate-100/70 p-4">
        <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-600">
          Unknowns, Assumptions &amp; Accounting Disclosures
        </h3>
        <ul class="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-600">
          <li v-for="(u, i) in brief.unknowns_and_limitations" :key="i">{{ u }}</li>
        </ul>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
const {
  selectedScenarioId,
  briefLang,
  departments,
  lagEdges,
  fetchOverview,
  fetchInvestigation,
  fetchScenarioPlanning,
  fetchBriefMarkdown,
  downloadBoardDeckPptx,
  runAudit,
  createAction,
  openCaseAi,
  openEvidenceDrawer,
  liveLlmEnabled,
  formatBhd,
  formatPct,
  formatNum,
  formatRootCauseLabel,
} = useBdiApi()

const overview = ref<any>(null)
const brief = ref<any>(null)
const planning = ref<any>(null)
const loading = ref(true)
const rerunning = ref(false)
const exportingMd = ref(false)
const exportedMd = ref(false)
const exportingPptx = ref(false)
const exportedPptx = ref(false)
const errorMsg = ref('')
const controlsExpanded = ref(false)

const selectedEntryMode = ref<string>('outcome_first')
const selectedProvider = ref<string>('offline_deterministic')
const modelOverride = ref<string>('')
const customAnalysisStart = ref<string>('')
const customAnalysisEnd = ref<string>('')
const customBaselineStart = ref<string>('')
const customBaselineEnd = ref<string>('')
const auditStatus = ref<{ tone: 'success' | 'warning' | 'error'; message: string } | null>(null)
const trackedActionIdx = ref<Record<number, 'saving' | 'saved' | 'error'>>({})
const trackFeedback = ref('')

const newBizMeanDelta = computed(() => {
  const m = overview.value?.mrr_bridge
  if (!m) return 0
  return m.new_business_mean_delta_bhd ?? Number((m.analysis_avg_new_business_bhd - m.baseline_avg_new_business_bhd).toFixed(2))
})

const churnMeanDelta = computed(() => {
  const m = overview.value?.mrr_bridge
  if (!m) return 0
  return m.churn_mean_delta_bhd ?? Number((m.analysis_avg_churn_bhd - m.baseline_avg_churn_bhd).toFixed(2))
})

const arabicHeadlineSummary = computed(() => {
  if (!brief.value) return ''
  if (brief.value.insufficient_data) {
    return `لا توجد بيانات تشغيلية كافية خلال الفترة (${brief.value.analysis_window}) لإصدار حكم تحقيقي.`
  }
  if (!brief.value.anomaly_confirmed) {
    return `تؤكد المقارنة السنوية (${brief.value.analysis_window}) أن التراجع الموسمي طبيعي في دول الخليج ولا توجد أعطال تشغيلية تتطلب تدخلاً إدارياً.`
  }
  const scopes = (brief.value.claims || []).map((c: any) => c.department_scope).filter(Boolean)
  const uniq = Array.from(new Set(scopes)).join('، ')
  return `تم تأكيد خلل تشغيلي موثق بالأرقام من PostgreSQL في نطاق: ${uniq} خلال الفترة ${brief.value.analysis_window}، مع رفض الإشارات الخارجية غير المطابقة.`
})

const loadData = async () => {
  loading.value = true
  errorMsg.value = ''
  auditStatus.value = null
  trackedActionIdx.value = {}
  trackFeedback.value = ''
  try {
    const [ov, br, pl] = await Promise.all([
      fetchOverview(selectedScenarioId.value),
      fetchInvestigation(selectedScenarioId.value),
      fetchScenarioPlanning(selectedScenarioId.value).catch(() => null),
    ])
    overview.value = ov
    brief.value = br
    planning.value = pl
    selectedEntryMode.value = br?.entry_mode || 'outcome_first'
    const [aS, aE] = String(br?.analysis_window || '').split(' to ')
    const [bS, bE] = String(br?.baseline_window || '').split(' to ')
    customAnalysisStart.value = aS || ''
    customAnalysisEnd.value = aE || ''
    customBaselineStart.value = bS || ''
    customBaselineEnd.value = bE || ''
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Unable to load scenario data from FastAPI (port 8003).'
  } finally {
    loading.value = false
  }
}

const handleTrackAction = async (act: any, idx: number) => {
  trackedActionIdx.value[idx] = 'saving'
  trackFeedback.value = ''
  try {
    const res: any = await createAction({
      scenario_id: selectedScenarioId.value,
      title: `${act.target_entity}: ${act.expected_verification_metric}`,
      description: act.action,
      owner_dept: act.owner_dept,
      target_entity: act.target_entity,
      priority: act.priority,
      status: 'open',
      target_metric_id: act.expected_verification_metric,
      estimated_impact_bhd: act.recoverable_impact_bhd || null,
    })
    trackedActionIdx.value[idx] = 'saved'
    trackFeedback.value = `Saved ${res?.action?.action_id || 'action'} to PostgreSQL Action Tracker.`
  } catch (e: any) {
    trackedActionIdx.value[idx] = 'error'
    trackFeedback.value = e?.data?.detail || e?.message || 'Unable to save action (check active Role permissions).'
  }
}

const handleRunCustomAudit = async () => {
  rerunning.value = true
  auditStatus.value = null
  try {
    const payload: Record<string, any> = {
      entry_mode: selectedEntryMode.value,
      provider: selectedProvider.value,
    }
    if (customAnalysisStart.value) payload.analysis_start = customAnalysisStart.value
    if (customAnalysisEnd.value) payload.analysis_end = customAnalysisEnd.value
    if (customBaselineStart.value) payload.baseline_start = customBaselineStart.value
    if (customBaselineEnd.value) payload.baseline_end = customBaselineEnd.value
    if (selectedProvider.value !== 'offline_deterministic' && modelOverride.value.trim()) {
      payload.model = modelOverride.value.trim()
    }
    const [updated, updatedOv] = await Promise.all([
      runAudit(selectedScenarioId.value, payload),
      fetchOverview(selectedScenarioId.value, {
        analysis_start: customAnalysisStart.value || undefined,
        analysis_end: customAnalysisEnd.value || undefined,
        baseline_start: customBaselineStart.value || undefined,
        baseline_end: customBaselineEnd.value || undefined,
      }),
    ])
    brief.value = updated
    overview.value = updatedOv
    auditStatus.value = {
      tone: 'success',
      message: `Verified on-demand audit completed for ${selectedScenarioId.value} (${updated.entry_mode} · ${updated.analysis_window} · ${updated.provider_used}).`,
    }
  } catch (e: any) {
    const status = e?.response?.status || e?.statusCode || e?.status
    const detail = e?.data?.detail || e?.message || 'On-demand audit failed.'
    if (status === 403 || String(detail).includes('ENABLE_LIVE_LLM')) {
      auditStatus.value = {
        tone: 'warning',
        message: 'Live LLM synthesis is disabled (ENABLE_LIVE_LLM=false) to guarantee reproducible offline audits. Select offline_deterministic or enable ENABLE_LIVE_LLM=true in the API environment.',
      }
    } else {
      auditStatus.value = {
        tone: 'error',
        message: detail,
      }
    }
  } finally {
    rerunning.value = false
  }
}

const buildFallbackMarkdown = (): string => {
  const b = brief.value
  const ov = overview.value
  if (!b) return ''
  const lines: string[] = [
    `# BDI Executive Investigation Brief — ${b.scenario_id}: ${ov?.name || b.scenario_id}`,
    '',
    `- **Verdict:** ${b.insufficient_data ? 'Insufficient Data — No Verdict' : (b.anomaly_confirmed ? 'Incident Confirmed' : 'Normal Seasonality — No Action Required')}`,
    `- **Analysis Window:** ${b.analysis_window}`,
    `- **Baseline Window:** ${b.baseline_window}`,
    `- **Entry Mode:** ${b.entry_mode}`,
    `- **Engine:** ${b.provider_used} (${b.model_used})`,
    `- **Trigger Question:** ${b.trigger_question}`,
    '',
    '## Executive Summary',
    b.headline_summary || '',
    '',
    '## Evidence-Tiered Findings',
  ]
  if (!b.claims?.length) {
    lines.push('No operational fault detected. All cross-department metrics remain inside normal seasonal baseline variance.')
  } else {
    for (const c of b.claims) {
      lines.push(`### [${c.evidence_tier.toUpperCase()}] ${formatRootCauseLabel(c.root_cause_code)} (\`${c.root_cause_code}\`)`)
      lines.push(c.statement)
      if (c.recoverable_impact_bhd) {
        lines.push(`- **Estimated Recoverable ARR Impact:** ${formatBhd(c.recoverable_impact_bhd)}`)
      }
      for (const m of c.metric_citations || []) {
        lines.push(`- Metric \`${m.metric_id}\` (${m.scope_label}): ${formatNum(m.baseline_value, 4)} -> ${formatNum(m.current_value, 4)} (delta ${m.delta >= 0 ? '+' : ''}${formatNum(m.delta, 4)})`)
      }
      for (const rc of c.record_citations || []) {
        lines.push(`- PostgreSQL \`${rc.table}\` cited IDs: ${(rc.ids || []).join(', ')}`)
      }
      lines.push('')
    }
  }
  if (b.competitor_counter_moves?.length) {
    lines.push('## Corroborated Competitor Counter-Move Playbook')
    for (const cm of b.competitor_counter_moves) {
      lines.push(`- **${cm.competitor_id}** (${cm.affected_region} · ${cm.affected_segment}, Signal \`${cm.signal_id}\`): ${cm.counter_strategy}`)
    }
    lines.push('')
  }
  if (b.challenge_log?.length) {
    lines.push('## Adversarial Challenge Log')
    for (const ch of b.challenge_log) {
      lines.push(`- **[${String(ch.verdict).toUpperCase()}]** (${ch.check_category}) ${ch.hypothesis_tested} — ${ch.evidence_reason}`)
    }
    lines.push('')
  }
  if (b.recommended_actions?.length) {
    lines.push('## Prioritized Management Actions')
    for (const act of b.recommended_actions) {
      lines.push(`- **[${String(act.priority).toUpperCase()}]** ${act.owner_dept} -> ${act.target_entity}: ${act.action} (Verify via \`${act.expected_verification_metric}\`, lag ${act.expected_lag_days}d)`)
    }
    lines.push('')
  }
  if (b.verification_report) {
    const vr = b.verification_report
    lines.push('## PostgreSQL Verification Report')
    lines.push(`- Passed: ${vr.passed ? 'YES' : 'NO'} | Grounding: ${formatPct(vr.citation_grounding_rate, 0)} | IDs Verified: ${vr.verified_record_ids}/${vr.total_record_ids_checked} | Metrics Verified: ${vr.verified_metrics}/${vr.total_metrics_checked}`)
  }
  return lines.join('\n')
}

const triggerDownload = (filename: string, content: string) => {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

const handleExportPptx = async () => {
  exportingPptx.value = true
  exportedPptx.value = false
  try {
    await downloadBoardDeckPptx(selectedScenarioId.value)
    exportedPptx.value = true
    setTimeout(() => {
      exportedPptx.value = false
    }, 2400)
  } catch (e: any) {
    errorMsg.value = e?.message || 'Unable to generate .pptx board deck.'
  } finally {
    exportingPptx.value = false
  }
}

const handleExportMarkdown = async () => {
  exportingMd.value = true
  exportedMd.value = false
  try {
    let mdContent = ''
    try {
      mdContent = await fetchBriefMarkdown(selectedScenarioId.value)
    } catch {
      mdContent = buildFallbackMarkdown()
    }
    triggerDownload(`BDI_Executive_Brief_${selectedScenarioId.value}.md`, mdContent)
    exportedMd.value = true
    setTimeout(() => {
      exportedMd.value = false
    }, 2400)
  } finally {
    exportingMd.value = false
  }
}

const handlePrintPdf = () => {
  window.print()
}

watch(selectedScenarioId, loadData, { immediate: true })

const totalRecoverableArr = computed(() => {
  if (!brief.value?.anomaly_confirmed) return 0
  return (brief.value?.claims || []).reduce((acc: number, c: any) => acc + (Number(c.recoverable_impact_bhd) || 0), 0)
})

const countRecords = (claim: any) =>
  (claim.record_citations || []).reduce((sum: number, rc: any) => sum + (rc.ids?.length || 0), 0)

const inspectSignal = (cm: any) => {
  openEvidenceDrawer(
    {
      evidence_tier: 'confirmed_cause',
      root_cause_code: 'competitor_pricing_pressure',
      statement: `${cm.competitor_id} corroborated pricing signal impacting ${cm.affected_region} ${cm.affected_segment}.`,
      metric_citations: [],
      record_citations: [
        { table: 'external_signals', ids: [cm.signal_id], sample_count: 1 },
        { table: 'competitors', ids: [cm.competitor_id], sample_count: 1 },
      ],
    },
    `External Signal — ${cm.signal_id}`,
  )
}

const claimTierClass = (tier: string) => {
  if (tier === 'confirmed_cause') return 'border-rose-200 bg-rose-50 text-rose-800'
  if (tier === 'contributing_factor') return 'border-amber-200 bg-amber-50 text-amber-800'
  if (tier === 'hypothesis') return 'border-sky-200 bg-sky-50 text-sky-800'
  return 'border-slate-200 bg-slate-100 text-slate-700'
}

const feedbackClass = (cls: string) => {
  if (cls === 'execution_gap') return 'border-rose-200 bg-rose-50 text-rose-800'
  if (cls === 'external_competitor_drag') return 'border-amber-200 bg-amber-50 text-amber-800'
  if (cls === 'media_quality_divergence' || cls === 'onboarding_sla_breakdown') return 'border-indigo-200 bg-indigo-50 text-indigo-800'
  return 'border-slate-200 bg-slate-100 text-slate-700'
}

const mrrChartOption = computed(() => {
  const wf = overview.value?.mrr_bridge?.monthly_waterfall || []
  const months = wf.map((r: any) => r.month)
  const newBiz = wf.map((r: any) => r.new_business_mrr_bhd)
  const churn = wf.map((r: any) => -Math.abs(r.churn_mrr_bhd))
  const ending = wf.map((r: any) => r.ending_mrr_bhd)

  const winText: string = brief.value?.analysis_window || ''
  const [startRaw, endRaw] = winText.split(' to ')
  const startMo = startRaw?.slice(0, 7)
  const endMo = endRaw?.slice(0, 7)

  return {
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'shadow' },
      backgroundColor: '#0f172a',
      borderColor: '#1e293b',
      textStyle: { color: '#f8fafc', fontSize: 11, fontFamily: 'Inter, system-ui, sans-serif' },
      valueFormatter: (val: any) => (val !== null && val !== undefined ? `BHD ${Number(val).toLocaleString('en-US')}` : '—'),
    },
    legend: { top: 0, textStyle: { color: '#475569', fontSize: 11 } },
    grid: { left: 20, right: 28, top: 44, bottom: 16, containLabel: true },
    xAxis: { type: 'category', data: months, axisLabel: { color: '#64748b', fontSize: 10 } },
    yAxis: [
      {
        type: 'value',
        name: 'Monthly Δ (BHD)',
        nameTextStyle: { color: '#64748b', fontSize: 10, align: 'left' },
        axisLabel: { color: '#64748b', fontSize: 10 },
      },
      {
        type: 'value',
        name: 'Ending MRR (BHD)',
        nameTextStyle: { color: '#64748b', fontSize: 10, align: 'right' },
        axisLabel: { color: '#64748b', fontSize: 10 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: 'New Business MRR',
        type: 'bar',
        stack: 'flow',
        data: newBiz,
        itemStyle: { color: '#0f172a', borderRadius: [2, 2, 0, 0] },
        markArea: startMo && endMo
          ? {
              silent: true,
              itemStyle: { color: 'rgba(225, 29, 72, 0.08)' },
              data: [[{ xAxis: startMo }, { xAxis: endMo }]],
            }
          : undefined,
      },
      {
        name: 'Churn MRR',
        type: 'bar',
        stack: 'flow',
        data: churn,
        itemStyle: { color: '#e11d48', borderRadius: [0, 0, 2, 2] },
      },
      {
        name: 'Ending MRR',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        data: ending,
        symbolSize: 5,
        lineStyle: { color: '#4f46e5', width: 2.5 },
        itemStyle: { color: '#4f46e5' },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(79, 70, 229, 0.16)' },
              { offset: 1, color: 'rgba(79, 70, 229, 0.01)' },
            ],
          },
        },
      },
    ],
  }
})
</script>
