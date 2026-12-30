// Lake detail charts: data is rendered by the server into a JSON data attribute.
const chartHolder = document.getElementById("lake-chart-data");
if (chartHolder) {
  const charts = JSON.parse(chartHolder.dataset.charts || "[]");
  for (const chart of charts) {
    const element = document.getElementById(chart.id);
    if (!element) continue;
    const instance = echarts.init(element);
    instance.setOption({
      aria: { enabled: true, decal: { show: true } },
      xAxis: { type: "category" },
      yAxis: { type: "value" },
      series: [
        {
          name: chart.name,
          type: chart.type || "scatter",
          symbolSize: 7,
          data: chart.points,
        },
      ],
    });
  }
}
