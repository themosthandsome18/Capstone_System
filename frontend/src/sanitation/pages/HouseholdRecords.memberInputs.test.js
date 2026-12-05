/**
 * Household Members on the web Add and Edit forms: native number inputs (no +/− buttons).
 * Browser spinner and ArrowUp/ArrowDown step within 0..99; typing still works and the
 * submitted payload and validation are unchanged. Also: an unknown status is never shown
 * as "Good Standing". Synthetic data.
 */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import HouseholdRecords from "./HouseholdRecords";

const mockCreate = jest.fn();
const mockUpdate = jest.fn();
let mockRecords;
const stored = {
  id: 11, household_code: "SYN-INPUTS", household_head: "Santos, Ana", barangay: "Abo-abo",
  address: "001", house_number: "01", sitio: "", male_count: 2, female_count: 0,
  total_members: 2, toilet_type: "pour_flush", septic_tank_type: "", water_source: "Deep Well",
  water_level: "level_2", waste_disposal: "composted", status: "good_standing", remarks: "",
  latitude: null, longitude: null, last_survey_date: "2025-07-04",
};
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
  reloadHouseholds: jest.fn(), barangays: [], householdRecords: mockRecords, householdDashboardData: null,
  loading: false, error: null, createHousehold: mockCreate, updateHousehold: mockUpdate,
}) }));
beforeEach(() => { mockRecords = [stored]; mockCreate.mockReset(); mockUpdate.mockReset(); });

function open(mode) {
  render(<HouseholdRecords />);
  if (mode === "Edit") {
    fireEvent.click(screen.getByTitle("Edit Household Record"));
  } else {
    fireEvent.click(screen.getByRole("button", { name: "Add Household" }));
    fireEvent.change(screen.getByPlaceholderText("Last name"), { target: { value: "Synthetic" } });
    fireEvent.change(screen.getByLabelText("Barangay *"), { target: { value: "Abo-abo" } });
    fireEvent.click(screen.getByRole("radio", { name: "Other", exact: true }));
    fireEvent.click(screen.getByRole("radio", { name: "Level 2", exact: true }));
    fireEvent.click(screen.getByRole("radio", { name: "Good Standing", exact: true })); // status is now required (staff choose it)
  }
  return screen.getByRole("group", { name: "Household Members" });
}
const save = (mode) => fireEvent.click(screen.getByRole("button", { name: mode === "Edit" ? "Save Changes" : "Save Household" }));
const press = (label, key) => fireEvent.keyDown(screen.getByLabelText(label), { key });

describe.each(["Add", "Edit"])("%s members inputs", (mode) => {
  test("Male and Female are native number inputs 0..99, step 1, with no +/− buttons", () => {
    const members = open(mode);
    for (const label of ["Male", "Female"]) {
      const input = within(members).getByLabelText(label);
      expect(input).toHaveAttribute("type", "number");
      expect(input).toHaveAttribute("min", "0");
      expect(input).toHaveAttribute("max", "99");
      expect(input).toHaveAttribute("step", "1");
      expect(input).toHaveAttribute("inputmode", "numeric");
    }
    expect(within(members).queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /Increase|Decrease/ })).toBeNull();
  });
});

test("ArrowUp / ArrowDown change the value and stop at 0 and 99", () => {
  open("Add");
  press("Male", "ArrowDown");
  expect(screen.getByLabelText("Male")).toHaveValue(0);
  press("Male", "ArrowUp");
  press("Male", "ArrowUp");
  expect(screen.getByLabelText("Male")).toHaveValue(2);
  press("Male", "ArrowDown");
  expect(screen.getByLabelText("Male")).toHaveValue(1);
  fireEvent.change(screen.getByLabelText("Female"), { target: { value: "98" } });
  press("Female", "ArrowUp");
  press("Female", "ArrowUp");
  expect(screen.getByLabelText("Female")).toHaveValue(99);
  expect(screen.getByLabelText("Total")).toHaveTextContent("100");
});

test("focusing an input selects its content so typing replaces the 0", () => {
  open("Add");
  const male = screen.getByLabelText("Male");
  const select = jest.spyOn(male, "select");
  fireEvent.focus(male);
  expect(select).toHaveBeenCalled();
  fireEvent.change(male, { target: { value: "5" } });
  expect(male).toHaveValue(5);
});

test("Total updates live from typing and arrows", () => {
  open("Add");
  fireEvent.change(screen.getByLabelText("Male"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("Female"), { target: { value: "4" } });
  expect(screen.getByLabelText("Total")).toHaveTextContent("7");
  press("Female", "ArrowUp");
  expect(screen.getByLabelText("Total")).toHaveTextContent("8");
});

test("Add submits the same payload as before", async () => {
  open("Add");
  fireEvent.change(screen.getByLabelText("Male"), { target: { value: "2" } });
  press("Female", "ArrowUp");
  save("Add");
  await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
  const payload = mockCreate.mock.calls[0][0];
  expect(payload.male_count).toBe(2);
  expect(payload.female_count).toBe(1);
  expect(payload).not.toHaveProperty("total_members");
});

test("Edit sends only the changed counts", async () => {
  open("Edit");
  press("Male", "ArrowDown");
  press("Female", "ArrowUp");
  save("Edit");
  await waitFor(() => expect(mockUpdate).toHaveBeenCalledTimes(1));
  expect(mockUpdate.mock.calls[0][1]).toEqual({ male_count: 1, female_count: 1 });
});

test("a typed value above 99 keeps the existing validation (the arrows only stop at 99)", async () => {
  open("Add");
  fireEvent.change(screen.getByLabelText("Male"), { target: { value: "150" } });
  expect(screen.getByLabelText("Male")).toHaveAttribute("aria-invalid", "false");
  press("Male", "ArrowUp");
  expect(screen.getByLabelText("Male")).toHaveValue(150);
  save("Add");
  await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
  expect(mockCreate.mock.calls[0][0].male_count).toBe(150);
});

describe("household list status", () => {
  test.each([
    ["good_standing", "Good Standing", "good-standing"],
    ["for_completion", "For Compliance", "for-compliance"],
    ["violation", "Needs Assistance", "needs-assistance"],
    ["", "Unknown status", "unknown-status"],
    ["future_status", "Unknown status", "unknown-status"],
  ])("%s shows %s, never a guess", (status, label, className) => {
    mockRecords = [{ ...stored, status, status_label: undefined }];
    render(<HouseholdRecords />);
    const pill = document.querySelector(".household-table-wrap .status-pill");
    expect(pill).toHaveTextContent(label);
    expect(pill).toHaveClass(className);
  });
});
