import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import HouseholdReportAnalytics from "./HouseholdReportAnalytics";

// R1b: the "Sanitation Infrastructure by Barangay" table pages surveyed barangays 10 at a time and
// folds every barangay with no survey into one collapsible block. Print shows everything.
let mockRecords;
let mockBarangays;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdRecords: mockRecords, loading: false, reportData: { questionAnswers: [] },
  barangays: mockBarangays.map((name) => ({ name })),
  householdReady: true, householdStatus: "success", householdError: "", reloadHouseholds: jest.fn(),
}) }));
jest.mock("react-chartjs-2", () => ({ Bar: () => <pre />, Doughnut: () => <pre /> }));

let nextId = 1;
const household = (barangay, status, answers = {}) => ({
  id: nextId, household_code: `SYN-${nextId}`, household_head: `Synthetic ${nextId++}`, barangay, status,
  toilet_type: "water_sealed", water_level: "level_3", waste_disposal: "collected", ...answers,
});
// Twelve surveyed barangays, 12 households each; the i-th has 12 - i Needs Assistance households,
// so the default order is exactly this list.
const SURVEYED = ["Lucutan", "Alitap", "Abo-abo", "Bagong Bayan", "Baao", "Bato", "Daungan",
  "Concepcion", "Liwayway", "Mabato", "Macasin", "Rizaliana"];
const surveyedRecords = (names) => names.flatMap((name, index) =>
  Array.from({ length: 12 }, (_, n) => household(name, n < 12 - index ? "violation" : "good_standing")));
const NO_SURVEY = ["Santol", "Tapucan", "Polo"];

beforeEach(() => { mockRecords = surveyedRecords(SURVEYED); mockBarangays = [...SURVEYED, ...NO_SURVEY]; });

const card = () => screen.getByRole("heading", { name: "Sanitation Infrastructure by Barangay" }).closest("section");
const bodyRows = () => within(card()).getAllByRole("row").slice(1);
const shownRows = () => bodyRows().filter((row) => !row.classList.contains("brgy-off-page"));
const names = (rows) => rows.map((row) => within(row).getAllByRole("button")[0].textContent.replace(/\s*→\s*$/, "").trim());
const pager = () => within(card()).getByRole("navigation", { name: /barangay pages/i });

test("11+ surveyed barangays: 10 per page, Previous / Next and a Showing line", () => {
  render(<HouseholdReportAnalytics />);
  expect(names(shownRows())).toEqual(SURVEYED.slice(0, 10));
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
  expect(within(pager()).getByRole("button", { name: /previous page/i })).toBeDisabled();
  fireEvent.click(within(pager()).getByRole("button", { name: /next page/i }));
  expect(names(shownRows())).toEqual(SURVEYED.slice(10));
  expect(pager()).toHaveTextContent("Showing 11–12 of 12");
  expect(within(pager()).getByRole("button", { name: /next page/i })).toBeDisabled();
  fireEvent.click(within(pager()).getByRole("button", { name: /previous page/i }));
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
});

test("10 or fewer surveyed barangays: one page, no Previous / Next", () => {
  mockRecords = surveyedRecords(SURVEYED.slice(0, 10));
  render(<HouseholdReportAnalytics />);
  expect(shownRows()).toHaveLength(10);
  expect(pager()).toHaveTextContent("Showing 1–10 of 10");
  expect(within(pager()).queryByRole("button")).toBeNull();
});

test("changing the sort returns to page 1", () => {
  render(<HouseholdReportAnalytics />);
  fireEvent.click(within(pager()).getByRole("button", { name: /next page/i }));
  fireEvent.change(screen.getByLabelText("Sort barangays"), { target: { value: "name" } });
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
  expect(names(shownRows())[0]).toBe("Abo-abo");
});

test("changing the barangay filter returns to page 1", () => {
  render(<HouseholdReportAnalytics />);
  fireEvent.click(within(pager()).getByRole("button", { name: /next page/i }));
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "Lucutan" } });
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "all" } });
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
});

test("barangays with no survey are one collapsed block, not rows; Show lists them as links", () => {
  render(<HouseholdReportAnalytics />);
  expect(bodyRows()).toHaveLength(12);
  expect(within(card()).queryAllByText("No survey yet")).toHaveLength(0);
  const toggle = within(card()).getByRole("button", { name: /show the 3 barangays with no survey yet/i });
  expect(within(card()).getByText("3 barangays with no survey yet")).toBeInTheDocument();
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(within(card()).queryByRole("button", { name: "Filter by Brgy. Santol" })).toBeNull();

  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(toggle).toHaveAccessibleName(/hide the 3 barangays with no survey yet/i);
  const chips = within(document.getElementById(toggle.getAttribute("aria-controls"))).getAllByRole("button");
  expect(chips.map((chip) => chip.textContent)).toEqual(["Polo", "Santol", "Tapucan"]);
  fireEvent.click(within(card()).getByRole("button", { name: "Filter by Brgy. Santol" }));
  expect(screen.getByLabelText(/Filter by Barangay/)).toHaveValue("Santol");
});

test("one barangay with no survey reads in the singular", () => {
  mockBarangays = [...SURVEYED, "Santol"];
  render(<HouseholdReportAnalytics />);
  expect(within(card()).getByText("1 barangay with no survey yet")).toBeInTheDocument();
});

test("print gets every surveyed row and the no-survey names on one line", () => {
  render(<HouseholdReportAnalytics />);
  expect(names(bodyRows())).toEqual(SURVEYED);
  // Rows of other pages stay in the document; only screen CSS hides them.
  expect(bodyRows().slice(10).every((row) => row.classList.contains("brgy-off-page"))).toBe(true);
  const line = card().querySelector(".brgy-print-only");
  expect(line).toHaveTextContent("No survey yet: Polo, Santol, Tapucan");
});

test("guard: Safe Toilet, Piped Water and Proper Waste read their own answers", () => {
  mockRecords = [
    household("Polo", "for_completion", { toilet_type: "pit_latrine", water_level: "level_1", waste_disposal: "collected" }),
    household("Polo", "violation", { toilet_type: "none", water_level: "level_3", waste_disposal: "burned" }),
    household("Polo", "for_completion", { toilet_type: "pour_flush", water_level: "level_1", waste_disposal: "composted" }),
    household("Polo", "good_standing", { toilet_type: "water_sealed", water_level: "level_2", waste_disposal: "collected" }),
  ];
  mockBarangays = ["Polo"];
  render(<HouseholdReportAnalytics />);
  const [row] = bodyRows();
  expect(row.cells[2]).toHaveTextContent("3 (75%)");
  expect(row.cells[3]).toHaveTextContent("2 (50%)");
  expect(row.cells[4]).toHaveTextContent("3 (75%)");
});
