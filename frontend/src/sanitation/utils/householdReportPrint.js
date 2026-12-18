// Print sizes for the Household Report & Analytics charts (R1c).
//
// Chart.js draws each canvas at its on-screen size, and browsers fire "beforeprint" before the
// print stylesheet is applied, so a plain chart.resize() there still measures the screen layout and
// the printed chart spills out of its card. Instead every chart is redrawn at an explicit size that
// matches its printed card; "afterprint" gives it back its screen size.
//
// These numbers must match the print rules in HouseholdReportAnalytics.css:
//   @page household-report { size: A4 portrait; margin: 12mm }  -> 186 mm printable width
//   .household-report-page: 2px side padding, so card borders are not clipped at the page edge
//   report cards: 14px side padding + 1px border; insight grid: 2 columns, 12px gap
//   .hh-chart-container: 250px; .hh-donut-container: 240px

const MM_PER_INCH = 25.4;
const CSS_PX_PER_INCH = 96;

export const PRINT_CONTENT_WIDTH = Math.floor(((210 - 2 * 12) / MM_PER_INCH) * CSS_PX_PER_INCH);
export const PRINT_PAGE_EDGE = 2;
export const PRINT_CARD_INSET = 2 * (14 + 1);
export const PRINT_GRID_GAP = 12;
export const PRINT_CHART_HEIGHT = { bar: 250, donut: 240 };
export const PRINT_DEVICE_PIXEL_RATIO = 2;

const FALLBACK_INSIGHT_HEIGHT = 200;
const PRINT_REPORT_WIDTH = PRINT_CONTENT_WIDTH - 2 * PRINT_PAGE_EDGE;

export function chartPrintSize(canvas) {
  if (canvas.closest(".household-insights-grid")) {
    const container = canvas.parentElement;
    const height = container?.clientHeight || parseFloat(container?.style.height) || FALLBACK_INSIGHT_HEIGHT;
    return {
      width: Math.floor((PRINT_REPORT_WIDTH - PRINT_GRID_GAP) / 2) - PRINT_CARD_INSET,
      height,
    };
  }
  return {
    width: PRINT_REPORT_WIDTH - PRINT_CARD_INSET,
    height: canvas.closest(".hh-donut-container") ? PRINT_CHART_HEIGHT.donut : PRINT_CHART_HEIGHT.bar,
  };
}

function eachChart(root, getChart, callback) {
  if (!root) return;
  root.querySelectorAll("canvas").forEach((canvas) => {
    const chart = getChart(canvas);
    if (chart) callback(chart, canvas);
  });
}

// Saved screen pixel ratio per chart, so repeated beforeprint events cannot lose it.
const screenRatios = new WeakMap();

export function prepareChartsForPrint(root, getChart) {
  eachChart(root, getChart, (chart, canvas) => {
    if (!screenRatios.has(chart)) screenRatios.set(chart, chart.options.devicePixelRatio);
    chart.options.devicePixelRatio = PRINT_DEVICE_PIXEL_RATIO;
    const { width, height } = chartPrintSize(canvas);
    chart.stop();
    chart.resize(width, height);
    chart.update("none");
  });
}

export function restoreChartsAfterPrint(root, getChart) {
  eachChart(root, getChart, (chart) => {
    if (screenRatios.has(chart)) {
      chart.options.devicePixelRatio = screenRatios.get(chart);
      screenRatios.delete(chart);
    }
    chart.stop();
    chart.resize();
    chart.update("none");
  });
}
