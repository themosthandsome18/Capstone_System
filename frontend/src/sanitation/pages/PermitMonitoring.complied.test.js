import React from "react";
import "@testing-library/jest-dom";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import PermitMonitoring from "./PermitMonitoring";
import {
  issueSanitationEnforcementStage,
  markSanitationEnforcementComplied,
} from "../services/sanitationApi";

let mockRole = "sanitation";
const mockNavigate = jest.fn();
let mockCtx;
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: mockRole }) }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));
jest.mock("../services/sanitationApi", () => ({
  issueSanitationEnforcementStage: jest.fn(),
  markSanitationEnforcementComplied: jest.fn(),
}));

const openStages = [
  ["warning", "Warning"],
  ["nov_1", "Notice of Violation 1"],
  ["nov_2", "Notice of Violation 2"],
  ["nov_3", "Notice of Violation 3"],
];
const REASON = "Needs a passing re-inspection first";

function record(stage = "warning", compliance = "good_standing") {
  return {
    id: 7, business_name: "Synthetic cafe", owner_name: "Synthetic owner",
    business_type_name: "Food Establishment", permit_size_label: "SP", barangay: "Daungan",
    permit_number: "SYNTHETIC-7", permit_status: "conditional", permit_status_label: "Conditional",
    compliance_status: compliance,
    compliance_status_label: compliance === "good_standing" ? "Good Standing" : "For Completion",
    enforcement_stage: stage,
  };
}
const tableRow = () => screen.getByRole("row", { name: /Synthetic cafe/ });
const compliedButton = () => screen.queryByRole("button", { name: "Mark as complied for Synthetic cafe" });
const dialog = () => screen.getByRole("dialog");
const noteBox = () => within(dialog()).getByRole("textbox", { name: "Compliance note" });
const confirmButton = () => within(dialog()).getByRole("button", { name: "Mark as complied" });

function openDialog(note) {
  fireEvent.click(compliedButton());
  if (note !== undefined) fireEvent.change(noteBox(), { target: { value: note } });
}

beforeEach(() => {
  jest.clearAllMocks();
  mockRole = "sanitation";
  mockCtx = {
    establishments: [record()], inspections: [], loading: false, error: "", permitData: null,
    refreshEstablishments: jest.fn().mockResolvedValue([]),
    refreshPermitData: jest.fn().mockResolvedValue({}),
  };
  markSanitationEnforcementComplied.mockReset().mockResolvedValue({ changed: true });
  jest.spyOn(window, "confirm").mockReturnValue(true);
});
afterEach(() => { cleanup(); jest.restoreAllMocks(); });

test.each(openStages)("%s offers Mark as complied next to Issue", (stage) => {
  mockCtx.establishments = [record(stage)];
  render(<PermitMonitoring />);
  expect(compliedButton()).toBeEnabled();
  expect(compliedButton()).toHaveClass("enforcement-complied");
  expect(compliedButton()).not.toHaveClass("is-muted");
  expect(within(tableRow()).getByRole("button", { name: /^Issue / })).toBeInTheDocument();
  expect(screen.queryByText(REASON)).not.toBeInTheDocument();
});

test.each(["", "suspension", "unexpected_stage"])("'%s' has no Mark as complied", (stage) => {
  mockCtx.establishments = [record(stage)];
  render(<PermitMonitoring />);
  expect(compliedButton()).not.toBeInTheDocument();
});

test("admin sees it", () => {
  mockRole = "admin";
  render(<PermitMonitoring />);
  expect(compliedButton()).toBeInTheDocument();
});

test.each(["tourism", "tourist", "establishment", "", undefined])("role %s does not see it", (role) => {
  mockRole = role;
  render(<PermitMonitoring />);
  expect(compliedButton()).not.toBeInTheDocument();
});

test.each(["for_completion", "violation", "not_yet_inspected"])(
  "%s: muted with the reason, and clicking explains instead of calling the API", (compliance) => {
    mockCtx.establishments = [record("nov_1", compliance)];
    render(<PermitMonitoring />);
    expect(compliedButton()).toHaveClass("is-muted");
    expect(compliedButton()).toHaveAccessibleDescription(REASON);
    expect(within(tableRow()).getByText(REASON)).toBeInTheDocument();
    fireEvent.click(compliedButton());
    expect(dialog()).toHaveTextContent("Needs a passing re-inspection first");
    expect(within(dialog()).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(dialog()).queryByRole("button", { name: "Mark as complied" })).not.toBeInTheDocument();
    fireEvent.click(within(dialog()).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(markSanitationEnforcementComplied).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

test("the dialog names the establishment and stage, and Cancel sends nothing", () => {
  mockCtx.establishments = [record("nov_2")];
  render(<PermitMonitoring />);
  openDialog();
  expect(within(dialog()).getByRole("heading")).toHaveTextContent("Mark Synthetic cafe as complied?");
  expect(dialog()).toHaveTextContent(
    "The Notice of Violation 2 stage will be closed and the enforcement stage returns to Not recorded. " +
    "The Notice of Violation 2 stays in the Activity Log."
  );
  expect(noteBox()).toBeRequired();
  expect(noteBox()).toHaveAttribute("maxlength", "150");
  expect(noteBox()).toHaveFocus();
  fireEvent.click(within(dialog()).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(markSanitationEnforcementComplied).not.toHaveBeenCalled();
  expect(issueSanitationEnforcementStage).not.toHaveBeenCalled();
  expect(mockNavigate).not.toHaveBeenCalled();
});

test.each(["", "   \n "])("a blank note (%j) is not sent", (note) => {
  render(<PermitMonitoring />);
  openDialog(note);
  fireEvent.click(confirmButton());
  expect(within(dialog()).getByRole("alert")).toHaveTextContent("Enter a compliance note.");
  expect(markSanitationEnforcementComplied).not.toHaveBeenCalled();
});

test("sends id, expected stage and the trimmed note, once", async () => {
  let resolve;
  markSanitationEnforcementComplied.mockImplementation(() => new Promise((done) => { resolve = done; }));
  mockCtx.establishments = [record("nov_3")];
  render(<PermitMonitoring />);
  openDialog("  Grease trap installed.  ");
  const button = confirmButton();
  fireEvent.click(button);
  fireEvent.click(button);
  expect(button).toBeDisabled();
  expect(within(dialog()).getByRole("button", { name: "Cancel" })).toBeDisabled();
  expect(markSanitationEnforcementComplied).toHaveBeenCalledTimes(1);
  expect(markSanitationEnforcementComplied).toHaveBeenCalledWith(7, "nov_3", "Grease trap installed.");
  await act(async () => resolve({ changed: true }));
});

test("success closes the dialog and the refreshed row reads Not recorded, next Warning", async () => {
  const view = render(<PermitMonitoring />);
  mockCtx.refreshEstablishments.mockImplementation(async () => {
    mockCtx.establishments = [record("")];
    return mockCtx.establishments;
  });
  openDialog("Fixed.");
  fireEvent.click(confirmButton());
  expect(await screen.findByRole("status")).toHaveTextContent("Synthetic cafe marked as complied");
  view.rerender(<PermitMonitoring />);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(mockCtx.refreshEstablishments).toHaveBeenCalledTimes(1);
  expect(mockCtx.refreshPermitData).toHaveBeenCalledTimes(1);
  expect(within(tableRow()).getByText("Not recorded")).toBeInTheDocument();
  expect(within(tableRow()).getByText("Next: Warning")).toBeInTheDocument();
  expect(compliedButton()).not.toBeInTheDocument();
  expect(tableRow()).not.toHaveTextContent(/Complied \w{3}/);
});

test.each([
  [{ detail: "Needs a passing re-inspection first.", code: "not_good_standing" }, "Needs a passing re-inspection first."],
  [{ detail: "Suspension is final.", code: "suspension_final" }, "Suspension is final."],
  [{ note: ["Ensure this field has no more than 150 characters."] }, "no more than 150 characters"],
])("a refused request (%j) is shown in the dialog and keeps the note", async (details, shown) => {
  markSanitationEnforcementComplied.mockRejectedValue(
    Object.assign(new Error("Refused"), { status: 400, details }));
  render(<PermitMonitoring />);
  openDialog("Fixed.");
  fireEvent.click(confirmButton());
  await waitFor(() => expect(within(dialog()).getByRole("alert")).toHaveTextContent(shown));
  expect(noteBox()).toHaveValue("Fixed.");
  expect(mockCtx.refreshEstablishments).toHaveBeenCalledTimes(1);
});

test.each([
  [{ code: "stale_enforcement_stage", detail: "The enforcement stage changed. Refresh before issuing another stage." }, "The enforcement stage changed"],
  [{ code: "establishment_archived", detail: "This establishment is archived." }, "This establishment is archived."],
])("a 409 (%j) is shown, records refresh and it cannot be sent again", async (details, shown) => {
  markSanitationEnforcementComplied.mockRejectedValue(
    Object.assign(new Error("Conflict"), { status: 409, details }));
  render(<PermitMonitoring />);
  openDialog("Fixed.");
  fireEvent.click(confirmButton());
  await waitFor(() => expect(within(dialog()).getByRole("alert")).toHaveTextContent(shown));
  expect(confirmButton()).toBeDisabled();
  expect(mockCtx.refreshEstablishments).toHaveBeenCalledTimes(1);
  expect(markSanitationEnforcementComplied).toHaveBeenCalledTimes(1);
});

test("a failed refresh after success blocks further enforcement actions", async () => {
  mockCtx.refreshEstablishments.mockRejectedValueOnce(new Error("Offline"));
  render(<PermitMonitoring />);
  openDialog("Fixed.");
  fireEvent.click(confirmButton());
  expect(await screen.findByRole("alert")).toHaveTextContent("could not be refreshed");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(compliedButton()).toBeDisabled();
  expect(screen.getByRole("button", { name: /^Issue / })).toBeDisabled();
});
