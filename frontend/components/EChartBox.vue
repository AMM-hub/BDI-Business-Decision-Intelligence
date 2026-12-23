<template>
  <div ref="chartEl" :style="{ height: `${height}px`, width: '100%' }" />
</template>

<script setup lang="ts">
import * as echarts from 'echarts'

const props = withDefaults(defineProps<{
  option: Record<string, any>
  height?: number
}>(), {
  height: 320,
})

const chartEl = ref<HTMLElement | null>(null)
let instance: echarts.ECharts | null = null
let ro: ResizeObserver | null = null

const render = () => {
  if (!instance || !props.option) return
  instance.setOption(props.option, true)
}

onMounted(() => {
  if (!chartEl.value) return
  instance = echarts.init(chartEl.value, undefined, { renderer: 'canvas' })
  render()
  ro = new ResizeObserver(() => {
    instance?.resize()
  })
  ro.observe(chartEl.value)
})

watch(() => props.option, () => {
  nextTick(render)
}, { deep: true })

onBeforeUnmount(() => {
  ro?.disconnect()
  ro = null
  instance?.dispose()
  instance = null
})
</script>
