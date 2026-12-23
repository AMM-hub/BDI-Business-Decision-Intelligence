<template>
  <!-- Executive Brief Skeleton -->
  <div v-if="variant === 'brief'" class="space-y-6" aria-busy="true" aria-label="Loading Executive Brief">
    <div class="rounded-xl border border-slate-200 bg-white p-6 space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div class="flex gap-2">
          <div class="h-6 w-36 rounded-full skeleton-shimmer" />
          <div class="h-6 w-48 rounded-full skeleton-shimmer" />
          <div class="h-6 w-32 rounded-full skeleton-shimmer" />
        </div>
        <div class="flex gap-2">
          <div class="h-8 w-28 rounded-lg skeleton-shimmer" />
          <div class="h-8 w-28 rounded-lg skeleton-shimmer" />
        </div>
      </div>
      <div class="h-6 w-2/5 rounded skeleton-shimmer" />
      <div class="h-4 w-3/4 rounded skeleton-shimmer" />
      <div class="h-4 w-2/3 rounded skeleton-shimmer" />
    </div>

    <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <div v-for="n in 4" :key="n" class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <div class="h-3 w-28 rounded skeleton-shimmer" />
        <div class="h-7 w-36 rounded skeleton-shimmer" />
        <div class="h-3 w-40 rounded skeleton-shimmer" />
      </div>
    </div>

    <div class="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
      <div class="flex justify-between">
        <div class="h-4 w-56 rounded skeleton-shimmer" />
        <div class="h-5 w-44 rounded skeleton-shimmer" />
      </div>
      <div class="h-72 w-full rounded-lg skeleton-shimmer" />
    </div>

    <div class="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
      <div class="h-4 w-64 rounded skeleton-shimmer" />
      <div class="h-64 w-full rounded-lg skeleton-shimmer" />
    </div>
  </div>

  <!-- Department Explorer Skeleton -->
  <div v-else-if="variant === 'explorer'" class="space-y-6" aria-busy="true" aria-label="Loading Department Explorer">
    <div class="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
      <div class="flex justify-between">
        <div class="h-4 w-64 rounded skeleton-shimmer" />
        <div class="h-5 w-36 rounded-full skeleton-shimmer" />
      </div>
      <div class="h-72 w-full rounded-lg skeleton-shimmer" />
    </div>
    <div class="grid gap-6 lg:grid-cols-2">
      <div v-for="n in 2" :key="n" class="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
        <div class="h-4 w-52 rounded skeleton-shimmer" />
        <div v-for="r in 5" :key="r" class="h-8 w-full rounded skeleton-shimmer" />
      </div>
    </div>
  </div>

  <!-- Benchmark Scorecard Skeleton -->
  <div v-else class="space-y-6" aria-busy="true" aria-label="Loading Benchmark Scorecard">
    <div class="rounded-xl border border-slate-200 bg-white p-6 space-y-3">
      <div class="flex gap-2">
        <div class="h-6 w-40 rounded-full skeleton-shimmer" />
        <div class="h-6 w-48 rounded-full skeleton-shimmer" />
      </div>
      <div class="h-6 w-1/2 rounded skeleton-shimmer" />
      <div class="h-4 w-2/3 rounded skeleton-shimmer" />
    </div>
    <div class="grid gap-4 sm:grid-cols-3">
      <div v-for="n in 3" :key="n" class="rounded-xl border border-slate-200 bg-white p-5 space-y-3">
        <div class="h-3 w-32 rounded skeleton-shimmer" />
        <div class="h-8 w-24 rounded skeleton-shimmer" />
        <div class="h-3 w-44 rounded skeleton-shimmer" />
      </div>
    </div>
    <div class="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
      <div v-for="n in 5" :key="n" class="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <div class="h-3 w-24 rounded skeleton-shimmer" />
        <div class="h-7 w-20 rounded skeleton-shimmer" />
        <div class="h-3 w-28 rounded skeleton-shimmer" />
      </div>
    </div>
    <div class="rounded-xl border border-slate-200 bg-white p-5 space-y-4">
      <div class="h-4 w-72 rounded skeleton-shimmer" />
      <div class="h-72 w-full rounded-lg skeleton-shimmer" />
    </div>
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{
  variant?: 'brief' | 'explorer' | 'benchmark'
}>(), {
  variant: 'brief',
})
</script>
