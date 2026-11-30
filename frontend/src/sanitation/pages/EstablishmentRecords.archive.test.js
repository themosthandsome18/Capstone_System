/**
 * Establishment Records: Archive instead of Delete (backend 0087).
 * No Delete anywhere; Archive in the row "⋯" menu with a confirmation dialog (nothing is
 * deleted, optional reason); Active (default) / Archived / All; archived rows show a grey
 * badge and "Archived <date> by <user> · <reason>" with View and Restore only; the detail
 * view shows the archived banner with every change action disabled; CSV follows the view.
 * Only admin, the Sanitation head and Office accounts (staff access admin/head/manager) see
 * Archive and Restore.
 */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: jest.fn().mockResolvedValue(null),
  uploadFrontPhoto: jest.fn(),
  validatePhotoFile: jest.fn(),
}));
jest.mock("react-router-dom", () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true });
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({ QRCodeSVG: () => null }));
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: "sanitation" }) }));
jest.mock("../../shared/csvExport", () => ({ datedCsvFilename: (name) => `${name}.csv`, exportCsv: jest.fn() }));
const mockAccess = jest.fn();
jest.mock("../services/sanitationApi", () => ({
  ...jest.requireActual("../services/sanitationApi"),
  fetchSanitaryStaffAccess: () => mockAccess(),
}));

/* eslint-disable import/first */
import EstablishmentRecords from "./EstablishmentRecords";
import { exportCsv } from "../../shared/csvExport";
import { archivedLine, canArchiveWith, currentEstablishments, matchesArchiveView } from "../utils/establishmentArchive";
/* eslint-enable import/first */

const BASE = {
  owner_name: "Juan Dela Cruz", business_type: 13, business_type_name: "Public Market Stall", permit_size: "sp",
  permit_size_label: "SP", barangay: "Daungan", address: "12 Rizal St", contact_number: "", has_permit: true,
  permit_number: "SP-1", permit_issued_date: "2026-02-01", permit_expiry_date: "2026-12-31",
  compliance_status: "good_standing", compliance_status_label: "Good Standing", permit_status: "active",
  permit_status_label: "Active", latitude: 14.19, longitude: 121.73, remarks: "", open_complaints: 0,
  is_archived: false, archived_at: null, archived_by_name: "", archive_reason: "",
};
const ACTIVE = { ...BASE, id: 501, business_name: "Existing Bakery" };
const ARCHIVED = {
  ...BASE, id: 502, business_name: "Closed Carinderia", permit_number: "SP-2", is_archived: true,
  archived_at: "2026-11-30T03:00:00Z", archived_by_name: "Sol Staff", archive_reason: "Business closed",
};

const mockCtx = {
  establishments: [ACTIVE, ARCHIVED], businessTypes: [{ id: 13, name: "Public Market Stall", requirements: [] }],
  inspections: [], complaintData: { rows: [] }, renewalData: { rows: [] }, barangays: [], loading: false, error: "",
  createEstablishment: jest.fn(), updateEstablishment: jest.fn(), archiveEstablishment: jest.fn(),
  restoreEstablishment: jest.fn(), refreshEstablishments: jest.fn(),
};
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

beforeEach(() => {
  // CRA resets mock implementations before each test.
  require("../services/frontPhotoApi").fetchFrontPhoto.mockResolvedValue(null);
  mockAccess.mockReset().mockResolvedValue({ access: "manager" });
  mockCtx.archiveEstablishment.mockReset().mockResolvedValue({ ...ACTIVE, is_archived: true });
  mockCtx.restoreEstablishment.mockReset().mockResolvedValue({ ...ARCHIVED, is_archived: false });
  exportCsv.mockClear();
});

const rows = () => [...document.querySelectorAll(".establishment-table-wrap tbody tr")];
const view = (name) => screen.getByRole("button", { name });
async function renderPage() {
  render(<EstablishmentRecords />);
  await waitFor(() => expect(mockAccess).toHaveBeenCalled());
}

test("there is no Delete action anywhere", async () => {
  await renderPage();
  fireEvent.click(view("All"));
  expect(screen.queryByTitle("Delete establishment")).toBeNull();
  expect(screen.queryByRole("button", { name: /delete/i })).toBeNull();
});

test("Active is the default view; Archived and All switch the list", async () => {
  await renderPage();
  expect(view("Active")).toHaveAttribute("aria-pressed", "true");
  expect(rows().map((row) => row.textContent)).toEqual([expect.stringContaining("Existing Bakery")]);
  fireEvent.click(view("Archived"));
  expect(view("Archived")).toHaveAttribute("aria-pressed", "true");
  expect(rows().map((row) => row.textContent)).toEqual([expect.stringContaining("Closed Carinderia")]);
  fireEvent.click(view("All"));
  expect(rows()).toHaveLength(2);
});

test("Archive is in the row menu and asks for confirmation with an optional reason", async () => {
  await renderPage();
  const menu = await screen.findByRole("button", { name: "More actions for Existing Bakery" });
  fireEvent.click(menu);
  fireEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
  const dialog = screen.getByRole("dialog", { name: "Archive Existing Bakery?" });
  expect(dialog).toHaveTextContent("Nothing is deleted");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog", { name: "Archive Existing Bakery?" })).toBeNull();
  expect(mockCtx.archiveEstablishment).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "More actions for Existing Bakery" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
  const again = screen.getByRole("dialog", { name: "Archive Existing Bakery?" });
  fireEvent.change(within(again).getByLabelText("Reason (optional)"), { target: { value: "  Closed for good  " } });
  fireEvent.click(within(again).getByRole("button", { name: "Archive" }));
  await waitFor(() => expect(mockCtx.archiveEstablishment).toHaveBeenCalledWith(501, "Closed for good"));
  expect(await screen.findByRole("status")).toHaveTextContent("Existing Bakery was archived. Nothing was deleted");
});

test("a refused archive keeps the dialog open with the server's message", async () => {
  mockCtx.archiveEstablishment.mockRejectedValue(new Error("Only an administrator, the Sanitation head or an Office account can archive or restore establishments."));
  await renderPage();
  fireEvent.click(await screen.findByRole("button", { name: "More actions for Existing Bakery" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }));
  expect(await within(screen.getByRole("dialog")).findByRole("alert")).toHaveTextContent("Only an administrator");
});

test("archived rows: grey badge, who/when/why, View and Restore only", async () => {
  await renderPage();
  fireEvent.click(view("Archived"));
  const [row] = rows();
  expect(row).toHaveClass("is-archived");
  expect(within(row).getByText("Archived")).toHaveClass("establishment-archived-badge");
  expect(within(row).getByText("Archived Nov 30, 2026 by Sol Staff · Business closed")).toBeInTheDocument();
  expect(within(row).getByTitle("View establishment")).toBeInTheDocument();
  expect(within(row).queryByTitle("Edit establishment")).toBeNull();
  expect(within(row).queryByRole("button", { name: /More actions/ })).toBeNull();
  fireEvent.click(await within(row).findByRole("button", { name: "Restore" }));
  await waitFor(() => expect(mockCtx.restoreEstablishment).toHaveBeenCalledWith(502));
  expect(await screen.findByRole("status")).toHaveTextContent("Closed Carinderia was restored");
});

test("field and unclassified accounts see neither Archive nor Restore", async () => {
  mockAccess.mockRejectedValue(Object.assign(new Error("forbidden"), { status: 403 }));
  await renderPage();
  expect(screen.queryByRole("button", { name: /More actions/ })).toBeNull();
  fireEvent.click(view("Archived"));
  expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
});

test("the detail of an archived record shows the banner and disables every change", async () => {
  await renderPage();
  fireEvent.click(view("Archived"));
  fireEvent.click(within(rows()[0]).getByTitle("View establishment"));
  const dialog = screen.getByRole("dialog", { name: "Closed Carinderia establishment details" });
  expect(within(dialog).getByRole("note")).toHaveTextContent("Archived Nov 30, 2026 by Sol Staff · Business closed");
  expect(within(dialog).getByRole("note")).toHaveTextContent("Restore it first to make changes");
  expect(within(dialog).getByRole("button", { name: /Edit/ })).toBeDisabled();
  expect(within(dialog).getByRole("button", { name: /Reset tracking code/ })).toBeDisabled();
  expect(within(dialog).getByText(/the photo can be viewed but not changed/)).toBeInTheDocument();
  expect(within(dialog).getByRole("button", { name: /Print/ })).toBeEnabled();
});

test("the detail of an active record has no banner and its actions stay enabled", async () => {
  await renderPage();
  fireEvent.click(within(rows()[0]).getByTitle("View establishment"));
  const dialog = screen.getByRole("dialog", { name: "Existing Bakery establishment details" });
  expect(within(dialog).queryByRole("note")).toBeNull();
  expect(within(dialog).getByRole("button", { name: /Edit/ })).toBeEnabled();
});

test("CSV follows the current view and says which records are archived", async () => {
  await renderPage();
  fireEvent.click(view("Archived"));
  fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
  const [, headers, data] = exportCsv.mock.calls[0];
  expect(data).toHaveLength(1);
  expect(data[0][headers.indexOf("Business Name")]).toBe("Closed Carinderia");
  expect(data[0][headers.indexOf("Record Status")]).toBe("Archived");
  fireEvent.click(view("All"));
  fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
  expect(exportCsv.mock.calls[1][2]).toHaveLength(2);
});

test("helpers: current list, views, access and the archived line", () => {
  expect(currentEstablishments([ACTIVE, ARCHIVED])).toEqual([ACTIVE]);
  expect([matchesArchiveView(ARCHIVED, "active"), matchesArchiveView(ARCHIVED, "archived"),
    matchesArchiveView(ACTIVE, "all")]).toEqual([false, true, true]);
  expect(["admin", "head", "manager", "read_only", "none"].map((access) => canArchiveWith({ access })))
    .toEqual([true, true, true, false, false]);
  expect(canArchiveWith(null)).toBe(false);
  expect(archivedLine({ ...ARCHIVED, archived_by_name: "", archive_reason: "" })).toBe("Archived Nov 30, 2026");
  expect(archivedLine(ACTIVE)).toBe("");
});
