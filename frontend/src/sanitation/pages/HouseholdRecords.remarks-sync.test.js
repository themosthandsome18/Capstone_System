// Household remarks (groupmate finding #6): the web edit sends the remarks it replaces as
// `expected_remarks`, so an edit made on stale data is refused by the server (409
// remarks_changed) instead of silently overwriting newer remarks. The page handles that 409
// gracefully: clear message, form kept open with everything typed, no data loss.
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import HouseholdRecords from "./HouseholdRecords";

const mockUpdateHousehold = jest.fn();
const mockReload = jest.fn();
const STORED_REMARKS = "  Stored note line 1\n\n\tline 2 with tab  ";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: mockReload,
    barangays: [],
    householdRecords: [{
      id: 11, household_code: "HH-W1", household_head: "Santos, Ana", barangay: "Abo-abo",
      address: "Lot 7", male_count: 4, female_count: 6, total_members: 10,
      toilet_type: "pour_flush", toilet_type_label: "Pour Flush", septic_tank_type: "vault_sealed",
      water_source: "Deep well", water_level: "level_2", water_level_label: "Level II",
      waste_disposal: "composted", waste_disposal_label: "Composted", status: "good_standing",
      status_label: "Good Standing", remarks: STORED_REMARKS, sitio: "", latitude: 14.19,
      longitude: 121.73, last_survey_date: "2025-07-04",
    }],
    householdDashboardData: null, loading: false, error: null,
    createHousehold: jest.fn(), updateHousehold: mockUpdateHousehold,
  }),
}));

beforeEach(() => { mockUpdateHousehold.mockReset(); mockReload.mockReset(); });

function openEdit() {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByTitle("Edit Household Record"));
  return screen.getByPlaceholderText("Additional notes...");
}

test("the edit form shows the stored remarks exactly", () => {
  expect(openEdit()).toHaveValue(STORED_REMARKS);
});

test("a remarks edit sends the exact text and the remarks it replaces", async () => {
  mockUpdateHousehold.mockResolvedValue({});
  fireEvent.change(openEdit(), { target: { value: " Web reply\nline 2 " } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await waitFor(() => expect(mockUpdateHousehold).toHaveBeenCalledWith(11, {
    remarks: " Web reply\nline 2 ", expected_remarks: STORED_REMARKS,
  }));
});

test("an unrelated edit sends no remarks precondition", async () => {
  mockUpdateHousehold.mockResolvedValue({});
  openEdit();
  fireEvent.change(screen.getByPlaceholderText("House no., Street, sitio"), { target: { value: "Lot 8" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await waitFor(() => expect(mockUpdateHousehold).toHaveBeenCalledWith(11, { address: "Lot 8" }));
});

test("a 409 remarks_changed keeps the form open with everything typed and explains it", async () => {
  const detail = "The remarks were changed by someone else after you opened this household. "
    + "Review the latest remarks before saving again.";
  mockUpdateHousehold.mockRejectedValue(Object.assign(new Error(detail), {
    status: 409, details: { code: "remarks_changed", detail, remarks: "Changed meanwhile\nby someone else" },
  }));
  const remarks = openEdit();
  fireEvent.change(remarks, { target: { value: "My edit\n  keep me  " } });
  fireEvent.change(screen.getByPlaceholderText("House no., Street, sitio"), { target: { value: "Lot 9" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

  const message = await screen.findByText(/Not saved: someone else changed the remarks/);
  expect(message.textContent).toContain('Latest remarks: "Changed meanwhile\nby someone else"');
  expect(message.textContent).toContain("Everything you typed is still in this form");
  expect(mockUpdateHousehold).toHaveBeenCalledTimes(1);
  expect(mockReload).toHaveBeenCalledTimes(1);
  // No data loss: the form is still open with the typed values, and can be used again.
  expect(screen.getByPlaceholderText("Additional notes...")).toHaveValue("My edit\n  keep me  ");
  expect(screen.getByPlaceholderText("House no., Street, sitio")).toHaveValue("Lot 9");
  expect(screen.getByRole("button", { name: "Save Changes" })).toBeEnabled();
});

test("other save errors keep their own message", async () => {
  mockUpdateHousehold.mockRejectedValue(Object.assign(new Error("Cannot connect to server."), { status: 0 }));
  fireEvent.change(openEdit(), { target: { value: "x" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  expect(await screen.findByText("Cannot connect to server.")).toBeInTheDocument();
  expect(mockReload).not.toHaveBeenCalled();
});

test("the details view keeps the remarks' line breaks and spaces", () => {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByTitle("View Household Details"));
  const value = screen.getByText((_, node) => node?.textContent === STORED_REMARKS
    && node.classList?.contains("hh-detail-value"));
  expect(value).toHaveStyle({ whiteSpace: "pre-wrap" });
});
