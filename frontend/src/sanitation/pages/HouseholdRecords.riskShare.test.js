import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import HouseholdRecords, { OFFICIAL_MAUBAN_BARANGAYS } from "./HouseholdRecords";

// "High Risk Households by Barangay": Needs Assistance (status violation) as a share of each
// barangay's own surveyed households, highest first. Synthetic data only.
let mockRecords;
let mockDashboard;
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
  reloadHouseholds: jest.fn(), barangays: [{ name: "Synthetic Extra Barangay" }],
  householdRecords: mockRecords, householdDashboardData: mockDashboard, loading: false, error: null,
  createHousehold: jest.fn(), updateHousehold: jest.fn(),
}) }));

let nextId = 1;
const many = (barangay, status, count) => Array.from({ length: count }, () => ({
  id: nextId, household_code: `SYN-${nextId}`, household_head: `Synthetic ${nextId++}`, barangay, status,
  toilet_type: "water_sealed", water_level: "level_3", waste_disposal: "collected", updated_at: "2026-12-01",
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

beforeEach(() => { mockRecords = records; mockDashboard = null; });

const panel = () => screen.getByRole("heading", { name: /High Risk Households/ }).closest("section");
const rows = () => within(panel()).getAllByRole("listitem");
const rowFor = (name) => rows().find((row) => within(row).queryByText(name, { exact: true }));

test("each barangay shows its own Needs Assistance share and count, highest share first", () => {
  render(<HouseholdRecords />);
  const surveyed = rows().slice(0, 6);
  expect(surveyed.map((row) => row.querySelector("[data-barangay-name]").textContent)).toEqual(
    ["Alitap", "Abo-abo", "Bagong Bayan", "Baao", "Bato", "Polo"]);
  expect(rowFor("Bagong Bayan")).toHaveTextContent("42% · 5 of 12 households");
  expect(rowFor("Alitap")).toHaveTextContent("50% · 2 of 4 households");
  expect(rowFor("Abo-abo")).toHaveTextContent("50% · 1 of 2 households");
  expect(rowFor("Polo")).toHaveTextContent("0% · 0 of 2 households");
});

test("each surveyed row has a segmented bar: Needs Assistance / For Compliance / Good Standing", () => {
  render(<HouseholdRecords />);
  const segments = [...rowFor("Bagong Bayan").querySelectorAll("[data-segment]")];
  expect(segments.map((segment) => segment.getAttribute("data-segment")))
    .toEqual(["needs-assistance", "for-compliance", "good-standing"]);
  expect(segments.map((segment) => segment.getAttribute("title"))).toEqual([
    "Needs Assistance: 42% (5 of 12)", "For Compliance: 25% (3 of 12)", "Good Standing: 33% (4 of 12)"]);
  const widths = segments.map((segment) => parseFloat(segment.style.width));
  expect(widths.reduce((sum, width) => sum + width, 0)).toBeCloseTo(100, 5);
  // One legend for the whole panel, not one per row.
  expect(within(panel()).getAllByText("For Compliance", { selector: "[data-legend] *" })).toHaveLength(1);
});

// R1b: no-survey barangays are one collapsed block after the rows (see barangayPaging tests).
test("barangays with no surveyed household come after the rows, by name, never as 0%", () => {
  render(<HouseholdRecords />);
  expect(rows()).toHaveLength(6);
  const expectedEmpty = [...OFFICIAL_MAUBAN_BARANGAYS, "Synthetic Extra Barangay"]
    .filter((name) => !["Bagong Bayan", "Abo-abo", "Alitap", "Baao", "Bato", "Polo"].includes(name))
    .sort((a, b) => a.localeCompare(b));
  const toggle = within(panel()).getByRole("button", { name: /barangays with no survey yet/i });
  fireEvent.click(toggle);
  const chips = within(document.getElementById(toggle.getAttribute("aria-controls"))).getAllByRole("button");
  expect(chips.map((chip) => chip.textContent)).toEqual(expectedEmpty);
  chips.forEach((chip) => expect(chip.textContent).not.toMatch(/%/));
});

test("the Priority Area badge uses the top barangay's own total, not the municipal total", () => {
  render(<HouseholdRecords />);
  const badge = panel().querySelector(".risk-badge");
  expect(badge).toHaveTextContent("Brgy. Alitap");
  expect(badge).toHaveTextContent("50% · 2 of 4");
  expect(badge).not.toHaveTextContent(/of 26/);
});

test("no badge when no surveyed barangay has a Needs Assistance household", () => {
  mockRecords = many("Polo", "good_standing", 3);
  render(<HouseholdRecords />);
  expect(panel().querySelector(".risk-badge")).toBeNull();
  expect(rowFor("Polo")).toHaveTextContent("0% · 0 of 3 households");
});

test("one barangay selected keeps the existing single-barangay breakdown", () => {
  render(<HouseholdRecords />);
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "Bagong Bayan" } });
  expect(screen.getByRole("heading", { name: "High Risk Households (Brgy. Bagong Bayan)" })).toBeInTheDocument();
  expect(within(panel()).queryAllByRole("listitem")).toHaveLength(0);
  expect(panel().querySelector(".risk-badge")).toBeNull();
  expect(panel().querySelector('[data-count="violation"]')).toHaveTextContent("5");
  fireEvent.change(screen.getByLabelText(/Filter by Barangay/), { target: { value: "all" } });
  expect(rows()[0].querySelector("[data-barangay-name]")).toHaveTextContent("Alitap");
});

test("before records arrive, the server's per-barangay totals are ranked the same way", () => {
  mockRecords = [];
  mockDashboard = { summary: { totalHouseholds: 14 }, riskByBarangay: [
    { barangay: "Polo", total: 10, atRisk: 3, forCompletion: 2, goodStanding: 5 },
    { barangay: "Bato", total: 4, atRisk: 2, forCompletion: 0, goodStanding: 2 },
  ] };
  render(<HouseholdRecords />);
  expect(rows().slice(0, 2).map((row) => row.querySelector("[data-barangay-name]").textContent))
    .toEqual(["Bato", "Polo"]);
  expect(rowFor("Polo")).toHaveTextContent("30% · 3 of 10 households");
  expect(panel().querySelector(".risk-badge")).toHaveTextContent("50% · 2 of 4");
});
