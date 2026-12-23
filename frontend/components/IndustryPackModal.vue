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
            <h2 class="text-base font-semibold text-slate-900">Industry Blueprint Packs</h2>
            <p class="text-xs text-slate-500">
              The core statistical, cohort, and verification engine adapts across sectors via declarative YAML packs.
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
            class="rounded-lg border p-4"
            :class="pack.status === 'active' ? 'border-slate-900 bg-slate-50' : 'border-slate-200 bg-white'"
          >
            <div class="flex items-center justify-between gap-2">
              <h3 class="text-sm font-semibold text-slate-900">{{ pack.name }}</h3>
              <span
                class="rounded border px-2 py-0.5 text-[10px] font-semibold uppercase"
                :class="pack.status === 'active'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-slate-200 bg-slate-100 text-slate-600'"
              >
                {{ pack.status }}
              </span>
            </div>
            <dl class="mt-3 space-y-1 text-xs text-slate-600">
              <div v-for="(val, key) in pack.entity_roles" :key="key" class="flex justify-between gap-2">
                <dt class="text-slate-500">{{ String(key).replace('_unit', '').replace('_', ' ') }}</dt>
                <dd class="text-right font-medium text-slate-800">{{ val }}</dd>
              </div>
            </dl>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
const { industryModalOpen, industryPacks } = useBdiApi()

const onKeyDown = (e: KeyboardEvent) => {
  if (e.key === 'Escape' && industryModalOpen.value) {
    industryModalOpen.value = false
  }
}

onMounted(() => window.addEventListener('keydown', onKeyDown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeyDown))
</script>
