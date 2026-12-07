// S23: lifting a Suspension from the establishment edit form.
import React from "react";
import "@testing-library/jest-dom";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import EstablishmentRecords from "./EstablishmentRecords";

jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: jest.fn().mockResolvedValue(null),
  uploadFrontPhoto: jest.fn(),
  validatePhotoFile: jest.fn(),
}));
jest.mock(
  "react-router-dom",
  () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true }
);
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({ QRCodeSVG: () => null }));
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: "sanitation" }) }));
jest.mock("../../shared/csvExport", () => ({ datedCsvFilename: (name) => name, exportCsv: jest.fn() }));

let mockCtx;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const HELPER = "This lifts the Suspension. The enforcement stage returns to Not recorded and the reason is saved in the Activity Log.";
const NEEDS = "Needs a passing re-inspection first.";

function record(overrides = {}) {
  return {
    id: 601, business_name: "Suspended Bakery", owner_name: "Juan Dela Cruz", business_type: 13,
    business_type_name: "Public Market Stall", permit_size: "sp", permit_size_label: "SP",
    barangay: "Daungan", address: "12 Rizal St", contact_number: "09171234567", has_permit: true,
    permit_number: "SP-2026-601", permit_issued_date: "2026-02-01", permit_expiry_date: "2026-12-31",
    compliance_status: "good_standing", compliance_status_label: "Good Standing",
    permit_status: "suspended", permit_status_label: "Suspended", enforcement_stage: "suspension",
    latitude: null, longitude: null, remarks: "", open_complaints: 0, account_username: null,
    ...overrides,
  };
}

function openEdit(overrides) {
  mockCtx.establishments = [record(overrides)];
  render(<EstablishmentRecords />);
  fireEvent.click(screen.getByTitle("Edit establishment"));
  return screen.getByRole("dialog");
}
const permitSelect = (form) => within(form).getByText("Permit Status").closest("label").querySelector("select");
const choose = (form, value) => fireEvent.change(permitSelect(form), { target: { value } });
const reasonBox = (form) => within(form).queryByRole("textbox", { name: "Reason for reinstatement" });
const save = (form) => fireEvent.click(within(form).getByRole("button", { name: "Save Changes" }));

beforeEach(() => {
  jest.clearAllMocks();
  require("../services/frontPhotoApi").fetchFrontPhoto.mockResolvedValue(null);
  mockCtx = {
    establishments: [], businessTypes: [{ id: 13, name: "Public Market Stall", requirements: [] }],
    inspections: [], complaintData: { rows: [] }, renewalData: { rows: [] }, loading: false, error: "",
    createEstablishment: jest.fn(), updateEstablishment: jest.fn().mockResolvedValue({}),
  };
});
afterEach(cleanup);

test.each(["active", "renewal_due", "conditional"])("suspended + %s asks for a reason", (status) => {
  const form = openEdit();
  expect(reasonBox(form)).not.toBeInTheDocument();
  choose(form, status);
  expect(reasonBox(form)).toBeRequired();
  expect(reasonBox(form)).toHaveAttribute("maxlength", "150");
  expect(reasonBox(form)).toHaveAccessibleDescription(HELPER);
  expect(within(form).queryByText(NEEDS)).not.toBeInTheDocument();
});

test("choosing Suspended again hides the reason box", () => {
  const form = openEdit();
  choose(form, "active");
  choose(form, "suspended");
  expect(reasonBox(form)).not.toBeInTheDocument();
});

test.each(["", "warning", "nov_3"])("a record at stage '%s' is never asked", (stage) => {
  const form = openEdit({ enforcement_stage: stage, permit_status: "conditional", permit_status_label: "Conditional" });
  choose(form, "active");
  expect(reasonBox(form)).not.toBeInTheDocument();
});

test("No Permit is not a reinstatement", () => {
  const form = openEdit();
  fireEvent.change(within(form).getByText("Has Permit?").closest("label").querySelector("select"),
    { target: { value: "no" } });
  expect(reasonBox(form)).not.toBeInTheDocument();
});

test.each(["", "   \n "])("a blank reason (%j) is not sent", async (reason) => {
  const form = openEdit();
  choose(form, "active");
  fireEvent.change(reasonBox(form), { target: { value: reason } });
  save(form);
  expect(await within(form).findByRole("alert")).toHaveTextContent("Enter a reason for reinstatement.");
  expect(mockCtx.updateEstablishment).not.toHaveBeenCalled();
});

test("the PATCH carries the status and the trimmed reason", async () => {
  const form = openEdit();
  choose(form, "conditional");
  fireEvent.change(reasonBox(form), { target: { value: "  Passed re-inspection.  " } });
  save(form);
  await waitFor(() => expect(mockCtx.updateEstablishment).toHaveBeenCalledWith(601, {
    permit_status: "conditional", reinstatement_reason: "Passed re-inspection.",
  }));
});

test("an unrelated edit of a suspended record sends no reason", async () => {
  const form = openEdit();
  choose(form, "active");
  fireEvent.change(reasonBox(form), { target: { value: "Typed then reverted" } });
  choose(form, "suspended");
  fireEvent.change(within(form).getByText("Contact Number").closest("label").querySelector("input"),
    { target: { value: "09990000000" } });
  save(form);
  await waitFor(() => expect(mockCtx.updateEstablishment).toHaveBeenCalledWith(601, { contact_number: "09990000000" }));
});

test.each(["for_completion", "violation", "not_yet_inspected"])(
  "%s: says a re-inspection is needed under Permit Status and blocks the save", async (compliance) => {
    const form = openEdit({ compliance_status: compliance });
    choose(form, "active");
    expect(permitSelect(form)).toHaveAccessibleDescription(NEEDS);
    fireEvent.change(reasonBox(form), { target: { value: "Fixed" } });
    save(form);
    expect(await within(form).findByRole("alert")).toHaveTextContent(NEEDS);
    expect(mockCtx.updateEstablishment).not.toHaveBeenCalled();
  });

test("a server refusal is shown in the form and keeps the reason", async () => {
  mockCtx.updateEstablishment.mockRejectedValue(Object.assign(new Error("Refused"), {
    status: 400, details: { code: "not_good_standing", detail: NEEDS },
  }));
  const form = openEdit();
  choose(form, "active");
  fireEvent.change(reasonBox(form), { target: { value: "Fixed" } });
  save(form);
  expect(await within(form).findByRole("alert")).toHaveTextContent(NEEDS);
  expect(reasonBox(form)).toHaveValue("Fixed");
});

// The error line is at the bottom of a scrolling dialog with a pinned Save button.
test("a refused save scrolls the form to its message, every time", async () => {
  const original = Element.prototype.scrollIntoView;
  const scrolled = [];
  Element.prototype.scrollIntoView = function scrollIntoView() { scrolled.push(this.textContent); };
  try {
    const form = openEdit();
    choose(form, "active");
    save(form);
    await within(form).findByRole("alert");
    await waitFor(() => expect(scrolled).toEqual(["Enter a reason for reinstatement."]));
    save(form);
    await waitFor(() => expect(scrolled).toHaveLength(2));
  } finally {
    Element.prototype.scrollIntoView = original;
  }
});
