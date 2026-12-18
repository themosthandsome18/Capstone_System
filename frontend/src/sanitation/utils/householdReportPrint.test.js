import {
  PRINT_CHART_HEIGHT,
  PRINT_CONTENT_WIDTH,
  PRINT_DEVICE_PIXEL_RATIO,
  chartPrintSize,
  prepareChartsForPrint,
  restoreChartsAfterPrint,
} from "./householdReportPrint";

// R1c: Chart.js draws at the screen size; before printing every chart is redrawn at the width of
// its printed card (A4 portrait, 12 mm margins) so nothing spills out of its card.
function buildReport() {
  document.body.innerHTML = `
    <div class="household-report-page">
      <section class="household-report-card"><div class="hh-chart-container"><canvas id="bar"></canvas></div></section>
      <section class="household-report-card"><div class="hh-chart-container hh-donut-container"><canvas id="donut"></canvas></div></section>
      <div class="household-insights-grid">
        <div class="sanitary-question-item"><div style="height: 294px"><canvas id="insight"></canvas></div></div>
      </div>
      <canvas id="no-chart"></canvas>
    </div>`;
  return document.querySelector(".household-report-page");
}

function fakeChart() {
  return { options: {}, stop: jest.fn(), resize: jest.fn(), update: jest.fn() };
}

test("the printable width is A4 portrait minus 12 mm margins (186 mm at 96 px per inch)", () => {
  expect(PRINT_CONTENT_WIDTH).toBe(702);
});

test("full-width report charts get the printed card width and a fixed print height", () => {
  const root = buildReport();
  expect(chartPrintSize(root.querySelector("#bar"))).toEqual({ width: 668, height: PRINT_CHART_HEIGHT.bar });
  expect(chartPrintSize(root.querySelector("#donut"))).toEqual({ width: 668, height: PRINT_CHART_HEIGHT.donut });
});

test("insight charts get half the printed width (two cards per row) and keep their own height", () => {
  const root = buildReport();
  expect(chartPrintSize(root.querySelector("#insight"))).toEqual({ width: 313, height: 294 });
});

test("before print every chart is resized to its print size at a sharper pixel ratio", () => {
  const root = buildReport();
  const charts = new Map(["bar", "donut", "insight"].map((id) => [root.querySelector(`#${id}`), fakeChart()]));
  prepareChartsForPrint(root, (canvas) => charts.get(canvas));
  const [bar, donut, insight] = [...charts.values()];
  expect(bar.resize).toHaveBeenCalledWith(668, PRINT_CHART_HEIGHT.bar);
  expect(donut.resize).toHaveBeenCalledWith(668, PRINT_CHART_HEIGHT.donut);
  expect(insight.resize).toHaveBeenCalledWith(313, 294);
  charts.forEach((chart) => {
    expect(chart.options.devicePixelRatio).toBe(PRINT_DEVICE_PIXEL_RATIO);
    expect(chart.update).toHaveBeenCalledWith("none");
  });
});

test("after print every chart goes back to its screen size and pixel ratio", () => {
  const root = buildReport();
  const chart = fakeChart();
  chart.options.devicePixelRatio = 1.25;
  const getChart = (canvas) => (canvas.id === "bar" ? chart : undefined);
  prepareChartsForPrint(root, getChart);
  prepareChartsForPrint(root, getChart); // a second beforeprint must not lose the saved ratio
  chart.resize.mockClear();
  restoreChartsAfterPrint(root, getChart);
  expect(chart.resize).toHaveBeenCalledWith();
  expect(chart.options.devicePixelRatio).toBe(1.25);
});

test("canvases without a chart and a missing report are ignored", () => {
  const root = buildReport();
  expect(() => prepareChartsForPrint(root, () => undefined)).not.toThrow();
  expect(() => prepareChartsForPrint(null, () => undefined)).not.toThrow();
  expect(() => restoreChartsAfterPrint(null, () => undefined)).not.toThrow();
});
