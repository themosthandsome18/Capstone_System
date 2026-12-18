import React from "react";
import "@testing-library/jest-dom";
import { render, screen, within } from "@testing-library/react";
import { Chart as ChartJS } from "chart.js";
import HouseholdReportAnalytics from "./HouseholdReportAnalytics";

// R1c: print layout of Household Report & Analytics. CSS media rules cannot run in jsdom, so these
// tests pin the markup the print stylesheet relies on and the beforeprint / afterprint chart hooks.
let mockRecords;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdRecords: mockRecords, loading: false,
  reportData: { questionAnswers: [{ id: "barangay_risk", answer: "Lucutan leads with 3 of 5 establishments.",
    chart_data: [{ name: "Lucutan", total: 3 }] }] },
  barangays: [{ name: "Lucutan" }, { name: "Alitap" }, { name: "Polo" }],
  householdReady: true, householdStatus: "success", householdError: "", reloadHouseholds: jest.fn(),
}) }));
jest.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Doughnut: () => <canvas /> }));

let nextId = 1;
const household = (barangay, status, answers = {}) => ({
  id: nextId, household_code: `SYN-${nextId}`, household_head: `Synthetic ${nextId++}`, barangay, status,
  toilet_type: "water_sealed", water_level: "level_3", waste_disposal: "collected", ...answers,
});

beforeEach(() => {
  mockRecords = [
    ...Array.from({ length: 9 }, () => household("Lucutan", "violation", { toilet_type: "none" })),
    household("Lucutan", "good_standing"),
    household("Alitap", "good_standing"),
  ];
});
afterEach(() => jest.restoreAllMocks());

const page = () => document.querySelector(".household-report-page");
const infraCard = () => screen.getByRole("heading", { name: "Sanitation Infrastructure by Barangay" }).closest("section");

test("the signature block is the last thing in the report, after Household Insights & Actionables", () => {
  render(<HouseholdReportAnalytics />);
  const signatures = page().querySelector(".household-print-signatures");
  expect(page().lastElementChild).toBe(signatures);
  const insights = screen.getByRole("heading", { name: /Household Insights & Actionables/ });
  expect(insights.compareDocumentPosition(signatures) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(signatures).getByText("Sanitary Inspector / Encoder")).toBeInTheDocument();
  expect(within(signatures).getByText("Dr. Municipal Health Officer")).toBeInTheDocument();
});

test("the official print header stays first and is marked print-only", () => {
  render(<HouseholdReportAnalytics />);
  expect(page().firstElementChild).toHaveClass("household-print-header");
  expect(page().firstElementChild).toHaveTextContent("REPUBLIC OF THE PHILIPPINES");
  expect(page().firstElementChild).toHaveTextContent("DATE GENERATED:");
});

test("the breakdown table keeps its header row in a thead (repeated on each printed page)", () => {
  render(<HouseholdReportAnalytics />);
  const table = infraCard().querySelector("table.infra-table");
  const headerCells = table.querySelectorAll(":scope > thead > tr > th");
  expect([...headerCells].map((th) => th.textContent)).toEqual([
    "Barangay", "Total Households", "Safe Toilet", "Piped Water", "Proper Waste", "Status Breakdown",
  ]);
  expect(table.querySelectorAll("tbody th")).toHaveLength(0);
  expect(table.querySelectorAll("tbody tr")).toHaveLength(2);
});

test("section headings are marked to stay with the content that follows them", () => {
  render(<HouseholdReportAnalytics />);
  expect(infraCard().querySelector(".infra-card-header")).toHaveClass("hh-print-keep-with-next");
  expect(screen.getByRole("heading", { name: /Household Insights & Actionables/ }))
    .toHaveClass("hh-print-keep-with-next");
});

test("each count and percentage is one unbreakable value, e.g. \"0 (0%)\"", () => {
  render(<HouseholdReportAnalytics />);
  const lucutan = within(infraCard()).getAllByRole("row")
    .find((row) => row.textContent.includes("Lucutan"));
  const values = [...lucutan.querySelectorAll(".infra-progress-value")].map((el) => el.textContent);
  expect(values).toEqual(["1 (10%)", "10 (100%)", "10 (100%)"]);
});

test("beforeprint resizes every chart to its printed card; afterprint restores the screen size", () => {
  const charts = new Map();
  jest.spyOn(ChartJS, "getChart").mockImplementation((canvas) => {
    if (!charts.has(canvas)) {
      charts.set(canvas, { options: {}, stop: jest.fn(), resize: jest.fn(), update: jest.fn() });
    }
    return charts.get(canvas);
  });
  render(<HouseholdReportAnalytics />);
  const barCanvas = page().querySelector(".household-report-card .hh-chart-container:not(.hh-donut-container) canvas");
  const donutCanvas = page().querySelector(".household-report-card .hh-donut-container canvas");
  const insightCanvas = page().querySelector(".household-insights-grid canvas");
  expect(barCanvas && donutCanvas && insightCanvas).toBeTruthy();

  window.dispatchEvent(new Event("beforeprint"));
  expect(charts.get(barCanvas).resize).toHaveBeenCalledWith(668, 250);
  expect(charts.get(donutCanvas).resize).toHaveBeenCalledWith(668, 240);
  expect(charts.get(insightCanvas).resize).toHaveBeenCalledWith(313, expect.any(Number));

  window.dispatchEvent(new Event("afterprint"));
  expect(charts.get(barCanvas).resize).toHaveBeenLastCalledWith();
  expect(charts.get(donutCanvas).resize).toHaveBeenLastCalledWith();
});
