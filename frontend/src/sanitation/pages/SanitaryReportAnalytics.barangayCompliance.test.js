// Fix #21: "Compliance by Barangay" replaces "Permit Size Distribution" in the same card slot.
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import SanitaryReportAnalytics from "./SanitaryReportAnalytics";
import { useSanitationData } from "../context/SanitationDataContext";
import * as api from "../services/sanitationApi";
import { buildBarangayCompliance } from "../utils/barangayCompliance";

jest.mock("../context/SanitationDataContext");
jest.mock("../services/sanitationApi");

jest.mock("react-chartjs-2", () => ({
  Bar: ({ data, options }) => {
    const isBarangay = data.datasets.some((set) => set.label === "Good Standing");
    if (isBarangay) global.__lastBarangayOptions = options;
    return <pre data-testid={isBarangay ? "barangay-chart" : "type-chart"}>{JSON.stringify({
      labels: data.labels,
      datasets: data.datasets.map((set) => ({ label: set.label, data: set.data, color: set.backgroundColor })),
      chartLegend: options?.plugins?.legend?.display,
      autoSkip: options?.scales?.y?.ticks?.autoSkip,
      indexAxis: options?.indexAxis,
      stacked: [options?.scales?.x?.stacked, options?.scales?.y?.stacked],
    })}</pre>;
  },
  Doughnut: ({ data }) => <pre data-testid="doughnut">{JSON.stringify(data)}</pre>,
}));

const est = (id, barangay, compliance, permit = "active", extra = {}) => ({
  id, business_name: `Biz ${id}`, barangay, compliance_status: compliance, permit_status: permit,
  business_type: 1, business_type_name: "Restaurant", ...extra,
});

const sample = [
  est(1, "Brgy A", "good_standing"), est(2, "Brgy A", "good_standing"), est(3, "Brgy A", "violation"),
  est(4, "Brgy A", "for_completion", "no_permit"),
  est(5, "Brgy A", "violation", "active", { is_archived: true }),
  est(6, "Brgy B", "for_completion"), est(7, "Brgy B", "for_completion"), est(8, "Brgy B", "upcoming"),
  est(9, "Brgy C", "violation"), est(10, "Brgy C", "no_permit"), est(11, "Brgy C", "not_yet_inspected"),
  est(12, "Brgy D", "good_standing"),
  est(13, "Brgy E", "violation", "active", { is_archived: true }),
];

function mountWith(establishments, extra = {}) {
  useSanitationData.mockReturnValue({
    establishments, businessTypes: [{ id: 1, name: "Restaurant" }], barangays: [], loading: false, error: "",
    reportData: { summary: { totalEstablishments: establishments.length }, byType: [{ id: 1, name: "Restaurant", total: 5, sp: 3, large: 2, violators: 1 }], questionAnswers: [] },
    inspections: [], refreshReportData: jest.fn().mockResolvedValue({}), ...extra,
  });
  return render(<SanitaryReportAnalytics />);
}

const card = () => screen.getByRole("heading", { name: "Compliance by Barangay" }).closest("section");
const chart = () => JSON.parse(within(card()).getByTestId("barangay-chart").textContent);
const series = (name) => chart().datasets.find((set) => set.label === name).data;

beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationEstablishments.mockResolvedValue([]);
  api.fetchSanitationInspections.mockResolvedValue([]);
  api.fetchSanitationRenewals.mockResolvedValue({ rows: [] });
  window.print = jest.fn();
});

describe("placement", () => {
  test("Permit Size Distribution is gone", () => {
    mountWith(sample);
    expect(screen.queryByText("Permit Size Distribution")).toBeNull();
    expect(document.querySelector(".permit-distribution-visual")).toBeNull();
    expect(document.querySelector(".permit-size-row")).toBeNull();
    expect(screen.queryByText("No permit size data.")).toBeNull();
  });

  test("the new chart is in the right-hand slot beside Establishments per Type", () => {
    mountWith(sample);
    const grid = document.querySelector(".sanitary-report-chart-grid");
    expect(grid.children).toHaveLength(2);
    expect(grid.children[0]).toHaveTextContent("Establishments per Type");
    expect(grid.children[1]).toBe(card());
    expect(card()).toHaveClass("sanitary-report-card", "pie-chart-card");
    expect(card()).toHaveTextContent("Where establishments need attention, by barangay.");
  });
});

describe("the chart", () => {
  test("is a horizontal stacked bar that labels every barangay, with the legend below it", () => {
    mountWith(sample);
    expect(chart().indexAxis).toBe("y");
    expect(chart().stacked).toEqual([true, true]);
    expect(chart().autoSkip).toBe(false);
    const legend = within(card()).getByRole("list", { name: "Legend" });
    expect(within(legend).getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      ["Good Standing", "Upcoming", "For Completion", "Non-Compliant", "No Permit"]);
    expect(within(card()).getByTestId("barangay-chart").compareDocumentPosition(legend) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(chart().datasets.map((set) => set.label)).toEqual(
      ["Good Standing", "Upcoming", "For Completion", "Non-Compliant", "No Permit"]);
  });

  test("counts each barangay's segments; No Permit comes from permit status or compliance; archived are left out", () => {
    mountWith(sample);
    // Problem barangays first: A (1 violation + 1 no permit), C (same, fewer in total), then B, then D.
    expect(chart().labels).toEqual(["Brgy A", "Brgy C", "Brgy B", "Brgy D"]);
    expect(series("Good Standing")).toEqual([2, 0, 0, 1]);
    expect(series("Upcoming")).toEqual([0, 0, 1, 0]);
    expect(series("For Completion")).toEqual([0, 0, 2, 0]);
    expect(series("Non-Compliant")).toEqual([1, 1, 0, 0]);
    expect(series("No Permit")).toEqual([1, 1, 0, 0]);
    expect(chart().labels).not.toContain("Brgy E");
  });

  test("segments use the dashboard's colours", () => {
    mountWith(sample);
    const colours = Object.fromEntries(chart().datasets.map((set) => [set.label, set.color]));
    expect(colours).toEqual({
      "Good Standing": "#20a957", Upcoming: "#f7c318", "For Completion": "#ff8b21",
      "Non-Compliant": "#ef2222", "No Permit": "#6b7280",
    });
  });

  test("the tooltip shows each barangay's total, and what is not in a segment", () => {
    mountWith(sample);
    const footer = global.__lastBarangayOptions.plugins.tooltip.callbacks.footer;
    expect(footer([{ dataIndex: 0 }])).toContain("Total: 4 establishments");
    const forC = footer([{ dataIndex: 1 }]);
    expect(forC).toContain("Total: 3 establishments");
    expect(forC).toContain("Not yet inspected: 1");
  });

  test("shows the top 10 barangays with a note, and Show all reveals the rest", () => {
    const many = Array.from({ length: 12 }, (_, i) => est(100 + i, `Brgy ${String(i).padStart(2, "0")}`, i === 11 ? "violation" : "good_standing"));
    mountWith(many);
    expect(chart().labels).toHaveLength(10);
    expect(chart().labels[0]).toBe("Brgy 11");
    expect(card()).toHaveTextContent("Showing 10 of 12 barangays");
    fireEvent.click(within(card()).getByRole("button", { name: "Show all 12 barangays" }));
    expect(chart().labels).toHaveLength(12);
    fireEvent.click(within(card()).getByRole("button", { name: "Show top 10" }));
    expect(chart().labels).toHaveLength(10);
  });

  test("no toggle when there are 10 barangays or fewer", () => {
    mountWith(sample);
    expect(within(card()).queryByRole("button")).toBeNull();
  });

  test("empty state", () => {
    mountWith([]);
    expect(card()).toHaveTextContent("No establishments yet");
    expect(within(card()).queryByTestId("barangay-chart")).toBeNull();
  });

  test("archived establishments alone count as empty", () => {
    mountWith([est(1, "Brgy A", "violation", "active", { is_archived: true })]);
    expect(card()).toHaveTextContent("No establishments yet");
  });
});

describe("the page filters apply", () => {
  const pick = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  test("Barangay", () => {
    mountWith(sample);
    pick("Barangay", "Brgy B");
    expect(chart().labels).toEqual(["Brgy B"]);
    expect(series("For Completion")).toEqual([2]);
  });

  test("Compliance Status", () => {
    mountWith(sample);
    pick("Compliance Status", "violation");
    expect(chart().labels).toEqual(["Brgy A", "Brgy C"]);
    expect(series("Non-Compliant")).toEqual([1, 1]);
    expect(series("Good Standing")).toEqual([0, 0]);
  });

  test("Permit Status", () => {
    mountWith(sample);
    pick("Permit Status", "no_permit");
    expect(chart().labels).toEqual(["Brgy A"]);
    expect(series("No Permit")).toEqual([1]);
  });

  test("Business Type", () => {
    mountWith([...sample, est(20, "Brgy Z", "violation", "active", { business_type: 2, business_type_name: "Hotel" })],
      { businessTypes: [{ id: 1, name: "Restaurant" }, { id: 2, name: "Hotel" }] });
    pick("Business Type", "2");
    expect(chart().labels).toEqual(["Brgy Z"]);
  });

  test("Reset brings every barangay back", () => {
    mountWith(sample);
    pick("Barangay", "Brgy B");
    fireEvent.click(screen.getByRole("button", { name: /Reset/ }));
    expect(chart().labels).toEqual(["Brgy A", "Brgy C", "Brgy B", "Brgy D"]);
  });

  test("a filter with no match shows the empty state", () => {
    mountWith(sample);
    pick("Barangay", "Brgy D");
    pick("Compliance Status", "violation");
    expect(card()).toHaveTextContent("No establishments yet");
  });
});

describe("buildBarangayCompliance", () => {
  test("puts a record with no barangay under Unspecified and keeps unknown compliance out of the segments", () => {
    const rows = buildBarangayCompliance([est(1, "", "good_standing"), est(2, "Brgy A", "something_new")]);
    expect(rows.map((row) => row.barangay).sort()).toEqual(["Brgy A", "Unspecified"]);
    const a = rows.find((row) => row.barangay === "Brgy A");
    expect(a.total).toBe(1);
    expect(a.goodStanding + a.upcoming + a.forCompletion + a.violation + a.noPermit).toBe(0);
  });
});
