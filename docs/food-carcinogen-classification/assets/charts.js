// 图表初始化：分组构成 + 全库对比
(function () {
  var style = getComputedStyle(document.documentElement);
  var accent = style.getPropertyValue('--accent').trim();
  var accent2 = style.getPropertyValue('--accent2').trim();
  var ink = style.getPropertyValue('--ink').trim();
  var muted = style.getPropertyValue('--muted').trim();
  var rule = style.getPropertyValue('--rule').trim();
  var bg2 = style.getPropertyValue('--bg2').trim();
  var g1 = style.getPropertyValue('--g1').trim();
  var g2a = style.getPropertyValue('--g2a').trim();
  var g2b = style.getPropertyValue('--g2b').trim();
  var g3 = style.getPropertyValue('--g3').trim();

  var GROUP_COLORS = { '1': g1, '2A': g2a, '2B': g2b, '3': g3 };
  var ORDER = ['1', '2A', '2B', '3'];

  // --- 六组数据（来自 IARC 官方名录筛选，逐条校验） ---
  var groups = [
    { name: '膳食暴露情境本身', short: '膳食情境', vals: { '1': 9, '2A': 4, '2B': 1, '3': 2 } },
    { name: '天然食物成分与植物生物碱', short: '天然成分', vals: { '1': 3, '2A': 1, '2B': 20, '3': 22 } },
    { name: '加工过程生成物', short: '加工生成物', vals: { '1': 1, '2A': 8, '2B': 16, '3': 10 } },
    { name: '环境与污染物残留', short: '污染物残留', vals: { '1': 10, '2A': 7, '2B': 12, '3': 14 } },
    { name: '食品添加剂与加工助剂', short: '添加剂', vals: { '1': 2, '2A': 0, '2B': 13, '3': 19 } },
    { name: '包装与加工设备迁移物', short: '包装迁移', vals: { '1': 7, '2A': 8, '2B': 16, '3': 4 } },
  ];

  // --- Chart 1: 分组分级构成（堆叠横向条形） ---
  var el1 = document.getElementById('chart-groups');
  if (el1) {
    var c1 = echarts.init(el1, null, { renderer: 'svg' });
    var series = ORDER.map(function (g) {
      return {
        name: g + ' 类',
        type: 'bar',
        stack: 'total',
        barMaxWidth: 30,
        itemStyle: { color: GROUP_COLORS[g] },
        label: {
          show: true,
          position: 'inside',
          color: '#ffffff',
          fontSize: 11,
          fontWeight: 700,
          formatter: function (p) { return p.value > 0 ? p.value : ''; },
        },
        data: groups.map(function (r) { return r.vals[g]; }),
      };
    });
    c1.setOption({
      animation: false,
      grid: { top: 12, right: 16, bottom: 8, left: 118 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        appendToBody: true,
      },
      legend: {
        data: ORDER.map(function (g) { return g + ' 类'; }),
        top: 0,
        itemWidth: 12,
        itemHeight: 12,
        textStyle: { color: muted, fontSize: 12 },
      },
      xAxis: {
        type: 'value',
        name: '条目数',
        nameLocation: 'end',
        nameGap: 8,
        nameTextStyle: { color: muted, fontSize: 11 },
        axisLabel: { color: muted, fontSize: 11 },
        axisLine: { lineStyle: { color: rule } },
        splitLine: { lineStyle: { color: rule } },
      },
      yAxis: {
        type: 'category',
        data: groups.map(function (r) { return r.short; }),
        axisLabel: { color: ink, fontSize: 12 },
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false },
      },
      series: series,
    });
    window.addEventListener('resize', function () { c1.resize(); });
  }

  // --- Chart 2: 食品领域名录 vs IARC 全库 ---
  var el2 = document.getElementById('chart-compare');
  if (el2) {
    var c2 = echarts.init(el2, null, { renderer: 'svg' });
    // 全库 1061 条有效分级：1=135, 2A=99, 2B=329, 3=498
    var all = { '1': 135, '2A': 99, '2B': 329, '3': 498 };
    // 食品领域 209 条
    var food = { '1': 32, '2A': 28, '2B': 78, '3': 71 };
    var allTotal = 1061;
    var foodTotal = 209;

    var mkBar = function (label, src, total, color) {
      return {
        name: label,
        type: 'bar',
        barMaxWidth: 46,
        itemStyle: { color: color, borderRadius: [3, 3, 0, 0] },
        label: {
          show: true,
          position: 'top',
          color: ink,
          fontSize: 12,
          fontWeight: 700,
          formatter: function (p) { return p.value + '%'; },
        },
        data: ORDER.map(function (g) {
          return { value: +((src[g] / total) * 100).toFixed(1) };
        }),
      };
    };

    c2.setOption({
      animation: false,
      grid: { top: 44, right: 20, bottom: 8, left: 52 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        appendToBody: true,
        valueFormatter: function (v) { return v + '%'; },
      },
      legend: {
        data: ['食品领域名录（209 条）', 'IARC 全库（1,061 条）'],
        top: 0,
        itemWidth: 12,
        itemHeight: 12,
        textStyle: { color: muted, fontSize: 12 },
      },
      xAxis: {
        type: 'category',
        data: ORDER.map(function (g) { return g + ' 类'; }),
        axisLabel: { color: ink, fontSize: 12 },
        axisLine: { lineStyle: { color: rule } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        name: '占比',
        nameTextStyle: { color: muted, fontSize: 11 },
        axisLabel: { color: muted, fontSize: 11, formatter: '{value}%' },
        axisLine: { lineStyle: { color: rule } },
        splitLine: { lineStyle: { color: rule } },
      },
      series: [
        mkBar('食品领域名录（209 条）', food, foodTotal, accent),
        mkBar('IARC 全库（1,061 条）', all, allTotal, accent2),
      ],
    });
    window.addEventListener('resize', function () { c2.resize(); });
  }

  // --- Mermaid 初始化 ---
  if (typeof mermaid !== 'undefined') {
    mermaid.initialize({
      startOnLoad: true,
      theme: 'neutral',
      securityLevel: 'loose',
      fontFamily: "'Instrument Sans', 'PingFang SC', sans-serif",
    });
  }
})();
