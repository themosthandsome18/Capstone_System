/**
 * SAN-25b: one Print with the owner's permanent tracking code and a QR of the
 * plain code; staff "Reset tracking code". The code is fetched only at print
 * or reset time and never kept on the page.
 */
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true }
);
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({
  QRCodeSVG: ({ id, value, role, "aria-label": label }) => <svg id={id} data-value={value} role={role} aria-label={label} />,
}));
jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: () => Promise.resolve(null),
  uploadFrontPhoto: () => Promise.resolve(false),
  validatePhotoFile: () => {},
}));
jest.mock("../../shared/csvExport", () => ({
  datedCsvFilename: (name) => `${name}.csv`,
  exportCsv: jest.fn(),
}));
const mockAuth = { role: "sanitation" };
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => mockAuth }));
jest.mock("../services/sanitationApi", () => ({
  fetchOwnerTrackingCode: jest.fn(),
  resetOwnerTrackingCode: jest.fn(),
  issueOwnerTrackingCode: jest.fn(),
}));

import EstablishmentRecords from "./EstablishmentRecords";
import * as api from "../services/sanitationApi";

const CODE = "MBN-7KQ4-XP2M";
const NEW_CODE = "MBN-9QRS-TUVW";
const RECORD = {
  id: 801,
  business_name: "FreshCut Barber",
  owner_name: "Synthetic Owner",
  business_type: 9,
  business_type_name: "Massage / Physical Therapy",
  permit_size: "sp",
  permit_size_label: "SP",
  barangay: "Daungan",
  address: "Synthetic Address",
  contact_number: "09170000000",
  has_permit: true,
  permit_number: "SP-2026-0801",
  permit_issued_date: "2026-01-10",
  permit_expiry_date: "2026-12-31",
  compliance_status: "good_standing",
  compliance_status_label: "Good Standing",
  permit_status: "active",
  permit_status_label: "Active",
  latitude: null,
  longitude: null,
  remarks: "",
  open_complaints: 0,
  tracking_code_issued_at: null,
  tracking_code_issued_by_name: "",
};
const slip = (code) => ({
  tracking_code: code,
  issued_at: "2026-11-22T09:00:00+08:00",
  issued_by: "Maria Santos",
  establishment: { id: 801, business_name: RECORD.business_name },
});

const mockCtx = {
  establishments: [RECORD],
  businessTypes: [],
  inspections: [],
  complaintData: { rows: [] },
  renewalData: { rows: [] },
  loading: false,
  error: "",
  createEstablishment: jest.fn(),
  updateEstablishment: jest.fn(),
  deleteEstablishment: jest.fn(),
  refreshEstablishments: jest.fn(),
};
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

let windows;
function fakeWindow() {
  const win = {
    written: [],
    closed: false,
    document: {
      open: jest.fn(() => { win.written = []; }),
      write: jest.fn((html) => win.written.push(html)),
      close: jest.fn(),
    },
    close: jest.fn(() => { win.closed = true; }),
    focus: jest.fn(),
    print: jest.fn(),
  };
  windows.push(win);
  return win;
}
const html = (win) => win.written.join("");
const parse = (win) => new DOMParser().parseFromString(html(win), "text/html");

function apiError(status, details) {
  const error = new Error("Sanitation API request failed.");
  error.status = status;
  error.details = details;
  return error;
}

function openRecord() {
  render(<EstablishmentRecords />);
  const row = document.querySelector(".establishment-table-wrap tbody tr");
  fireEvent.click(within(row).getByTitle("View establishment"));
  return screen.getByRole("dialog");
}

const storageWrites = [];
let consoleSpies;

beforeEach(() => {
  windows = [];
  mockAuth.role = "sanitation";
  mockCtx.refreshEstablishments.mockResolvedValue([{ ...RECORD, tracking_code_issued_at: "2026-11-22T01:00:00Z", tracking_code_issued_by_name: "Maria Santos" }]);
  jest.spyOn(window, "open").mockImplementation(() => fakeWindow());
  storageWrites.length = 0;
  jest.spyOn(Storage.prototype, "setItem").mockImplementation((key, value) => storageWrites.push(`${key}=${value}`));
  consoleSpies = ["log", "info", "warn", "error", "debug"].map((name) => jest.spyOn(console, name));
});

afterEach(() => {
  // Privacy: no code ever reaches storage, the console, the page, the URL or a title.
  for (const code of [CODE, NEW_CODE]) {
    expect(storageWrites.join("\n")).not.toContain(code);
    for (const spy of consoleSpies) {
      expect(JSON.stringify(spy.mock.calls)).not.toContain(code);
    }
    expect(document.body.innerHTML).not.toContain(code);
    expect(window.location.href).not.toContain(code);
    for (const win of windows) {
      const title = parse(win).querySelector("title")?.textContent || "";
      expect(title).not.toContain(code);
    }
  }
  expect(api.issueOwnerTrackingCode).not.toHaveBeenCalled();
  cleanup();
  jest.restoreAllMocks();
});

test("the record has one Print button and no Owner's Slip button", () => {
  const modal = openRecord();
  expect(within(modal).getAllByRole("button", { name: /^Print$/ })).toHaveLength(1);
  expect(within(modal).queryByRole("button", { name: /Owner's Slip/ })).toBeNull();
  expect(within(modal).getByRole("button", { name: "Reset tracking code" })).toBeTruthy();
  expect(screen.queryByTitle("Print Owner's Slip")).toBeNull();
});

test("200: prints the record with the code and a QR whose payload is exactly the code", async () => {
  api.fetchOwnerTrackingCode.mockResolvedValue(slip(CODE));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));

  expect(window.open).toHaveBeenCalledTimes(1); // opened on the click, before the answer
  await waitFor(() => expect(windows[0].print).toHaveBeenCalledTimes(1));
  expect(api.fetchOwnerTrackingCode).toHaveBeenCalledWith(801);
  const doc = parse(windows[0]);
  expect(doc.querySelector(".print-qr-code svg").getAttribute("data-value")).toBe(CODE);
  expect(doc.querySelector(".print-tracking-code").textContent).toBe(CODE);
  const text = doc.body.textContent;
  expect(text).toContain("This code is PRIVATE. Do not post it. It is different from the permit number.");
  expect(text).toContain("Establishment Portal");
  expect(text).toContain("Check your sanitary permit status");
  expect(text).toContain("scan this QR or type the tracking code");
  expect(text).toContain("Sanitary Establishment Record");
  expect(html(windows[0])).not.toContain("/verify-permit/");
  expect(api.resetOwnerTrackingCode).not.toHaveBeenCalled();
});

test("the printout shows the real business type, with the category labelled as such", async () => {
  api.fetchOwnerTrackingCode.mockResolvedValue(slip(CODE));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  await waitFor(() => expect(windows[0].print).toHaveBeenCalled());
  const boxes = Object.fromEntries([...parse(windows[0]).querySelectorAll(".grid .box")].map(
    (box) => [box.querySelector("span").textContent, box.querySelector("strong").textContent]
  ));
  expect(boxes["Business Type"]).toBe("Massage / Physical Therapy");
  expect(boxes["Business Category"]).toBe("Public Places");
});

test("printing twice prints the same code from the server each time", async () => {
  api.fetchOwnerTrackingCode.mockResolvedValue(slip(CODE));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  await waitFor(() => expect(windows[0].print).toHaveBeenCalled());
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  await waitFor(() => expect(windows[1].print).toHaveBeenCalled());
  expect(api.fetchOwnerTrackingCode).toHaveBeenCalledTimes(2);
  expect(parse(windows[1]).querySelector(".print-qr-code svg").getAttribute("data-value")).toBe(CODE);
});

test("409: asks to generate; Generate resets once and prints the new code", async () => {
  api.fetchOwnerTrackingCode.mockRejectedValue(apiError(409, { code: "no_reprintable_code", detail: "No reprintable code." }));
  api.resetOwnerTrackingCode.mockResolvedValue(slip(NEW_CODE));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));

  const dialog = await screen.findByRole("alertdialog", { name: "Generate a tracking code" });
  expect(windows[0].close).toHaveBeenCalled();
  expect(dialog.textContent).toContain(
    "This establishment has no permanent tracking code yet. Generate one now? The owner will use it in the mobile app."
  );
  fireEvent.click(within(dialog).getByRole("button", { name: "Generate" }));
  fireEvent.click(within(dialog).getByRole("button", { name: /Generat/ }));
  await waitFor(() => expect(windows[1].print).toHaveBeenCalledTimes(1));
  expect(api.resetOwnerTrackingCode).toHaveBeenCalledTimes(1);
  expect(api.resetOwnerTrackingCode).toHaveBeenCalledWith(801);
  expect(parse(windows[1]).querySelector(".print-qr-code svg").getAttribute("data-value")).toBe(NEW_CODE);
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  await waitFor(() => expect(mockCtx.refreshEstablishments).toHaveBeenCalled());
});

test("409: Cancel does nothing", async () => {
  api.fetchOwnerTrackingCode.mockRejectedValue(apiError(409, { code: "no_reprintable_code", detail: "x" }));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  const dialog = await screen.findByRole("alertdialog", { name: "Generate a tracking code" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(api.resetOwnerTrackingCode).not.toHaveBeenCalled();
  expect(windows).toHaveLength(1);
  expect(windows[0].print).not.toHaveBeenCalled();
});

test("503: shows the server message and offers a record-only print with a visible note", async () => {
  api.fetchOwnerTrackingCode.mockRejectedValue(apiError(503, {
    detail: "Tracking code encryption is not configured on the server (TRACKING_CODE_ENCRYPTION_KEY is missing or invalid).",
  }));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  const dialog = await screen.findByRole("alertdialog", { name: "Tracking code unavailable" });
  expect(dialog.textContent).toContain("Tracking code encryption is not configured on the server");
  expect(windows[0].close).toHaveBeenCalled();

  fireEvent.click(within(dialog).getByRole("button", { name: "Print record without tracking code" }));
  expect(windows[1].print).toHaveBeenCalledTimes(1);
  const doc = parse(windows[1]);
  expect(doc.body.textContent).toContain("Tracking code not included");
  expect(doc.querySelector(".print-qr-code")).toBeNull();
  expect(doc.querySelector(".print-tracking-code")).toBeNull();
  expect(api.resetOwnerTrackingCode).not.toHaveBeenCalled();
});

test("other errors print nothing and show a message", async () => {
  api.fetchOwnerTrackingCode.mockRejectedValue(apiError(500, { detail: "Server error." }));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  await waitFor(() => expect(within(modal).getByRole("alert").textContent).toContain("Nothing was printed. Server error."));
  expect(windows[0].close).toHaveBeenCalled();
  expect(windows[0].print).not.toHaveBeenCalled();
});

test("a blocked pop-up makes no request", () => {
  window.open.mockImplementation(() => null);
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));
  expect(api.fetchOwnerTrackingCode).not.toHaveBeenCalled();
  expect(within(modal).getByRole("alert").textContent).toMatch(/pop-up/i);
});

test("reset: explicit confirmation, one request even on double click, then Print now", async () => {
  let resolveReset;
  api.resetOwnerTrackingCode.mockReturnValue(new Promise((resolve) => { resolveReset = resolve; }));
  api.fetchOwnerTrackingCode.mockResolvedValue(slip(NEW_CODE));
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: "Reset tracking code" }));

  const dialog = screen.getByRole("alertdialog", { name: "Reset tracking code" });
  expect(dialog.textContent).toContain("The old code and any printed copy stop working immediately");
  expect(dialog.textContent).toContain("the owner must get the new printout");
  expect(api.resetOwnerTrackingCode).not.toHaveBeenCalled();

  const confirm = within(dialog).getByRole("button", { name: "Reset code" });
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  expect(api.resetOwnerTrackingCode).toHaveBeenCalledTimes(1);
  expect(within(dialog).getByRole("button", { name: /Resetting/ }).disabled).toBe(true);
  await act(async () => resolveReset(slip(NEW_CODE)));

  const done = await screen.findByText("New tracking code generated");
  expect(window.open).not.toHaveBeenCalled(); // reset alone prints nothing
  fireEvent.click(within(done.closest("section")).getByRole("button", { name: /Print now/ }));
  await waitFor(() => expect(windows[0].print).toHaveBeenCalled());
  expect(api.fetchOwnerTrackingCode).toHaveBeenCalledTimes(1);
  expect(api.resetOwnerTrackingCode).toHaveBeenCalledTimes(1);
});

test("reset: Cancel sends nothing", () => {
  const modal = openRecord();
  fireEvent.click(within(modal).getByRole("button", { name: "Reset tracking code" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(api.resetOwnerTrackingCode).not.toHaveBeenCalled();
});

test("only admin and sanitation staff see Reset tracking code", () => {
  for (const role of ["tourism", "establishment", ""]) {
    mockAuth.role = role;
    const modal = openRecord();
    expect(within(modal).queryByRole("button", { name: "Reset tracking code" })).toBeNull();
    cleanup();
  }
  mockAuth.role = "admin";
  expect(within(openRecord()).getByRole("button", { name: "Reset tracking code" })).toBeTruthy();
});
