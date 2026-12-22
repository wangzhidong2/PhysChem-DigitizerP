<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { fmt } from '../store.js'

echarts.use([LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({
  series: { type: Object, default: null },
  snapshot: { type: Object, default: null },
  dark: { type: Boolean, default: false },
})

const el = ref(null)
let chart = null
let ro = null

function getChart() {
  if (!chart && el.value) {
    chart = echarts.init(el.value, null, { renderer: 'canvas' })
    ro = new ResizeObserver(() => { if (chart) chart.resize() })
    ro.observe(el.value)
  }
  return chart
}

function draw() {
  if (!el.value) return
  if (el.value.clientWidth === 0 || el.value.clientHeight === 0) {
    if (chart) chart.resize()
    return
  }
  const c = getChart()
  if (!c) return
  const s = props.series || {}
  const snap = props.snapshot || {}
  const points = s.points || []
  const channels = s.channels || []
  const xLabel = snap.x_label || ''
  const yLabel = snap.y_label || ''
  const dark = props.dark
  const axis = dark ? '#9aa0a8' : '#666'
  const split = dark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)'

  const channelList = (Array.isArray(channels) ? channels : []).filter((ch) => ch.visible !== false)
  const seriesList = channelList.length
    ? channelList.map((ch) => ({
        name: ch.name || ('通道' + ch.id),
        type: 'line',
        showSymbol: false,
        lineStyle: { color: ch.color || '#187aff', width: 2 },
        itemStyle: { color: ch.color || '#187aff' },
        emphasis: { focus: 'series' },
        data: (ch.points || []).map((p) => [p[0], Number(p[1])]),
      }))
    : [{
        name: yLabel || '数据',
        type: 'line',
        showSymbol: false,
        lineStyle: { color: '#187aff', width: 2 },
        itemStyle: { color: '#187aff' },
        data: (points || []).map((p) => [p[0], Number(p[1])]),
      }]
  const hasData = seriesList.some((x) => x.data.length >= 2)
  const showLegend = seriesList.length > 1

  const option = {
    backgroundColor: 'transparent',
    animation: false,
    grid: { left: 52, right: 16, top: showLegend ? 42 : 26, bottom: 32 },
    legend: showLegend ? {
      top: 0,
      left: 'center',
      textStyle: { color: axis, fontSize: 11 },
      data: seriesList.map((x) => x.name),
    } : undefined,
    title: hasData ? undefined : {
      text: '暂无数据（开始采集后这里会出现曲线）',
      left: 'center',
      top: 'middle',
      textStyle: { color: axis, fontSize: 12, fontWeight: 'normal' },
    },
    xAxis: {
      type: 'value',
      name: xLabel || '',
      nameLocation: 'end',
      nameTextStyle: { color: axis, fontSize: 11 },
      min: hasData ? (v) => v.min : 0,
      max: hasData ? (v) => (v.max === v.min ? v.min + 1 : v.max) : 1,
      axisLabel: { color: axis, fontSize: 11, formatter: fmt },
      axisLine: { lineStyle: { color: axis } },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      name: yLabel || '',
      nameTextStyle: { color: axis, fontSize: 11, align: 'left' },
      scale: true,
      min: hasData ? (v) => {
        const span = v.max - v.min
        return v.min - (span > 0 ? span * 0.08 : Math.max(Math.abs(v.min) * 0.05, 0.01))
      } : undefined,
      max: hasData ? (v) => {
        const span = v.max - v.min
        return v.max + (span > 0 ? span * 0.08 : Math.max(Math.abs(v.max) * 0.05, 0.01))
      } : undefined,
      axisLabel: { color: axis, fontSize: 11, formatter: fmt },
      axisLine: { lineStyle: { color: axis } },
      splitLine: { lineStyle: { color: split } },
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      valueFormatter: (v) => fmt(Number(v)),
    },
    series: seriesList,
  }
  c.setOption(option, true)
}

watch(() => [props.series, props.snapshot, props.dark], draw)
onMounted(draw)
onBeforeUnmount(() => {
  if (ro) ro.disconnect()
  if (chart) { chart.dispose(); chart = null }
})
</script>

<template>
  <div ref="el" class="win-chart-canvas"></div>
</template>
