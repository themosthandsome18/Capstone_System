/**
 * Phase A background refresh on Inspection Management: lists, history and the
 * read-only detail follow refreshed data, while an open inspection form keeps
 * its unsaved notes, selections, expansion and captured draft/base provenance.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import InspectionManagement from "./InspectionManagement";
import { fetchSanitationRequirementState } from "../services/sanitationApi";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic-inspector" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const establishment = { id: 1, business_name: "Synthetic resort", business_type: 2, permit_size: "sp",
  inspection_frequency: "monthly", compliance_status: "for_completion", compliance_status_label: "For Completion" };
const state = { establishment_id: 1, base_inspection_id: 8, zero_requirements: false,
  requirements: [{ requirement_id: 3, name: "Recorded requirement", is_complied: true, from_base: true }] };
const snapshot = { version: 1, business_type_id: 2, permit_size: "sp", requirements: [[3, "Recorded requirement", true]] };
const draft = { id: 10, establishment: 1, is_draft: true, base_inspection_id: 8,
  expected_requirement_catalogue: snapshot, inspection_date: "2026-01-01", findings: "", remarks: "",
  checklist_items: [{ id: 11, requirement_name: "Recorded requirement", is_complied: false, notes: "Retained note" }] };
const finalizedElsewhere = { id: 12, establishment: 1, is_draft: false, base_inspection_id: 8,
  inspection_date: "2026-01-02", finalized_at: "2026-01-02T01:00:00Z", status_after_inspection: "violation",
  status_after_inspection_label: "Violation", inspector_name: "Mobile inspector", findings: "Mobile findings",
  checklist_items: [{ id: 13, requirement_name: "Recorded requirement", is_complied: false, notes: "" }] };
const mockCtx = { establishments: [establishment], businessTypes: [{ id: 2, requirements: [{ id: 3, requirement_name: "Recorded requirement", permit_size: "sp" }] }],
  inspections: [], loading: false, createInspection: jest.fn(), updateInspection: jest.fn() };

beforeEach(() => {
  jest.clearAllMocks(); mockCtx.inspections = []; mockCtx.establishments = [establishment];
  fetchSanitationRequirementState.mockResolvedValue(state);
  mockCtx.updateInspection.mockImplementation(async (id, payload) => ({ id, ...payload, status_after_inspection_label: "Good Standing" }));
});

function backgroundRefresh(view, { establishments = mockCtx.establishments, inspections = mockCtx.inspections } = {}) {
  // A refresh publishes new arrays (new references), as the provider does.
  mockCtx.establishments = establishments.map((item) => ({ ...item }));
  mockCtx.inspections = inspections.map((item) => ({ ...item }));
  view.rerender(<InspectionManagement />);
}

test("a resumed draft keeps unsaved notes, ticks, expansion and its captured base across refreshes", async () => {
  mockCtx.inspections = [draft];
  const view = render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  const modal = document.querySelector(".inspection-modal");
  fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
  fireEvent.change(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ }), { target: { value: "  Unsaved\n exact  " } });
  fireEvent.click(within(modal).getByRole("checkbox"));
  // The mobile app finalizes another inspection and the establishment changes underneath.
  backgroundRefresh(view, {
    establishments: [{ ...establishment, compliance_status: "violation" }],
    inspections: [{ ...draft, findings: "changed on server", base_inspection_id: 12 }, finalizedElsewhere],
  });
  await act(async () => {});
  const same = document.querySelector(".inspection-modal");
  expect(within(same).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("  Unsaved\n exact  ");
  expect(within(same).getByRole("button", { name: /Hide note for Recorded requirement/ })).toHaveAttribute("aria-expanded", "true");
  expect(within(same).getByRole("checkbox")).toBeChecked();
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
  const payload = mockCtx.updateInspection.mock.calls[0][1];
  expect(payload).toMatchObject({ base_inspection_id: 8, findings: "" });
  expect(payload.checklist_items).toEqual([{ id: 11, requirement_name: "Recorded requirement", is_complied: true, notes: "  Unsaved\n exact  " }]);
  expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
});

test("a new form is not re-prefilled or rebased by a refresh", async () => {
  const view = render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  await waitFor(() => expect(screen.queryByText("Loading current requirements...")).toBeNull());
  const modal = document.querySelector(".inspection-modal");
  fireEvent.click(within(modal).getByRole("checkbox"));
  fireEvent.click(within(modal).getByRole("button", { name: "Add note for General Findings" }));
  fireEvent.change(within(modal).getByRole("textbox", { name: "General Findings" }), { target: { value: " typed " } });
  backgroundRefresh(view, { inspections: [finalizedElsewhere] });
  await act(async () => {});
  expect(fetchSanitationRequirementState).toHaveBeenCalledTimes(1);
  expect(within(modal).getByRole("checkbox")).not.toBeChecked();
  expect(within(modal).getByRole("textbox", { name: "General Findings" })).toHaveValue(" typed ");
  mockCtx.createInspection.mockImplementation(async (payload) => ({ ...draft, ...payload, id: 30,
    checklist_items: payload.checklist_items.map((row, index) => ({ ...row, id: 31 + index })), expected_requirement_catalogue: snapshot }));
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
  expect(mockCtx.createInspection.mock.calls[0][0]).toMatchObject({ base_inspection_id: 8, findings: " typed " });
});

test.each(["inspection_state_changed", "requirements_changed"])("%s still blocks retries and keeps evidence after a refresh", async (code) => {
  mockCtx.inspections = [draft];
  mockCtx.updateInspection.mockRejectedValue({ status: 409, details: { code, detail: "Synthetic conflict" } });
  const view = render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  const modal = document.querySelector(".inspection-modal");
  fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
  fireEvent.change(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ }), { target: { value: "Unsaved evidence" } });
  fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i));
  backgroundRefresh(view, { inspections: [draft, finalizedElsewhere] });
  await act(async () => {});
  expect(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("Unsaved evidence");
  expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i);
  expect(screen.getByText("Submit Inspection")).toBeDisabled();
});

test("the history list shows an inspection finalized elsewhere without a reload", async () => {
  const view = render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("View inspection history for Synthetic resort"));
  expect(screen.getByText("0 recorded")).toBeInTheDocument();
  backgroundRefresh(view, { inspections: [finalizedElsewhere] });
  await act(async () => {});
  expect(screen.getByText("1 recorded")).toBeInTheDocument();
  expect(screen.getByText("Mobile inspector")).toBeInTheDocument();
});

test("the read-only detail of a draft follows its record by ID once finalized elsewhere", async () => {
  mockCtx.inspections = [draft];
  const view = render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("View inspection history for Synthetic resort"));
  fireEvent.click(screen.getByText("2026-01-01").closest("button"));
  expect(screen.getByText("Resume this draft")).toBeInTheDocument();
  backgroundRefresh(view, { inspections: [{ ...draft, is_draft: false, status_after_inspection: "for_completion",
    status_after_inspection_label: "For Completion", finalized_at: "2026-01-01T02:00:00Z" }] });
  await act(async () => {});
  expect(screen.queryByText("Resume this draft")).not.toBeInTheDocument();
  expect(document.querySelector(".inspection-detail-modal")).toHaveTextContent("Recorded automatic result");
});
