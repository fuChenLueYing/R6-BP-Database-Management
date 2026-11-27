import ReactEChartsCore from 'echarts-for-react/lib/core'
import * as echarts from 'echarts/core'
import { BarChart, LineChart, RadarChart } from 'echarts/charts'
import {
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from 'echarts/components'
import type { EChartsOption } from 'echarts'
import { SVGRenderer } from 'echarts/renderers'
import { FEEDBACK_ROWS, MODELS, SERIES_PROJECTION } from '../data'
import type { ModelRun } from '../types'

echarts.use([
  LineChart,
  BarChart,
  RadarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  GraphicComponent,
  SVGRenderer,
])

const chartText = {
  color: '#68717d',
  fontFamily: 'var(--font-ui)',
  fontSize: 11,
}

export function SeriesProjectionChart({ dark = false }: { dark?: boolean }) {
  const option: EChartsOption = {
    backgroundColor: 'transparent',
    animationDuration: 650,
    grid: { left: 8, right: 8, top: 16, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: SERIES_PROJECTION.map((item) => item.step),
      axisLine: { lineStyle: { color: dark ? '#35404c' : '#e5e8ea' } },
      axisTick: { show: false },
      axisLabel: { ...chartText, color: dark ? '#8e9aa8' : '#68717d' },
    },
    yAxis: {
      type: 'value',
      min: 38,
      max: 66,
      interval: 7,
      axisLabel: { ...chartText, color: dark ? '#8e9aa8' : '#68717d', formatter: '{value}%' },
      splitLine: { lineStyle: { color: dark ? '#28323d' : '#eef0f1' } },
    },
    tooltip: {
      trigger: 'axis',
      borderWidth: 0,
      backgroundColor: '#101820',
      textStyle: { color: '#fff', fontSize: 12 },
      formatter: (params) => {
        const index = Array.isArray(params) ? Number(params[0]?.dataIndex ?? 0) : 0
        const row = SERIES_PROJECTION[index]
        return `${row.step}<br/>期望胜率 <b>${row.value}%</b><br/>90% 区间 ${row.lower}–${row.upper}%`
      },
    },
    series: [
      {
        type: 'line',
        data: SERIES_PROJECTION.map((item) => item.value),
        symbol: 'circle',
        symbolSize: 7,
        smooth: 0.24,
        lineStyle: { width: 2.5, color: dark ? '#ff8259' : '#e95021' },
        itemStyle: {
          color: dark ? '#111820' : '#ffffff',
          borderColor: dark ? '#ff8259' : '#e95021',
          borderWidth: 2,
        },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: dark ? 'rgba(255,130,89,.24)' : 'rgba(233,80,33,.18)' },
              { offset: 1, color: 'rgba(233,80,33,0)' },
            ],
          },
        },
      },
    ],
  }
  return (
    <div role="img" aria-label="BP 各阶段系列赛期望胜率折线图">
      <ReactEChartsCore
        echarts={echarts}
        option={option}
        style={{ height: 156, width: '100%' }}
        opts={{ renderer: 'svg' }}
      />
    </div>
  )
}

export function ModelBenchmarkChart({ models = MODELS }: { models?: ModelRun[] }) {
  const option: EChartsOption = {
    backgroundColor: 'transparent',
    grid: { left: 18, right: 24, top: 12, bottom: 16, containLabel: true },
    xAxis: {
      type: 'value',
      max: 1,
      axisLabel: { ...chartText, formatter: (value: number) => `${Math.round(value * 100)}%` },
      splitLine: { lineStyle: { color: '#edf0f1' } },
    },
    yAxis: {
      type: 'category',
      data: models.map((model) => model.version),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { ...chartText, width: 126, overflow: 'truncate' },
    },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    series: [
      {
        name: '基线',
        type: 'bar',
        barWidth: 7,
        itemStyle: { color: '#dfe3e6', borderRadius: 4 },
        data: models.map((model) =>
          model.metricLabel === 'P95' ? model.baseline / 10 : model.baseline,
        ),
      },
      {
        name: '候选',
        type: 'bar',
        barWidth: 7,
        itemStyle: { color: '#e95021', borderRadius: 4 },
        data: models.map((model) =>
          model.metricLabel === 'P95' ? model.metric / 10 : model.metric,
        ),
      },
    ],
  }
  return (
    <div role="img" aria-label="模型候选与基线指标对比条形图">
      <ReactEChartsCore
        echarts={echarts}
        option={option}
        style={{ height: 248, width: '100%' }}
        opts={{ renderer: 'svg' }}
      />
    </div>
  )
}

export function FeedbackMiniChart() {
  const matched = FEEDBACK_ROWS.filter((row) => row.matched).length
  const option: EChartsOption = {
    backgroundColor: 'transparent',
    radar: {
      center: ['50%', '52%'],
      radius: '70%',
      indicator: [
        { name: 'Top-1', max: 100 },
        { name: 'Top-3', max: 100 },
        { name: '校准', max: 100 },
        { name: '证据', max: 100 },
        { name: '覆盖', max: 100 },
      ],
      axisName: { color: '#6c7581', fontSize: 11 },
      splitLine: { lineStyle: { color: '#e7eaec' } },
      splitArea: { areaStyle: { color: ['#fff', '#fafbfb'] } },
      axisLine: { lineStyle: { color: '#e7eaec' } },
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            value: [69, 86, 82, 91, 94],
            areaStyle: { color: 'rgba(233,80,33,.14)' },
            lineStyle: { color: '#e95021', width: 2 },
            itemStyle: { color: '#e95021' },
            symbolSize: 4,
          },
        ],
      },
    ],
    graphic: [
      {
        type: 'text',
        left: 'center',
        bottom: 2,
        style: {
          text: `${matched}/${FEEDBACK_ROWS.length} 个 Top-1 匹配`,
          fill: '#868e98',
          fontSize: 11,
        },
      },
    ],
  }
  return (
    <div role="img" aria-label="赛后预测反馈质量雷达图">
      <ReactEChartsCore
        echarts={echarts}
        option={option}
        style={{ height: 226, width: '100%' }}
        opts={{ renderer: 'svg' }}
      />
    </div>
  )
}
