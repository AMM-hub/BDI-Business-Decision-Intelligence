<template>
  <section class="rounded-xl border border-slate-200 bg-white">
    <button
      type="button"
      class="flex w-full items-center justify-between px-5 py-4 text-left transition hover:bg-slate-50"
      @click="expanded = !expanded"
    >
      <div class="flex flex-wrap items-center gap-3">
        <span class="text-sm font-semibold text-slate-900">Adversarial Challenge Log</span>
        <span class="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 tabular-nums">
          {{ items.length }} Checks
        </span>
        <span class="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800 tabular-nums">
          {{ rejectedCount }} Rejected
        </span>
        <span v-if="upheldCount" class="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600 tabular-nums">
          {{ upheldCount }} Upheld
        </span>
      </div>
      <span class="text-xs font-medium text-slate-500">
        {{ expanded ? 'Hide ▲' : 'Expand ▼' }}
      </span>
    </button>

    <div v-if="expanded" class="border-t border-slate-200 px-5 py-4">
      <div v-if="!items.length" class="text-xs text-slate-500">
        No adversarial challenge records emitted for this run.
      </div>
      <div v-else class="space-y-3">
        <div
          v-for="(item, i) in items"
          :key="i"
          class="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
                :class="verdictClass(item.verdict)"
              >
                {{ item.verdict }}
              </span>
              <span class="rounded border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium uppercase text-slate-600">
                {{ formatCategory(item.check_category) }}
              </span>
              <code class="text-[11px] font-medium text-slate-700">{{ item.signal_or_entity_ref }}</code>
            </div>
          </div>
          <p class="mt-2 text-xs font-semibold text-slate-900">{{ item.hypothesis_tested }}</p>
          <p class="mt-1 text-xs leading-relaxed text-slate-600">{{ item.evidence_reason }}</p>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
const props = defineProps<{
  items: Array<{
    hypothesis_tested: string
    signal_or_entity_ref: string
    check_category: string
    verdict: string
    evidence_reason: string
  }>
}>()

const expanded = ref(true)

const rejectedCount = computed(() => props.items.filter(i => i.verdict === 'rejected').length)
const upheldCount = computed(() => props.items.filter(i => i.verdict === 'upheld').length)

const verdictClass = (v: string) => {
  if (v === 'rejected') return 'border-emerald-200 bg-emerald-50 text-emerald-800'
  if (v === 'downgraded') return 'border-amber-200 bg-amber-50 text-amber-800'
  return 'border-slate-300 bg-white text-slate-700'
}

const formatCategory = (cat: string) => cat.replace(/_/g, ' ')
</script>
