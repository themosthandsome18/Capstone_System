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
  jest.clearAllMocks(); mockCtx.inspections = []; mockCtx.establishments = [establishment];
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

function observationField(modal, label) {
  if (!within(modal).queryByRole("textbox", { name: label })) {
    fireEvent.click(within(modal).getByRole("button", { name: new RegExp(`^(Add|Edit) note for ${label}$`) }));
  }
  return within(modal).getByRole("textbox", { name: label });
}

describe("exact observation text", () => {
  const findings = "  First line\n\tSecond line  \n  ";
  const remarks = "\n  Follow up\nKeep these spaces.  ";
  function enter(modal, first = findings, second = remarks) {
    fireEvent.change(observationField(modal, "General Findings"), { target: { value: first } });
    fireEvent.change(observationField(modal, "Follow-up Instructions"), { target: { value: second } });
  }
  test("new draft and subsequent finalization send exact multiline observations", async () => {
    const modal = await open(); enter(modal);
    fireEvent.click(screen.getByText("Submit Inspection"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.createInspection.mock.calls[0][0]).toMatchObject({ findings, remarks });
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks });
  });
  test.each([" \t\n  ", ""])("blank observations retain exact value %j", async text => {
    const modal = await open(); enter(modal, text, text);
    fireEvent.click(screen.getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.createInspection.mock.calls[0][0]).toMatchObject({ findings: text, remarks: text });
  });
  test("resumed observations retain exact text when saving unchanged", async () => {
    mockCtx.inspections = [{ ...draft, findings, remarks }];
    const modal = await open();
    expect(observationField(modal, "General Findings")).toHaveValue(findings);
    expect(observationField(modal, "Follow-up Instructions")).toHaveValue(remarks);
    fireEvent.click(screen.getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks });
  });
  test.each(["inspection_state_changed", "requirements_changed"])("%s preserves unsaved observation text", async code => {
    mockCtx.inspections = [draft];
    mockCtx.updateInspection.mockRejectedValue({ status: 409, details: { code, detail: "Synthetic conflict" } });
    const modal = await open(); enter(modal);
    fireEvent.click(screen.getByText("Submit Inspection"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i));
    expect(within(modal).getByRole("textbox", { name: "General Findings" })).toHaveValue(findings);
    expect(within(modal).getByRole("textbox", { name: "Follow-up Instructions" })).toHaveValue(remarks);
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks });
    expect(screen.getByText("Submit Inspection")).toBeDisabled();
    expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
  });
});

describe("compact inspection observations", () => {
  const findings = "  Findings\n\tExact second line  \n  ";
  const remarks = "\n  Instructions\nKeep the ending.  ";
  const toggle = (modal, action, label) => within(modal).getByRole("button", { name: `${action} note for ${label}` });
  test("empty observations start collapsed in one named section", async () => {
    const modal = await open();
    const section = within(modal).getByRole("region", { name: "Inspection Observations" });
    expect(within(section).queryByRole("textbox")).toBeNull();
    for (const label of ["General Findings", "Follow-up Instructions"]) {
      const button = toggle(modal, "Add", label);
      expect(button).toHaveAttribute("aria-expanded", "false");
      expect(document.getElementById(button.getAttribute("aria-controls"))).not.toBeVisible();
    }
    expect(toggle(modal, "Add", "General Findings").getAttribute("aria-controls"))
      .not.toBe(toggle(modal, "Add", "Follow-up Instructions").getAttribute("aria-controls"));
  });
  test("independent toggles retain whitespace-only text without requests or checklist changes", async () => {
    const modal = await open();
    const before = within(modal).getByRole("checkbox").checked;
    const percentage = modal.querySelector(".inspection-checklist-title span").textContent;
    fireEvent.click(toggle(modal, "Add", "General Findings"));
    fireEvent.change(within(modal).getByRole("textbox", { name: "General Findings" }), { target: { value: " \n\t  " } });
    fireEvent.click(toggle(modal, "Hide", "General Findings"));
    expect(toggle(modal, "Add", "Follow-up Instructions")).toHaveAttribute("aria-expanded", "false");
    expect(within(modal).getByText("Has note")).toBeVisible();
    fireEvent.click(toggle(modal, "Edit", "General Findings"));
    expect(within(modal).getByRole("textbox", { name: "General Findings" })).toHaveValue(" \n\t  ");
    expect(within(modal).getByRole("checkbox").checked).toBe(before);
    expect(modal.querySelector(".inspection-checklist-title span").textContent).toBe(percentage);
    expect(mockCtx.createInspection).not.toHaveBeenCalled();
    expect(mockCtx.updateInspection).not.toHaveBeenCalled();
    expect(fetchSanitationRequirementState).toHaveBeenCalledTimes(1);
  });
  test("saved observations are discoverable while collapsed and submit exact separate values", async () => {
    mockCtx.inspections = [{ ...draft, findings, remarks }];
    const modal = await open();
    expect(within(modal).getByRole("region", { name: "Inspection Observations" })).toHaveTextContent("Has note");
    expect(toggle(modal, "Edit", "General Findings")).toHaveAttribute("aria-expanded", "false");
    expect(toggle(modal, "Edit", "Follow-up Instructions")).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(screen.getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks });
    expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
  });
  test.each(["inspection_state_changed", "requirements_changed"])("%s retains collapsed unsaved observations", async code => {
    mockCtx.inspections = [draft];
    mockCtx.updateInspection.mockRejectedValue({ status: 409, details: { code, detail: "Synthetic conflict" } });
    const modal = await open();
    for (const [label, value] of [["General Findings", findings], ["Follow-up Instructions", remarks]]) {
      fireEvent.click(toggle(modal, "Add", label));
      fireEvent.change(within(modal).getByRole("textbox", { name: label }), { target: { value } });
      fireEvent.click(toggle(modal, "Hide", label));
    }
    fireEvent.click(screen.getByText("Submit Inspection"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i));
    for (const [label, value] of [["General Findings", findings], ["Follow-up Instructions", remarks]]) {
      expect(toggle(modal, "Edit", label)).toHaveAttribute("aria-expanded", "false");
      expect(within(modal).queryByRole("textbox", { name: label })).toBeNull();
      fireEvent.click(toggle(modal, "Edit", label));
      expect(within(modal).getByRole("textbox", { name: label })).toHaveValue(value);
    }
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks });
    expect(screen.getByText("Submit Inspection")).toBeDisabled();
  });
  test("closing and resuming a draft resets visibility without clearing saved text", async () => {
    mockCtx.inspections = [{ ...draft, findings, remarks }];
    const modal = await open();
    fireEvent.click(toggle(modal, "Edit", "General Findings"));
    fireEvent.click(within(modal).getByRole("button", { name: "Close inspection form" }));
    fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
    const resumed = document.querySelector(".inspection-modal");
    expect(toggle(resumed, "Edit", "General Findings")).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle(resumed, "Edit", "General Findings"));
    expect(within(resumed).getByRole("textbox", { name: "General Findings" })).toHaveValue(findings);
    fireEvent.click(screen.getByText("Start a separate new inspection"));
    await waitFor(() => expect(fetchSanitationRequirementState).toHaveBeenCalledTimes(1));
    const next = document.querySelector(".inspection-modal");
    expect(toggle(next, "Add", "General Findings")).toHaveAttribute("aria-expanded", "false");
    expect(mockCtx.inspections[0]).toMatchObject({ findings, remarks });
  });
  test("collapsed new observations survive draft capture and finalization", async () => {
    const modal = await open();
    fireEvent.change(observationField(modal, "General Findings"), { target: { value: findings } });
    fireEvent.change(observationField(modal, "Follow-up Instructions"), { target: { value: remarks } });
    fireEvent.click(toggle(modal, "Hide", "General Findings"));
    fireEvent.click(toggle(modal, "Hide", "Follow-up Instructions"));
    fireEvent.click(screen.getByText("Submit Inspection"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.createInspection.mock.calls[0][0]).toMatchObject({ findings, remarks, is_draft: true });
    expect(mockCtx.updateInspection.mock.calls[0][1]).toMatchObject({ findings, remarks, is_draft: false });
    expect(mockCtx.updateInspection.mock.calls[0][1]).not.toHaveProperty("status_after_inspection");
    expect(screen.getByRole("status")).toHaveTextContent("Good Standing");
  });
  test("switching establishments resets both editors and keeps each draft's exact observations", async () => {
    mockCtx.establishments = [establishment, { ...establishment, id: 2, business_name: "Other resort" }];
    mockCtx.inspections = [{ ...draft, findings, remarks }, { ...draft, id: 20, establishment: 2,
      findings: "  Other findings\n  ", remarks: "Other instructions" }];
    const modal = await open();
    const first = toggle(modal, "Edit", "General Findings").getAttribute("aria-controls");
    fireEvent.click(toggle(modal, "Edit", "General Findings"));
    fireEvent.click(toggle(modal, "Edit", "Follow-up Instructions"));
    fireEvent.click(within(modal).getByRole("button", { name: "Close inspection form" }));
    fireEvent.click(screen.getByLabelText("Conduct inspection for Other resort"));
    const other = document.querySelector(".inspection-modal");
    expect(toggle(other, "Edit", "General Findings")).toHaveAttribute("aria-expanded", "false");
    expect(toggle(other, "Edit", "Follow-up Instructions")).toHaveAttribute("aria-expanded", "false");
    expect(toggle(other, "Edit", "General Findings").getAttribute("aria-controls")).not.toBe(first);
    expect(observationField(other, "General Findings")).toHaveValue("  Other findings\n  ");
    expect(observationField(other, "Follow-up Instructions")).toHaveValue("Other instructions");
    expect(mockCtx.inspections[0]).toMatchObject({ findings, remarks });
    expect(mockCtx.updateInspection).not.toHaveBeenCalled();
  });
});
const carried = "  Carried note\n second line  ";
const stateWithNote = { ...state, requirements: [{ ...state.requirements[0], note: carried }] };
const noteToggle = (modal, action) =>
  within(modal).getByRole("button", { name: new RegExp(`${action} note for Recorded requirement`) });
const noteBox = modal => within(modal).getByRole("textbox", { name: /Note Recorded requirement/ });

test("new form loads authoritative ticks and the carried requirement notes, without manual status", async () => {
  fetchSanitationRequirementState.mockResolvedValue(stateWithNote);
  const modal = await open();
  await waitFor(() => expect(fetchSanitationRequirementState).toHaveBeenCalledWith(1));
  expect(within(modal).getByRole("checkbox")).toBeChecked();
  expect(within(modal).queryByText("Status After Inspection")).toBeNull();
  expect(within(modal).getByText("Has note")).toBeVisible();
  fireEvent.click(noteToggle(modal, "Edit"));
  expect(noteBox(modal)).toHaveValue(carried);
  expect(mockCtx.createInspection).not.toHaveBeenCalled();
});
test.each([[undefined], [null]])("a requirement state note of %p leaves the new note empty", async note => {
  fetchSanitationRequirementState.mockResolvedValue({ ...state, requirements: [{ ...state.requirements[0], note }] });
  const modal = await open();
  expect(within(modal).queryByText("Has note")).toBeNull();
  fireEvent.click(noteToggle(modal, "Add"));
  expect(noteBox(modal)).toHaveValue("");
});
test("an untouched carried note is sent on create and finalization, flagged on create only", async () => {
  fetchSanitationRequirementState.mockResolvedValue(stateWithNote);
  await open(); fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
  const [created] = mockCtx.createInspection.mock.calls[0];
  const [, updated] = mockCtx.updateInspection.mock.calls[0];
  expect(created.notes_prefilled).toBe(true);
  expect(created.checklist_items[0].notes).toBe(carried);
  expect(updated.checklist_items[0].notes).toBe(carried);
  expect(updated).not.toHaveProperty("notes_prefilled");
});
test("removing a carried note and saving sends a blank flagged as prefilled", async () => {
  fetchSanitationRequirementState.mockResolvedValue(stateWithNote);
  const modal = await open();
  fireEvent.click(noteToggle(modal, "Edit"));
  fireEvent.change(noteBox(modal), { target: { value: "" } });
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
  const [created] = mockCtx.createInspection.mock.calls[0];
  expect(created.notes_prefilled).toBe(true);
  expect(created.checklist_items).toEqual([{ requirement_name: "Recorded requirement", is_complied: true, notes: "" }]);
});
test("saving a resumed draft never sends the create-only flag", async () => {
  mockCtx.inspections = [draft]; await open();
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
  expect(mockCtx.updateInspection.mock.calls[0][1]).not.toHaveProperty("notes_prefilled");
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
  expect(within(modal).queryByRole("textbox", { name: /note/i })).toBeNull();
  fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
  expect(within(modal).getByDisplayValue("Retained note")).toBeTruthy();
  fireEvent.click(within(modal).getByRole("button", { name: /Hide note for Recorded requirement/ }));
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
  const modal = await open();
  fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
  fireEvent.change(within(modal).getByDisplayValue("Retained note"), { target: { value: "Unsaved evidence" } });
  fireEvent.click(within(modal).getByRole("button", { name: /Hide note for Recorded requirement/ }));
  fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/retained|preserved/i));
  expect(screen.getByDisplayValue("Unsaved evidence")).toBeTruthy();
  expect(within(modal).queryByRole("textbox", { name: /note/i })).toBeNull();
  expect(within(modal).getByText("Has note")).toBeVisible();
  expect(mockCtx.updateInspection.mock.calls[0][1].checklist_items[0].notes).toBe("Unsaved evidence");
  fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
  expect(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("Unsaved evidence");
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

describe("compact requirement notes", () => {
  test("switching establishments and explicit drafts resets editors with the same requirement name", async () => {
    mockCtx.establishments = [establishment, { ...establishment, id: 2, business_name: "Other resort" }];
    mockCtx.inspections = [draft, { ...draft, id: 20, establishment: 2,
      checklist_items: [{ ...draft.checklist_items[0], id: 21, notes: "Other draft note" }] }];
    const modal = await open();
    const first = within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ });
    fireEvent.click(first);
    expect(first).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(within(modal).getByRole("button", { name: "Close inspection form" }));
    fireEvent.click(screen.getByLabelText("Conduct inspection for Other resort"));
    const other = document.querySelector(".inspection-modal");
    const second = within(other).getByRole("button", { name: /Edit note for Recorded requirement/ });
    expect(second).toHaveAttribute("aria-expanded", "false");
    expect(second.getAttribute("aria-controls")).not.toBe(first.getAttribute("aria-controls"));
    fireEvent.click(second);
    expect(within(other).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("Other draft note");
    expect(mockCtx.updateInspection).not.toHaveBeenCalled();
  });

  test("closing and resuming a saved draft resets expansion without losing the saved note", async () => {
    mockCtx.inspections = [draft]; const modal = await open();
    fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
    fireEvent.click(within(modal).getByRole("button", { name: "Close inspection form" }));
    fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
    const resumed = document.querySelector(".inspection-modal");
    expect(within(resumed).queryByRole("textbox", { name: /note/i })).toBeNull();
    const toggle = within(resumed).getByRole("button", { name: /Edit note for Recorded requirement/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(within(resumed).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("Retained note");
  });

  test("empty notes start collapsed and toggling never changes checks, percentage or requests", async () => {
    const modal = await open();
    expect(within(modal).queryByRole("textbox", { name: /note/i })).toBeNull();
    const button = within(modal).getByRole("button", { name: /Add note for Recorded requirement/ });
    expect(button).toHaveAttribute("type", "button");
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    const note = within(modal).getByRole("textbox", { name: /Note Recorded requirement/ });
    expect(document.getElementById(button.getAttribute("aria-controls"))).toContainElement(note);
    fireEvent.change(note, { target: { value: "  Exact note\n second line  " } });
    fireEvent.click(button);
    expect(within(modal).queryByRole("textbox", { name: /note/i })).toBeNull();
    expect(within(modal).getByText("Has note")).toBeVisible();
    expect(button).toHaveAccessibleName(/Edit note for Recorded requirement/);
    fireEvent.click(within(modal).getByRole("checkbox"));
    expect(within(modal).getByText("0% of this checklist checked")).toBeVisible();
    fireEvent.click(button);
    expect(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("  Exact note\n second line  ");
    expect(within(modal).getByRole("checkbox")).not.toBeChecked();
    expect(fetchSanitationRequirementState).toHaveBeenCalledTimes(1);
    expect(mockCtx.createInspection).not.toHaveBeenCalled();
    expect(mockCtx.updateInspection).not.toHaveBeenCalled();
  });

  test("saved notes remain discoverable and saving while collapsed preserves exact values", async () => {
    const exact = "  Existing note\n\n second line  ";
    mockCtx.inspections = [{ ...draft, checklist_items: [{ ...draft.checklist_items[0], notes: exact }] }];
    const modal = await open();
    expect(within(modal).queryByRole("textbox", { name: /note/i })).toBeNull();
    expect(within(modal).getByText("Has note")).toBeVisible();
    const toggle = within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ });
    fireEvent.click(toggle);
    expect(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue(exact);
    fireEvent.click(toggle);
    fireEvent.click(screen.getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.updateInspection.mock.calls[0][1].checklist_items).toEqual([{ ...draft.checklist_items[0], notes: exact }]);
    expect(fetchSanitationRequirementState).not.toHaveBeenCalled();
  });

  test("same-name observations have independent editors and retain their saved IDs", async () => {
    const rows = [{ ...draft.checklist_items[0], notes: "First" }, { ...draft.checklist_items[0], id: 12, notes: "Second" }];
    mockCtx.inspections = [{ ...draft, checklist_items: rows }];
    const modal = await open();
    const toggles = within(modal).getAllByRole("button", { name: /Edit note for Recorded requirement/ });
    expect(toggles[0].getAttribute("aria-controls")).not.toBe(toggles[1].getAttribute("aria-controls"));
    fireEvent.click(toggles[0]);
    fireEvent.change(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ }), { target: { value: "  First changed\n  " } });
    fireEvent.click(toggles[0]); fireEvent.click(toggles[1]);
    expect(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ })).toHaveValue("Second");
    fireEvent.click(toggles[1]); fireEvent.click(screen.getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.updateInspection.mock.calls[0][1].checklist_items).toEqual([{ ...rows[0], notes: "  First changed\n  " }, rows[1]]);
  });

  test("starting separately resets expansion and notes without altering the saved draft", async () => {
    mockCtx.inspections = [draft]; const modal = await open();
    fireEvent.click(within(modal).getByRole("button", { name: /Edit note for Recorded requirement/ }));
    fireEvent.click(screen.getByText("Start a separate new inspection"));
    await waitFor(() => expect(fetchSanitationRequirementState).toHaveBeenCalledWith(1));
    const next = document.querySelector(".inspection-modal");
    expect(within(next).queryByRole("textbox", { name: /note/i })).toBeNull();
    expect(within(next).getByRole("button", { name: /Add note for Recorded requirement/ })).toHaveAttribute("aria-expanded", "false");
    expect(mockCtx.inspections[0]).toEqual(draft);
  });

  test("collapsed new notes survive draft capture and finalization without manual status", async () => {
    const modal = await open();
    const toggle = within(modal).getByRole("button", { name: /Add note for Recorded requirement/ });
    fireEvent.click(toggle);
    fireEvent.change(within(modal).getByRole("textbox", { name: /Note Recorded requirement/ }), { target: { value: " \n  " } });
    fireEvent.click(toggle);
    expect(within(modal).getByText("100% of this checklist checked")).toBeVisible();
    expect(within(modal).getByText("Has note")).toBeVisible();
    fireEvent.click(screen.getByText("Submit Inspection"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    for (const payload of [mockCtx.createInspection.mock.calls[0][0], mockCtx.updateInspection.mock.calls[0][1]]) {
      expect(payload.checklist_items[0]).toMatchObject({ notes: " \n  ", is_complied: true });
      expect(payload).not.toHaveProperty("status_after_inspection");
      expect(payload.checklist_items[0]).not.toHaveProperty("expanded");
    }
    expect(mockCtx.updateInspection.mock.calls[0][1].checklist_items[0].id).toBe(11);
    expect(screen.getByRole("status")).toHaveTextContent("Good Standing");
  });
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
