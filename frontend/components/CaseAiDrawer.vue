<template>
  <Transition name="drawer">
    <div
      v-if="askDrawerOpen"
      class="no-print fixed inset-0 z-50 flex justify-end bg-slate-950/50 backdrop-blur-[2px]"
      @click.self="closeCaseAi"
    >
      <div class="drawer-panel relative flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl">
        <CaseAiPanel
          :scenario-id="selectedScenarioId"
          :department-scope="askContextDept"
          full-height
          :title="liveLlmEnabled ? 'Ask BDI AI About This Case' : 'Ask Case Q&A (Keyword-Based, Offline)'"
          :subtitle="liveLlmEnabled ? 'Multi-turn LLM analyst with verified PostgreSQL citations.' : 'Keyword-based routing over deterministic PostgreSQL evidence (no live LLM active).'"
        >
          <template #header-actions>
            <button
              type="button"
              class="rounded-md border border-slate-700 bg-slate-800/90 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-slate-700"
              @click="closeCaseAi"
            >
              Close
            </button>
          </template>
        </CaseAiPanel>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
const { askDrawerOpen, askContextDept, selectedScenarioId, closeCaseAi, liveLlmEnabled } = useBdiApi()
</script>
