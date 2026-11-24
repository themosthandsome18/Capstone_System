import React from "react";
import "@testing-library/jest-dom";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import InspectionManagement from "./InspectionManagement";
import { fetchSanitationRequirementState } from "../services/sanitationApi";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic-inspector" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));
const establishment = { id: 1, business_name: "Synthetic resort", business_type: 2, permit_size: "sp", inspection_frequency: "monthly" };
const state = { establishment_id: 1, base_inspection_id: 8, zero_requirements: false,
  requirements: [{ requirement_id: 3, name: "Recorded requirement", is_complied: true, from_base: true }] };
const snapshot = { version: 1, business_type_id: 2, permit_size: "sp", requirements: [[3, "Recorded requirement", true]] };
const draft = { id: 10, establishment: 1, is_draft: true, base_inspection_id: 8,
  expected_requirement_catalogue: snapshot, inspection_date: "2026-01-01",
  checklist_items: [{ id: 11, requirement_name: "Recorded requirement", is_complied: false, notes: "Retained note" }] };
const mockCtx = { establishments: [establishment], businessTypes: [{ id: 2, requirements: [{ id: 3, requirement_name: "Recorded requirement", permit_size: "sp" }] }],
  inspections: [], loading: false, createInspection: jest.fn(), updateInspection: jest.fn() };
beforeEach(() => {
  jest.clearAllMocks(); mockCtx.inspections = [];
  fetchSanitationRequirementState.mockResolvedValue(state);
  mockCtx.createInspection.mockImplementation(async payload => ({ ...draft, ...payload,
    checklist_items: payload.checklist_items.map((row, index) => ({ ...row, id: 11 + index })), expected_requirement_catalogue: snapshot }));
  mockCtx.updateInspection.mockImplementation(async (id, payload) => ({ id, ...payload, status_after_inspection_label: "Good Standing" }));
});
async function open() {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  await waitFor(() => expect(screen.queryByText("Loading current requirements...")).toBeNull());
  return document.querySelector(".inspection-modal");
}
test("new form loads authoritative ticks, without importing old notes or manual status", async () => {
  const modal = await open();
  await waitFor(() => expect(fetchSanitationRequirementState).toHaveBeenCalledWith(1));
  expect(within(modal).getByRole("checkbox")).toBeChecked();
  expect(within(modal).queryByText("Status After Inspection")).toBeNull();
  expect(mockCtx.createInspection).not.toHaveBeenCalled();
});
test("new draft explicitly captures the base and sends no manual result", async () => {
  await open(); fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
  expect(mockCtx.createInspection.mock.calls[0][0]).toMatchObject({ base_inspection_id: 8, is_draft: true });
  expect(mockCtx.createInspection.mock.calls[0][0]).not.toHaveProperty("status_after_inspection");
});
test("known empty base is explicit null", async () => {
  fetchSanitationRequirementState.mockResolvedValue({ ...state, base_inspection_id: null });
  await open(); fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalled());
  expect(mockCtx.createInspection.mock.calls[0][0]).toHaveProperty("base_inspection_id", null);
});
test("finalization uses the just-created draft, never a second inspection", async () => {
  await open(); fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
  expect(mockCtx.createInspection.mock.calls[0][0].is_draft).toBe(true);
  expect(mockCtx.updateInspection.mock.calls[0]).toEqual([10, expect.objectContaining({ is_draft: false, base_inspection_id: 8,
    checklist_items: [expect.objectContaining({ id: 11 })] })]);
  expect(screen.getByRole("status")).toHaveTextContent("Good Standing");
});
test("server stored violation result is presented as Non-Compliant, without changing its value", async () => {
  mockCtx.updateInspection.mockResolvedValue({ status_after_inspection: "violation", status_after_inspection_label: "Violation" });
  await open(); fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Non-Compliant"));
});
test("resumed draft preserves original base, exact rows and notes without fetching a new base", async () => {
  mockCtx.inspections = [draft]; const modal = await open();
  expect(within(modal).getByDisplayValue("Retained note")).toBeTruthy();
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalled());
  expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ base_inspection_id: 8, checklist_items: draft.checklist_items });
  expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
});
test("unknown legacy provenance is omitted rather than fabricated as empty", async () => {
  mockCtx.inspections = [{ ...draft, base_inspection_id: null, base_inspection_known_empty: false, expected_requirement_catalogue: null }];
  await open(); expect(screen.getByText("Submit Inspection")).toBeDisabled(); fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalled());
  expect(mockCtx.updateInspection.mock.calls[0][1]).not.toHaveProperty("base_inspection_id");
});
test("a catalogue change during first save retains the server draft and prevents finalization", async () => {
  mockCtx.createInspection.mockResolvedValue({ ...draft, expected_requirement_catalogue: { ...snapshot, requirements: [] } });
  await open(); fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("catalogue changed"));
  expect(mockCtx.updateInspection).not.toHaveBeenCalled();
  expect(screen.getByText("Submit Inspection")).toBeDisabled();
});
test("starting a separate inspection preserves the stale draft and explicitly loads a new base", async () => {
  mockCtx.inspections = [draft]; await open();
  fireEvent.click(screen.getByText("Start a separate new inspection"));
  await waitFor(() => expect(fetchSanitationRequirementState).toHaveBeenCalledWith(1));
  expect(mockCtx.inspections[0]).toEqual(draft);
  expect(mockCtx.createInspection).not.toHaveBeenCalled();
});
test.each(["inspection_state_changed", "requirements_changed"])("%s keeps entered evidence and blocks blind retries", async code => {
  mockCtx.inspections = [draft];
  mockCtx.updateInspection.mockRejectedValue({ status: 409, details: { code, detail: "Synthetic conflict" } });
  const modal = await open(); fireEvent.change(within(modal).getByDisplayValue("Retained note"), { target: { value: "Unsaved evidence" } });
  fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i));
  expect(screen.getByDisplayValue("Unsaved evidence")).toBeTruthy();
  expect(screen.getByText("Submit Inspection")).toBeDisabled();
  expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
});
test("failed prefill fails closed with an explicit retry and no writes", async () => {
  fetchSanitationRequirementState.mockRejectedValueOnce(new Error("Unavailable"));
  render(<InspectionManagement />); fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  await screen.findByText("Retry loading requirements");
  expect(screen.getByText("Submit Inspection")).toBeDisabled(); expect(mockCtx.createInspection).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Retry loading requirements"));
  await waitFor(() => expect(screen.getByText("Submit Inspection")).not.toBeDisabled());
});
test("zero requirements permits a draft but never finalization", async () => {
  fetchSanitationRequirementState.mockResolvedValue({ ...state, zero_requirements: true, requirements: [] });
  await open();
  await waitFor(() => expect(screen.getByText("Submit Inspection")).toBeDisabled());
  expect(screen.getByText("Save Draft")).not.toBeDisabled();
});
test("latest finalized selection uses microseconds before IDs and excludes newer drafts", () => {
  const older = { id: 99, establishment: 1, is_draft: false, inspection_date: "2026-01-01", finalized_at: "2026-01-01T00:00:00.123456Z", findings: "OLDER-RECORDED-VISIT" };
  const current = { ...older, id: 8, finalized_at: "2026-01-01T00:00:00.123457Z", findings: "CURRENT-RECORDED-VISIT" };
  mockCtx.inspections = [older, current, { ...draft, inspection_date: "2026-02-01", findings: "DRAFT-NOT-CURRENT" }];
  const popup = { document: { write: jest.fn(), close: jest.fn() }, focus: jest.fn(), print: jest.fn() };
  const openWindow = jest.spyOn(window, "open").mockReturnValue(popup);
  try {
    render(<InspectionManagement />);
    fireEvent.click(screen.getByLabelText("Print inspection report for Synthetic resort"));
    expect(popup.document.write.mock.calls[0][0]).toContain("CURRENT-RECORDED-VISIT");
    expect(popup.document.write.mock.calls[0][0]).not.toContain("DRAFT-NOT-CURRENT");
    expect(popup.document.write.mock.calls[0][0]).not.toContain("OLDER-RECORDED-VISIT");
    expect(mockCtx.createInspection).not.toHaveBeenCalled();
  } finally { openWindow.mockRestore(); }
});
