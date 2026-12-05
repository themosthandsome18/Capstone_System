// Sitio is no longer asked in any form (groupmate finding #5). No request sends a Sitio: an
// edit keeps the stored Sitio, and on a Barangay change the server clears it. A stored Sitio
// is still shown read-only where it was shown, and its label is hidden when there is none.
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import HouseholdRecords, { printHouseholdProfile } from "./HouseholdRecords";
import RegisterEstablishmentModal from "../components/RegisterEstablishmentModal";
import { initialForm, nextEstablishmentForm, submitNewEstablishment } from "../utils/establishmentForm";

const mockUpdate = jest.fn();
const mockCreate = jest.fn();
let mockRecords;
const SITIO_KEYS = ["sitio", "sitio_reference", "sitio_source"];
const stored = {
  id: 31, household_code: "HH-SITIO", household_head: "Santos, Ana", barangay: "Abo-abo",
  address: "Lot 7", house_number: "01-A", sitio: "  Stored <b>Sitio</b>  ", sitio_reference: 5,
  sitio_source: "configured", male_count: 1, female_count: 2, total_members: 3, toilet_type: "none",
  septic_tank_type: null, water_source: "Other", water_level: "level_2", waste_disposal: "collected",
  status: "violation", remarks: "Keep notes", last_survey_date: "2026-10-18",
};

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
  reloadHouseholds: jest.fn(), barangays: [], householdRecords: mockRecords,
  householdDashboardData: null, loading: false, error: null,
  createHousehold: mockCreate, updateHousehold: mockUpdate,
}) }));

beforeEach(() => {
  mockRecords = [{ ...stored }];
  mockUpdate.mockReset().mockResolvedValue({});
  mockCreate.mockReset().mockResolvedValue({});
});

const noSitioInput = () => {
  expect(document.querySelector("#record-sitio")).toBeNull();
  expect(screen.queryByLabelText(/Sitio/)).toBeNull();
  expect(screen.queryByText(/No Sitios configured/)).toBeNull();
};
const sentKeys = (mock) => Object.keys(mock.mock.calls[0][mock.mock.calls[0].length - 1]);

test("the add household form has no Sitio input and creates without a Sitio", async () => {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByRole("button", { name: "Add Household" }));
  noSitioInput();
  fireEvent.change(screen.getByPlaceholderText("Last name"), { target: { value: "Reyes" } });
  fireEvent.change(screen.getByLabelText("Barangay *"), { target: { value: "Abo-abo" } });
  fireEvent.click(screen.getByRole("radio", { name: "Other", exact: true }));
  fireEvent.click(screen.getByRole("radio", { name: "Level 2", exact: true }));
  fireEvent.click(screen.getByRole("radio", { name: "Good Standing", exact: true })); // status is now required (staff choose it)
  fireEvent.click(screen.getByRole("button", { name: "Save Household" }));
  await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
  expect(sentKeys(mockCreate).filter((key) => SITIO_KEYS.includes(key))).toEqual([]);
});

test.each([
  ["an unrelated field", "Existing combined address", "Lot 8", { address: "Lot 8" }],
  ["the Barangay", "Barangay *", "Alitap", { barangay: "Alitap" }],
])("editing %s of a record with a stored Sitio never sends a Sitio", async (_, label, value, expected) => {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByTitle("Edit Household Record"));
  noSitioInput();
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
  await waitFor(() => expect(mockUpdate).toHaveBeenCalledWith(31, expected));
});

test("the details view shows a stored Sitio as it is", () => {
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByTitle("View Household Details"));
  expect(screen.getByText("Sitio")).toBeInTheDocument();
  expect(screen.getByText(stored.sitio, { normalizer: (text) => text })).toBeInTheDocument();
});

test("the details view hides the Sitio label when there is none", () => {
  mockRecords = [{ ...stored, sitio: "", sitio_reference: null, sitio_source: "unknown" }];
  render(<HouseholdRecords />);
  fireEvent.click(screen.getByTitle("View Household Details"));
  expect(screen.queryByText("Sitio")).toBeNull();
  // In the details view (the list now also shows the house number in its House No. column).
  expect(within(document.querySelector(".hh-modal")).getByText("01-A")).toBeInTheDocument();
});

test.each([
  ["a stored Sitio is printed, escaped", stored, true],
  ["no Sitio label without one", { ...stored, sitio: "" }, false],
])("print slip: %s", (_, record, shown) => {
  const write = jest.fn();
  const open = jest.spyOn(window, "open").mockReturnValue({
    document: { write, close: jest.fn() }, focus: jest.fn(), print: jest.fn() });
  printHouseholdProfile(record);
  const html = write.mock.calls[0][0];
  expect(html.includes("<span>Sitio</span>")).toBe(shown);
  if (shown) {
    expect(html).toContain("  Stored &lt;b&gt;Sitio&lt;/b&gt;  ");
    expect(html).not.toContain("<b>Sitio</b>");
  }
  open.mockRestore();
});

describe("establishment registration and edit form", () => {
  test("has no Sitio input", () => {
    render(<RegisterEstablishmentModal form={{ ...initialForm }} onChange={jest.fn()} onClose={jest.fn()}
      onSubmit={jest.fn()} businessTypes={[]} barangays={[]} saving={false} formError="" />);
    expect(document.querySelector("#record-sitio")).toBeNull();
    expect(screen.queryByLabelText(/Sitio/)).toBeNull();
  });

  test("a Barangay change sends no Sitio (the server clears the old one)", () => {
    const current = { ...initialForm, barangay: "Abo-abo", sitio: "Kept", sitio_reference: 5 };
    const next = nextEstablishmentForm(current, "barangay", "Alitap");
    expect(next).toEqual({ ...current, barangay: "Alitap" });
  });

  test("a new establishment is created without a Sitio", async () => {
    const create = jest.fn().mockResolvedValue({ id: 1 });
    await submitNewEstablishment({ ...initialForm, business_name: "Shop", barangay: "Abo-abo" }, create);
    expect(Object.keys(create.mock.calls[0][0]).filter((key) => SITIO_KEYS.includes(key))).toEqual([]);
  });
});
