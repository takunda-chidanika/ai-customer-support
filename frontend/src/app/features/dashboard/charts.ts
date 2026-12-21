import type { EChartsCoreOption } from 'echarts/core';

/** Chart palette from the site colours, checked with the dataviz validator (light surface):
 *  cobalt, amber, teal, violet in this fixed order. Amber is under 3:1 on white, so every
 *  chart also has a legend or labels, tooltips, and a table view. A trendline wears its series'
 *  colour, dashed, never a new hue. */
export const SERIES = ['#2448d4', '#c99a0e', '#00a08c', '#8250df'];
const INK = '#0b1a4a';
const INK_SOFT = '#434f7a';
const LINE = '#e3e8f6';
const FONT = 'DM Sans, system-ui, sans-serif';

const tooltip = {
  backgroundColor: '#081447',
  borderWidth: 0,
  textStyle: { color: '#fff', fontFamily: FONT, fontSize: 13 },
  extraCssText: 'border-radius:8px;box-shadow:0 12px 24px -12px rgba(8,20,71,.6);',
};
const axisLabel = { color: INK_SOFT, fontFamily: FONT, fontSize: 12 };
const legend = {
  top: 0,
  left: 0,
  itemWidth: 22,
  itemHeight: 10,
  textStyle: { color: INK_SOFT, fontFamily: FONT },
};

export interface LineSeries {
  name: string;
  data: (number | null)[];
  color: string;
  /** A trendline: dashed, no markers, drawn under the data. */
  trend?: boolean;
  area?: boolean;
  /** Name the line at its right end (used when lines sit well apart). */
  endLabel?: boolean;
}

/** Rolling rate: met / finished over the last `window` buckets, as a percentage. */
export function rollingRate(counts: { met: number; finished: number }[], window: number): (number | null)[] {
  return counts.map((_, i) => {
    const slice = counts.slice(Math.max(0, i - window + 1), i + 1);
    const finished = slice.reduce((sum, c) => sum + c.finished, 0);
    const met = slice.reduce((sum, c) => sum + c.met, 0);
    return finished ? Math.round((1000 * met) / finished) / 10 : null;
  });
}

/** Average of the last `window` known values at each point (a trailing moving average). */
export function movingAverage(values: (number | null)[], window: number): (number | null)[] {
  return values.map((_, i) => {
    const known = values.slice(Math.max(0, i - window + 1), i + 1).filter((v): v is number => v !== null);
    return known.length ? Math.round((known.reduce((a, b) => a + b, 0) / known.length) * 10) / 10 : null;
  });
}

/** One y-axis, always: two measures of different units get two charts. */
export function lineChart(
  labels: string[],
  series: LineSeries[],
  options: { unit?: string; max?: number; min?: number } = {},
): EChartsCoreOption {
  const format = (value: unknown) =>
    value === null || value === undefined || value === '-' ? 'no data' : `${value}${options.unit ?? ''}`;
  const showLegend = series.length > 1;
  return {
    textStyle: { fontFamily: FONT, color: INK },
    tooltip: {
      ...tooltip,
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: '#7280aa', type: 'dashed' } },
      valueFormatter: format,
    },
    legend: showLegend ? { ...legend, data: series.map((s) => s.name) } : undefined,
    grid: {
      left: 8,
      right: series.some((s) => s.endLabel) ? 96 : 16,
      top: showLegend ? 40 : 16,
      bottom: 8,
      containLabel: true,
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: labels,
      axisLabel: { ...axisLabel, hideOverlap: true },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: LINE } },
    },
    yAxis: {
      type: 'value',
      min: options.min ?? 0,
      max: options.max,
      axisLabel: { ...axisLabel, formatter: (v: number) => `${v}${options.unit ?? ''}` },
      splitLine: { lineStyle: { color: LINE } },
    },
    series: series.map((s) => ({
      name: s.name,
      type: 'line',
      data: s.data,
      smooth: s.trend ? 0.3 : false,
      // Sparse data: join the real points and mark each one, so a gap never reads as a value.
      connectNulls: true,
      showSymbol: !s.trend && s.data.some((v) => v === null),
      symbol: 'circle',
      symbolSize: 7,
      z: s.trend ? 1 : 2,
      lineStyle: { width: 2, color: s.color, type: s.trend ? 'dashed' : 'solid', opacity: s.trend ? 0.85 : 1 },
      itemStyle: { color: s.color, borderColor: '#fff', borderWidth: 2 },
      areaStyle: s.area ? { color: s.color, opacity: 0.1 } : undefined,
      emphasis: { focus: 'series' },
      endLabel: s.endLabel
        ? { show: true, formatter: '{a}', color: INK, fontFamily: FONT, fontSize: 12, distance: 6 }
        : undefined,
    })),
  };
}

export function barList(rows: { name: string; value: number }[], color = SERIES[0]): EChartsCoreOption {
  const sorted = [...rows].reverse();
  return {
    textStyle: { fontFamily: FONT, color: INK },
    tooltip: { ...tooltip, trigger: 'item' },
    grid: { left: 8, right: 36, top: 4, bottom: 4, containLabel: true },
    xAxis: { type: 'value', minInterval: 1, show: false },
    yAxis: {
      type: 'category',
      data: sorted.map((r) => r.name),
      axisLabel: { ...axisLabel, width: 150, overflow: 'truncate' },
      axisTick: { show: false },
      axisLine: { show: false },
    },
    series: [
      {
        type: 'bar',
        data: sorted.map((r) => r.value),
        barMaxWidth: 18,
        itemStyle: { color, borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: 'right', color: INK, fontFamily: FONT, fontWeight: 500 },
      },
    ],
  };
}
