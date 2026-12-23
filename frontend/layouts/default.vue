<template>
  <div class="min-h-screen bg-slate-50 text-slate-900">
    <!-- Persistent Top Executive Bar -->
    <header class="no-print sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div class="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-3 px-5 py-2.5">
        <!-- Brand & Active Pack -->
        <div class="flex items-center gap-3">
          <NuxtLink
            to="/"
            class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-xs font-bold tracking-tight text-white shadow-sm"
          >
            BDI
          </NuxtLink>
          <div>
            <div class="flex items-center gap-2">
              <span class="text-sm font-semibold tracking-tight text-slate-900">Business Decision Intelligence</span>
              <span class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-600">
                GCC · BHD
              </span>
            </div>
            <button
              type="button"
              class="text-[11px] text-slate-500 underline-offset-2 transition hover:text-slate-900 hover:underline"
              @click="industryModalOpen = true"
            >
              Industry Pack: GCC B2B SaaS · View Blueprints
            </button>
          </div>
        </div>

        <!-- Scenario Switcher (S1-S6) -->
        <div class="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-100 p-1">
          <button
            v-for="sc in scenarioButtons"
            :key="sc.scenario_id"
            type="button"
            :title="sc.name"
            class="rounded-md px-2.5 py-1 font-mono text-xs font-semibold transition"
            :class="selectedScenarioId === sc.scenario_id
              ? 'bg-slate-900 text-white shadow-sm'
              : 'text-slate-600 hover:bg-white hover:text-slate-900'"
            @click="selectedScenarioId = sc.scenario_id"
          >
            {{ sc.scenario_id }}
          </button>
        </div>

        <!-- 3-Screen Primary Navigation + Data Health Trigger -->
        <div class="flex flex-wrap items-center gap-2">
          <nav class="flex items-center gap-1">
            <NuxtLink
              v-for="item in navItems"
              :key="item.to"
              :to="item.to"
              class="rounded-md px-3 py-1.5 text-xs font-medium transition"
              :class="route.path === item.to
                ? 'bg-slate-900 text-white shadow-sm'
                : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'"
            >
              {{ item.label }}
            </NuxtLink>
          </nav>

          <div class="hidden h-5 w-px bg-slate-200 sm:block" />

          <button
            type="button"
            class="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
            title="Inspect PostgreSQL 14-table counts, MRR ledger reconciliation, and cohort cutoffs"
            @click="dataHealthModalOpen = true"
          >
            <span class="h-1.5 w-1.5 rounded-full bg-emerald-500" />
            <span>Data Health</span>
          </button>
        </div>
      </div>

      <!-- Subtle Active Scenario Indicator Strip -->
      <div v-if="activeScenario" class="border-t border-slate-100 bg-slate-50/80">
        <div class="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-2 px-5 py-1.5 text-[11px] text-slate-600">
          <div class="flex flex-wrap items-center gap-2 min-w-0">
            <span class="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] font-bold text-slate-800">
              {{ activeScenario.scenario_id }}
            </span>
            <span class="truncate font-medium text-slate-800">{{ activeScenario.name }}</span>
          </div>
          <div class="flex flex-wrap items-center gap-3 font-mono text-[10.5px] text-slate-500 tabular-nums">
            <span>Window: <strong class="text-slate-700">{{ activeScenario.analysis_start }} → {{ activeScenario.analysis_end }}</strong></span>
            <span class="hidden sm:inline">TZ: <strong class="text-slate-700">Asia/Bahrain</strong></span>
          </div>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-[1400px] px-5 py-6">
      <slot />
    </main>

    <EvidenceDrawer />
    <IndustryPackModal />
    <DataHealthModal />
  </div>
</template>

<script setup lang="ts">
const route = useRoute()
const {
  selectedScenarioId,
  scenarios,
  industryModalOpen,
  dataHealthModalOpen,
  loadBootstrapMeta,
} = useBdiApi()

const navItems = [
  { label: 'Executive Brief', to: '/' },
  { label: 'Department & Cohort Explorer', to: '/explorer' },
  { label: 'Benchmark & Ablation', to: '/benchmark' },
]

const scenarioButtons = computed(() => {
  if (scenarios.value.length) return scenarios.value
  return ['S1', 'S2', 'S3', 'S4', 'S5', 'S6'].map(id => ({ scenario_id: id, name: id }))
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
