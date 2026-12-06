/** Household Records: the location icon opens the GIS map on that household, and ?household=<id> opens its details. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import HouseholdRecords from "./HouseholdRecords";

const mockNavigate = jest.fn();
let mockRecords;
const record = (id, head) => ({ id, household_code: `HH-${id}`, household_head: head, barangay: "Abo-abo", address: "Original",
  male_count: 1, female_count: 1, total_members: 2, toilet_type: "water_sealed", septic_tank_type: "vault_sealed",
  water_source: "Deep well", water_level: "level_2", waste_disposal: "composted", status: "for_completion", remarks: "",
  latitude: 14.19, longitude: 121.73, last_survey_date: "2025-07-04" });

jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: jest.fn(), barangays: [], householdRecords: mockRecords, householdDashboardData: null,
    loading: false, error: null, createHousehold: jest.fn(), updateHousehold: jest.fn(),
  }),
}));

beforeEach(() => {
  mockRecords = [record(31, "Santos, Ana"), record(32, "Reyes, Ben")];
  mockNavigate.mockReset();
  window.history.pushState({}, "", "/sanitation/households");
});
afterEach(() => window.history.pushState({}, "", "/"));

test("the location icon opens the GIS map on that household", () => {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getAllByTitle("Locate on GIS Map")[1]);
  expect(mockNavigate).toHaveBeenCalledWith("/sanitation/gis-map", { state: { mode: "households", reportId: 32 } });
});

test("?household=<id> opens that household's details", () => {
  window.history.pushState({}, "", "/sanitation/households?household=32");
  render(<HouseholdRecords />);
  expect(screen.getByRole("heading", { name: "Reyes, Ben" })).toBeInTheDocument();
  expect(document.querySelector(".hh-modal")).not.toBeNull();
  expect(screen.queryByRole("heading", { name: "Santos, Ana" })).toBeNull();
});

test("without the parameter no details are open", () => {
  render(<HouseholdRecords />);
  expect(screen.queryByRole("heading", { name: "Reyes, Ben" })).toBeNull();
});

test("a household that does not exist opens nothing and does not crash", () => {
  window.history.pushState({}, "", "/sanitation/households?household=999");
  render(<HouseholdRecords />);
  expect(screen.queryByRole("heading", { name: /Santos|Reyes/ })).toBeNull();
  expect(within(document.body).getAllByTitle("Locate on GIS Map")).toHaveLength(2);
});

test("the details open once: closing them does not bring them back", () => {
  window.history.pushState({}, "", "/sanitation/households?household=32");
  const { rerender } = render(<HouseholdRecords />);
  fireEvent.click(document.querySelectorAll(".hh-modal-close")[1]);
  rerender(<HouseholdRecords />);
  expect(screen.queryByRole("heading", { name: "Reyes, Ben" })).toBeNull();
});
