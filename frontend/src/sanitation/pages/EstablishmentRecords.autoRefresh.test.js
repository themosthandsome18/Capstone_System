/**
 * Phase A background refresh: the read-only detail view follows the refreshed
 * record by ID, while filters and an open editor keep what staff entered.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, within } from "@testing-library/react";

jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: () => Promise.resolve(null),
  uploadFrontPhoto: () => Promise.resolve(null),
  validatePhotoFile: () => "",
}));
jest.mock("react-router-dom", () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true });
jest.mock("../../shared/LocationPicker", () => () => null);
// The sitio picker loads its list over HTTP; this suite must make no requests.
jest.mock("../components/SitioField", () => {
  const actual = jest.requireActual("../components/SitioField");
  return { __esModule: true, ...actual, default: () => null };
});
jest.mock("qrcode.react", () => ({ QRCodeSVG: () => null }));
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: "sanitation" }) }));
jest.mock("../../shared/csvExport", () => ({ datedCsvFilename: (name) => `${name}.csv`, exportCsv: jest.fn() }));

const RECORD = {
  id: 41, business_name: "Synthetic Cove Est", owner_name: "Synthetic Owner", business_type: 18,
  business_type_name: "Resort / Picnic Ground", permit_size: "large", permit_size_label: "Large",
  barangay: "Abo-abo", address: "Synthetic", contact_number: "", has_permit: true, permit_number: "LG-1",
  permit_issued_date: null, permit_expiry_date: null, compliance_status: "for_completion",
  compliance_status_label: "For Completion", permit_status: "active", permit_status_label: "Active",
  latitude: null, longitude: null, remarks: "", open_complaints: 0, account_username: null,
};
const OTHER = { ...RECORD, id: 42, business_name: "Synthetic Other Est", barangay: "Daungan" };
const mockCtx = {
  establishments: [RECORD, OTHER], businessTypes: [{ id: 18, name: "Resort / Picnic Ground", requirements: [] }],
  inspections: [], complaintData: { rows: [] }, renewalData: { rows: [] }, loading: false, error: "",
  createEstablishment: jest.fn(), updateEstablishment: jest.fn(), deleteEstablishment: jest.fn(),
};
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const EstablishmentRecords = require("./EstablishmentRecords").default;

beforeEach(() => { mockCtx.establishments = [RECORD, OTHER]; mockCtx.inspections = []; });

function refreshContext(establishments, inspections = mockCtx.inspections) {
  mockCtx.establishments = establishments;
  mockCtx.inspections = inspections;
}

test("the open detail view shows the refreshed record, resolved by ID", async () => {
  const view = render(<EstablishmentRecords />);
  await act(async () => {});
  fireEvent.click(screen.getAllByTitle("View establishment")[0]);
  await act(async () => {});
  const dialog = screen.getByRole("dialog", { name: "Synthetic Cove Est establishment details" });
  expect(dialog).toHaveTextContent("For Completion");
  refreshContext([{ ...RECORD, compliance_status: "violation", compliance_status_label: "Violation" }, OTHER],
    [{ id: 9, establishment: 41, is_draft: false, inspection_date: "2026-11-20", status_after_inspection: "violation",
      status_after_inspection_label: "Violation", checklist_items: [] }]);
  view.rerender(<EstablishmentRecords />);
  await act(async () => {});
  const refreshed = screen.getByRole("dialog", { name: "Synthetic Cove Est establishment details" });
  expect(refreshed).toHaveTextContent("Non-Compliant");
  expect(refreshed).not.toHaveTextContent("For Completion");
});

test("a record missing from a refresh keeps the last shown snapshot", async () => {
  const view = render(<EstablishmentRecords />);
  await act(async () => {});
  fireEvent.click(screen.getAllByTitle("View establishment")[0]);
  await act(async () => {});
  refreshContext([OTHER]);
  view.rerender(<EstablishmentRecords />);
  await act(async () => {});
  expect(screen.getByRole("dialog", { name: "Synthetic Cove Est establishment details" })).toBeInTheDocument();
});

test("an open editor keeps unsaved input while the list refreshes underneath", async () => {
  const view = render(<EstablishmentRecords />);
  await act(async () => {});
  fireEvent.click(screen.getAllByTitle("View establishment")[0]);
  await act(async () => {});
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /Edit/ }));
  await act(async () => {});
  const nameInput = screen.getByLabelText("Business Name");
  fireEvent.change(nameInput, { target: { value: "Unsaved Synthetic Name" } });
  refreshContext([{ ...RECORD, business_name: "Server Renamed", compliance_status: "violation" }, OTHER]);
  view.rerender(<EstablishmentRecords />);
  await act(async () => {});
  expect(screen.getByLabelText("Business Name")).toHaveValue("Unsaved Synthetic Name");
});

test("search text and filters survive a refresh", async () => {
  const view = render(<EstablishmentRecords />);
  await act(async () => {});
  const search = screen.getByPlaceholderText(/search/i);
  fireEvent.change(search, { target: { value: "Cove" } });
  expect(screen.queryByText("Synthetic Other Est")).not.toBeInTheDocument();
  refreshContext([{ ...RECORD }, { ...OTHER }]);
  view.rerender(<EstablishmentRecords />);
  await act(async () => {});
  expect(screen.getByPlaceholderText(/search/i)).toHaveValue("Cove");
  expect(screen.getByText("Synthetic Cove Est")).toBeInTheDocument();
  expect(screen.queryByText("Synthetic Other Est")).not.toBeInTheDocument();
});
