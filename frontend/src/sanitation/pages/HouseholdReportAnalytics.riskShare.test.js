import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import HouseholdReportAnalytics from "./HouseholdReportAnalytics";

// Report & Analytics: "Households per Barangay" as 100% stacked shares, highest Needs
// Assistance share first; the breakdown table sorted the same way by default. Synthetic data only.
let mockRecords;
let mockBarProps;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdRecords: mockRecords, loading: false, reportData: { questionAnswers: [] },
  barangays: ["Bagong Bayan", "Abo-abo", "Alitap", "Baao", "Bato", "Polo", "Tapucan", "Santol"]
    .map((name) => ({ name })),
  householdReady: true, householdStatus: "success", householdError: "", reloadHouseholds: jest.fn(),
}) }));
jest.mock("react-chartjs-2", () => ({
  // Other Bar charts on the page (insight answers) render too: keep "Households per Barangay".
  Bar: (props) => {
    if (props.data?.datasets?.length === 3) mockBarProps = props;
    return <pre data-testid="bar-chart" />;
  },
  Doughnut: () => <pre data-testid="doughnut-chart" />,
}));

let nextId = 1;
const many = (barangay, status, count) => Array.from({ length: count }, () => ({
  id: nextId, household_code: `SYN-${nextId}`, household_head: `Synthetic ${nextId++}`, barangay, status,
  toilet_type: "water_sealed", water_level: "level_3", waste_disposal: "collected",
}));
const records = [
  ...many("Bagong Bayan", "violation", 5), ...many("Bagong Bayan", "for_completion", 3),
  ...many("Bagong Bayan", "good_standing", 4),
  ...many("Abo-abo", "violation", 1), ...many("Abo-abo", "good_standing", 1),
  ...many("Alitap", "violation", 2), ...many("Alitap", "good_standing", 2),
  ...many("Baao", "violation", 1), ...many("Baao", "for_completion", 1), ...many("Baao", "good_standing", 1),
  ...many("Bato", "violation", 1), ...many("Bato", "good_standing", 2),
  ...many("Polo", "good_standing", 2),
];
const ORDER = ["Alitap", "Abo-abo", "Bagong Bayan", "Baao", "Bato", "Polo"];

beforeEach(() => { mockRecords = records; mockBarProps = undefined; });

test("chart is 100% stacked by status, sorted by Needs Assistance share", () => {
  render(<HouseholdReportAnalytics />);
  const { data, options } = mockBarProps;
  expect(data.labels).toEqual(ORDER);
  expect(data.datasets.map((set) => set.label)).toEqual(["Needs Assistance", "For Compliance", "Good Standing"]);
  data.labels.forEach((_, index) => {
    expect(data.datasets.reduce((sum, set) => sum + set.data[index], 0)).toBeCloseTo(100, 5);
  });
  expect(data.datasets[0].data[2]).toBeCloseTo((5 / 12) * 100, 5);
  expect(options.scales.x.stacked).toBe(true);
  expect(options.scales.y.stacked).toBe(true);
  expect(options.scales.y.max).toBe(100);
  expect(options.scales.y.ticks.callback(50)).toBe("50%");
});

test("tooltips show the whole percent and the household counts", () => {
  render(<HouseholdReportAnalytics />);
  const { data, options } = mockBarProps;
  const label = options.plugins.tooltip.callbacks.label;
  const index = data.labels.indexOf("Bagong Bayan");
  expect(label({ dataset: data.datasets[0], datasetIndex: 0, dataIndex: index, parsed: { y: data.datasets[0].data[index] } }))
    .toBe(" Needs Assistance: 42% (5 of 12 households)");
  expect(label({ dataset: data.datasets[1], datasetIndex: 1, dataIndex: index, parsed: { y: data.datasets[1].data[index] } }))
    .toBe(" For Compliance: 25% (3 of 12 households)");
});

test("barangays with no survey are not plotted", () => {
  render(<HouseholdReportAnalytics />);
  expect(mockBarProps.data.labels).not.toContain("Tapucan");
  expect(mockBarProps.data.labels).not.toContain("Santol");
});

const table = () => screen.getByRole("heading", { name: "Sanitation Infrastructure by Barangay" })
  .closest("section").querySelector("tbody");
const tableNames = () => [...table().querySelectorAll("tr")].map((row) => row.cells[0].textContent.replace(/\s*→\s*$/, "").trim());

test("breakdown table is sorted by Needs Assistance share by default; no-survey barangays get no row", () => {
  render(<HouseholdReportAnalytics />);
  // R1b: no-survey barangays are one collapsed block after the table (see barangayPaging tests).
  expect(tableNames()).toEqual(ORDER);
  expect(screen.getByText("2 barangays with no survey yet")).toBeInTheDocument();
  // The existing percentages stay.
  const bagong = [...table().querySelectorAll("tr")].find((row) => row.textContent.includes("Bagong Bayan"));
  expect(within(bagong).getAllByText("12 (100%)")).toHaveLength(3);
  expect(bagong.querySelector(".hh-seg-risk")).toHaveAttribute("title", "Needs Assistance: 5 (42%)");
});

test("the table can still be sorted by name or by number of households", () => {
  render(<HouseholdReportAnalytics />);
  fireEvent.change(screen.getByLabelText("Sort barangays"), { target: { value: "name" } });
  expect(tableNames()).toEqual(["Abo-abo", "Alitap", "Baao", "Bagong Bayan", "Bato", "Polo"]);
  fireEvent.change(screen.getByLabelText("Sort barangays"), { target: { value: "total" } });
  expect(tableNames().slice(0, 2)).toEqual(["Bagong Bayan", "Alitap"]);
});

test("CSV export keeps its existing rows (surveyed barangays only, by name)", async () => {
  let blob; URL.createObjectURL = jest.fn((b) => { blob = b; return "blob:test"; }); URL.revokeObjectURL = jest.fn();
  const click = jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  render(<HouseholdReportAnalytics />);
  fireEvent.click(screen.getByRole("button", { name: "Export CSV" }));
  const csv = await new Promise((resolve) => { const r = new FileReader(); r.onload = () => resolve(r.result); r.readAsText(blob); });
  expect(csv.split("\n").slice(1).map((line) => JSON.parse(line.split(",")[0]))).toEqual(
    ["Abo-abo", "Alitap", "Baao", "Bagong Bayan", "Bato", "Polo"]);
  click.mockRestore();
});
