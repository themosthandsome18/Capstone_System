import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import HouseholdRecords, { OFFICIAL_MAUBAN_BARANGAYS } from "./HouseholdRecords";

// R1b: "High Risk Households by Barangay" pages surveyed barangays 10 at a time and folds the
// barangays with no survey into one collapsible block. Synthetic data only.
let mockRecords;
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
  reloadHouseholds: jest.fn(), barangays: [], householdRecords: mockRecords,
  householdDashboardData: null, loading: false, error: null,
  createHousehold: jest.fn(), updateHousehold: jest.fn(),
}) }));

let nextId = 1;
const household = (barangay, status) => ({
  id: nextId, household_code: `SYN-${nextId}`, household_head: `Synthetic ${nextId++}`, barangay, status,
  toilet_type: "water_sealed", water_level: "level_3", waste_disposal: "collected", updated_at: "2026-12-01",
});
const SURVEYED = ["Lucutan", "Alitap", "Abo-abo", "Bagong Bayan", "Baao", "Bato", "Daungan",
  "Concepcion", "Liwayway", "Mabato", "Macasin", "Rizaliana"];
const surveyedRecords = (names) => names.flatMap((name, index) =>
  Array.from({ length: 12 }, (_, n) => household(name, n < 12 - index ? "violation" : "good_standing")));
const noSurveyCount = OFFICIAL_MAUBAN_BARANGAYS.length - SURVEYED.length;

beforeEach(() => { mockRecords = surveyedRecords(SURVEYED); });

const panel = () => screen.getByRole("heading", { name: /High Risk Households/ }).closest("section");
const items = () => within(panel()).queryAllByRole("listitem");
const shown = () => items().filter((item) => !item.classList.contains("brgy-off-page"));
const names = (list) => list.map((item) => item.querySelector("[data-barangay-name]").textContent);
const pager = () => within(panel()).getByRole("navigation", { name: /barangay pages/i });

test("11+ surveyed barangays: 10 per page with Previous / Next", () => {
  render(<HouseholdRecords />);
  expect(names(shown())).toEqual(SURVEYED.slice(0, 10));
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
  expect(within(pager()).getByRole("button", { name: /previous page/i })).toBeDisabled();
  fireEvent.click(within(pager()).getByRole("button", { name: /next page/i }));
  expect(names(shown())).toEqual(SURVEYED.slice(10));
  expect(pager()).toHaveTextContent("Showing 11–12 of 12");
  expect(within(pager()).getByRole("button", { name: /next page/i })).toBeDisabled();
});

test("10 or fewer surveyed barangays: one page, no Previous / Next", () => {
  mockRecords = surveyedRecords(SURVEYED.slice(0, 7));
  render(<HouseholdRecords />);
  expect(shown()).toHaveLength(7);
  expect(pager()).toHaveTextContent("Showing 1–7 of 7");
  expect(within(pager()).queryByRole("button")).toBeNull();
});

test("changing the barangay filter returns to page 1", () => {
  render(<HouseholdRecords />);
  fireEvent.click(within(pager()).getByRole("button", { name: /next page/i }));
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "Lucutan" } });
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "all" } });
  expect(pager()).toHaveTextContent("Showing 1–10 of 12");
  expect(names(shown())[0]).toBe("Lucutan");
});

test("no-survey barangays are one collapsed block; Show lists them as chips that filter", () => {
  render(<HouseholdRecords />);
  expect(items()).toHaveLength(12);
  expect(within(panel()).queryAllByText("No survey yet")).toHaveLength(0);
  expect(within(panel()).getByText(`${noSurveyCount} barangays with no survey yet`)).toBeInTheDocument();
  const toggle = within(panel()).getByRole("button",
    { name: new RegExp(`show the ${noSurveyCount} barangays with no survey yet`, "i") });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const chips = within(document.getElementById(toggle.getAttribute("aria-controls"))).getAllByRole("button");
  expect(chips).toHaveLength(noSurveyCount);
  expect(chips[0]).toHaveTextContent("Balaybalay");
  fireEvent.click(within(panel()).getByRole("button", { name: "Filter by Brgy. Tapucan" }));
  expect(screen.getByLabelText(/Filter by Barangay/)).toHaveValue("Tapucan");
});

test("print keeps every surveyed row and the no-survey names on one line", () => {
  render(<HouseholdRecords />);
  expect(names(items())).toEqual(SURVEYED);
  expect(items().slice(10).every((item) => item.classList.contains("brgy-off-page"))).toBe(true);
  expect(panel().querySelector(".brgy-print-only")).toHaveTextContent(/^No survey yet: Balaybalay, Cagbalete I, .*Tapucan$/);
});
