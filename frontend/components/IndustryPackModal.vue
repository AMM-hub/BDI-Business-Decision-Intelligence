<template>
  <Transition name="modal">
    <div
      v-if="industryModalOpen"
      class="no-print fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
      @click.self="industryModalOpen = false"
    >
      <div class="w-full max-w-3xl rounded-xl border border-slate-200 bg-white shadow-2xl">
        <div class="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h2 class="text-base font-semibold text-slate-900">Industry Sector Lens &amp; Blueprint Packs</h2>
            <p class="text-xs text-slate-500">
              Select a sector lens to adapt executive entity terminology across the UI. Underlying PostgreSQL replay data remains GCC B2B SaaS (BHD).
            </p>
          </div>
          <button
            type="button"
            class="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
            @click="industryModalOpen = false"
          >
            Close
          </button>
        </div>
        <div class="grid gap-4 p-6 md:grid-cols-2">
          <div
            v-for="pack in industryPacks"
            :key="pack.pack_id"
            class="flex flex-col justify-between rounded-lg border p-4 transition"
            :class="activeIndustryPackId === pack.pack_id
              ? 'border-indigo-500 bg-indigo-50/40 ring-1 ring-indigo-200'
              : 'border-slate-200 bg-white hover:border-slate-300'"
          >
            <div>
              <div class="flex items-center justify-between gap-2">
                <h3 class="text-sm font-semibold text-slate-900">{{ pack.name }}</h3>
                <span
                  class="rounded border px-2 py-0.5 text-[10px] font-semibold uppercase"
                  :class="activeIndustryPackId === pack.pack_id
                    ? 'border-indigo-300 bg-indigo-600 text-white'
                    : pack.status === 'active'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : 'border-slate-200 bg-slate-100 text-slate-600'"
                >
                  {{ activeIndustryPackId === pack.pack_id ? 'active lens' : pack.status }}
                </span>
              </div>
              <dl class="mt-3 space-y-1 text-xs text-slate-600">
                <div v-for="(val, key) in pack.entity_roles" :key="key" class="flex justify-between gap-2">
                  <dt class="text-slate-500">{{ String(key).replace('_unit', '').replace('_', ' ') }}</dt>
                  <dd class="text-right font-medium text-slate-800">{{ val }}</dd>
                </div>
              </dl>
            </div>
            <div class="mt-4 pt-3 border-t border-slate-100">
              <button
                type="button"
                class="w-full rounded-md px-3 py-1.5 text-xs font-semibold transition"
                :class="activeIndustryPackId === pack.pack_id
                  ? 'bg-slate-900 text-white cursor-default'
                  : 'border border-slate-300 bg-white text-slate-800 hover:bg-indigo-600 hover:text-white hover:border-indigo-600'"
                @click="selectLens(pack.pack_id)"
              >
                {{ activeIndustryPackId === pack.pack_id ? 'Active Lens' : 'Activate Sector Lens' }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
const { industryModalOpen, industryPacks, activeIndustryPackId } = useBdiApi()

const selectLens = (packId: string) => {
  activeIndustryPackId.value = packId
  industryModalOpen.value = false
}

const onKeyDown = (e: KeyboardEvent) => {
  if (e.key === 'Escape' && industryModalOpen.value) {
    industryModalOpen.value = false
  }
}

onMounted(() => window.addEventListener('keydown', onKeyDown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeyDown))
</script>
