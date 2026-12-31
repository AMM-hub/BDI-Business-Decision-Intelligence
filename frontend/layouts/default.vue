<template>
  <div class="min-h-screen text-slate-900">
    <!-- Persistent Obsidian Executive Header -->
    <header class="no-print sticky top-0 z-30 border-b border-slate-800/90 bg-[#0B1120]/95 text-white backdrop-blur-md shadow-lg">
      <div class="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-5 py-2.5">
        <!-- Brand & Active Pack -->
        <div class="flex items-center gap-3">
          <NuxtLink
            to="/"
            class="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-slate-800 font-mono text-xs font-bold tracking-tight text-white ring-1 ring-indigo-300/30 shadow-inner"
          >
            BDI
          </NuxtLink>
          <div>
            <div class="flex items-center gap-2">
              <span class="text-sm font-semibold tracking-tight text-white">Business Decision Intelligence</span>
              <span class="rounded border border-slate-700 bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-300">
                GCC · {{ displayCurrency }}
              </span>
            </div>
            <button
              type="button"
              class="text-[11px] text-slate-400 underline-offset-2 transition hover:text-indigo-300 hover:underline"
              @click="industryModalOpen = true"
            >
              Industry Lens: {{ activeIndustryPack?.name || 'GCC B2B SaaS' }} · Switch
            </button>
          </div>
        </div>

        <!-- Dark Segmented Scenario Switcher (S1-S9 + Uploaded Workspaces) -->
        <div class="flex max-w-full flex-wrap items-center gap-1 rounded-xl border border-slate-800 bg-slate-900/90 p-1">
          <button
            v-for="sc in scenarioButtons"
            :key="sc.scenario_id"
            type="button"
            :title="sc.name"
            class="inline-flex items-center gap-1 rounded-lg px-2 py-1 font-mono text-[11px] font-semibold transition"
            :class="selectedScenarioId === sc.scenario_id
              ? 'bg-white text-slate-950 shadow-sm'
              : 'text-slate-400 hover:bg-slate-800 hover:text-white'"
            @click="selectedScenarioId = sc.scenario_id"
          >
            <span
              class="h-1.5 w-1.5 rounded-full"
              :class="sc.scenario_id === 'S6'
                ? 'bg-emerald-400'
                : sc.scenario_id.startsWith('LIVE')
                  ? 'bg-sky-400'
                  : (selectedScenarioId === sc.scenario_id ? 'bg-rose-500' : 'bg-rose-400/70')"
            />
            <span>{{ sc.scenario_id }}</span>
          </button>
        </div>

        <!-- Primary Navigation + Role Switcher + EN/AR + Ask AI + Data Health -->
        <div class="flex flex-wrap items-center gap-2">
          <nav class="flex items-center gap-1 rounded-xl border border-slate-800 bg-slate-900/70 p-1">
            <NuxtLink
              v-for="item in navItems"
              :key="item.to"
              :to="item.to"
              class="rounded-lg px-2.5 py-1.5 text-xs font-medium transition"
              :class="route.path === item.to
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-300 hover:bg-slate-800 hover:text-white'"
            >
              {{ item.label }}
            </NuxtLink>
          </nav>

          <select
            v-model="activeRole"
            aria-label="Demo Governance Role Switcher"
            title="Demo role switcher (X-BDI-Role header) — not user login or authentication"
            class="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-[11px] font-semibold text-slate-200 focus:border-indigo-400 focus:outline-none"
          >
            <option value="CEO">Demo Role: CEO</option>
            <option value="CFO">Demo Role: CFO</option>
            <option value="VP_SALES">Demo Role: VP Sales</option>
            <option value="VP_MARKETING">Demo Role: VP Mkt</option>
            <option value="VP_OPS_SUPPORT">Demo Role: VP Ops</option>
            <option value="CHRO">Demo Role: CHRO</option>
            <option value="CTO">Demo Role: CTO</option>
            <option value="GENERAL_COUNSEL">Demo Role: Gen Counsel</option>
          </select>

          <select
            v-model="displayCurrency"
            aria-label="Display Currency"
            title="Display-only GCC FX conversion (underlying PostgreSQL accounting remains in BHD)"
            class="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-[11px] font-semibold text-indigo-200 focus:border-indigo-400 focus:outline-none"
          >
            <option value="BHD">BHD</option>
            <option value="SAR">SAR</option>
            <option value="AED">AED</option>
            <option value="KWD">KWD</option>
            <option value="USD">USD</option>
          </select>

          <button
            type="button"
            class="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] font-semibold text-slate-200 transition hover:bg-slate-800"
            title="Switch Executive Brief between English and Arabic"
            @click="briefLang = briefLang === 'en' ? 'ar' : 'en'"
          >
            {{ briefLang === 'en' ? 'العربية' : 'EN' }}
          </button>

          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg border border-indigo-400/40 bg-indigo-500/20 px-3 py-1.5 text-xs font-semibold text-indigo-100 transition hover:bg-indigo-500/35 hover:text-white"
            @click="openCaseAi(null)"
          >
            <svg class="h-3.5 w-3.5 text-indigo-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
              <path stroke-linecap="round" stroke-linejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09z" />
            </svg>
            <span>Ask AI</span>
          </button>

          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-500 hover:bg-slate-800"
            title="Inspect PostgreSQL 21 operational + 5 governance table counts, MRR ledger reconciliation, and cohort cutoffs"
            @click="dataHealthModalOpen = true"
          >
            <span class="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            <span>Data Health</span>
          </button>
        </div>
      </div>

      <!-- Active Scenario Context Strip -->
      <div v-if="activeScenario" class="border-t border-slate-800/80 bg-slate-900/60">
        <div class="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-5 py-1.5 text-[11px] text-slate-300">
          <div class="flex min-w-0 flex-wrap items-center gap-2">
            <span class="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] font-bold text-indigo-300">
              {{ activeScenario.scenario_id }}
            </span>
            <span class="truncate font-medium text-slate-100">{{ activeScenario.name }}</span>
            <span
              v-if="activeIndustryPack && activeIndustryPackId !== 'b2b_saas'"
              class="rounded border border-indigo-400/30 bg-indigo-500/20 px-2 py-0.5 text-[10px] font-semibold text-indigo-200"
            >
              Sector Lens: {{ activeIndustryPack.name }} · {{ activeIndustryPack.entity_roles?.sales_unit || '' }} / {{ activeIndustryPack.entity_roles?.revenue_unit || '' }}
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-3 font-mono text-[10.5px] text-slate-400 tabular-nums">
            <span>Window: <strong class="text-slate-200">{{ activeScenario.analysis_start }} → {{ activeScenario.analysis_end }}</strong></span>
            <span class="hidden sm:inline">TZ: <strong class="text-slate-200">Asia/Bahrain</strong></span>
          </div>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-[1440px] px-5 py-6">
      <slot />
    </main>

    <!-- Persistent Floating Ask AI Quick-Launcher -->
    <button
      v-if="!askDrawerOpen"
      type="button"
      class="no-print fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full border border-indigo-400/40 bg-slate-950 px-4 py-2.5 text-xs font-semibold text-white shadow-[0_12px_32px_-8px_rgba(15,23,42,0.55)] ring-1 ring-white/10 transition hover:-translate-y-0.5 hover:bg-indigo-600"
      @click="openCaseAi(null)"
    >
      <svg class="h-4 w-4 text-indigo-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
        <path stroke-linecap="round" stroke-linejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09z" />
      </svg>
      <span>Ask AI · {{ selectedScenarioId }}</span>
    </button>

    <CaseAiDrawer />
    <EvidenceDrawer />
    <IndustryPackModal />
    <DataHealthModal />
  </div>
</template>

<script setup lang="ts">
const route = useRoute()
const {
  selectedScenarioId,
  activeRole,
  displayCurrency,
  briefLang,
  scenarios,
  activeIndustryPackId,
  activeIndustryPack,
  industryModalOpen,
  dataHealthModalOpen,
  askDrawerOpen,
  openCaseAi,
  loadBootstrapMeta,
} = useBdiApi()

const navItems = [
  { label: 'Executive Brief', to: '/' },
  { label: 'Explorer', to: '/explorer' },
  { label: 'Manager Command', to: '/command' },
  { label: 'Benchmark', to: '/benchmark' },
]

const scenarioButtons = computed(() => {
  if (scenarios.value.length) return scenarios.value
  return ['S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9', 'S10', 'S11', 'S12'].map(id => ({ scenario_id: id, name: id }))
})

const activeScenario = computed(() =>
  scenarios.value.find(s => s.scenario_id === selectedScenarioId.value) || null,
)

onMounted(async () => {
  if (!scenarios.value.length) {
    try {
      await loadBootstrapMeta()
    } catch (err) {
      console.error('Failed to load BDI metadata:', err)
    }
  }
})
</script>
