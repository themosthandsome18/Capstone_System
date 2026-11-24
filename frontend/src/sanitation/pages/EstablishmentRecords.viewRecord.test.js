/**
 * "View sanitation record" from Tourism Resorts opens /sanitation/establishments
 * with ?establishment=<id>; the page opens that record's existing detail view.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, render, screen } from "@testing-library/react";

let mockSearch = "";
// Plain functions: CRA's Jest config resets jest.fn() implementations per test.
jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: () => Promise.resolve(null),
  uploadFrontPhoto: () => Promise.resolve(null),
  validatePhotoFile: () => "",
}));
jest.mock("react-router-dom", () => ({ useLocation: () => ({ search: mockSearch }), useNavigate: () => jest.fn() }),
  { virtual: true });
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({ QRCodeSVG: () => null }));
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: "sanitation" }) }));
jest.mock("../../shared/csvExport", () => ({ datedCsvFilename: (name) => `${name}.csv`, exportCsv: jest.fn() }));

const RECORD = {
  id: 41, business_name: "Synthetic Cove Est", owner_name: "Synthetic Owner", business_type: 18,
  business_type_name: "Resort / Picnic Ground", permit_size: "large", permit_size_label: "Large",
  barangay: "Abo-abo", address: "Synthetic", contact_number: "", has_permit: true, permit_number: "LG-1",
  permit_issued_date: null, permit_expiry_date: null, compliance_status: "violation",
  compliance_status_label: "Violation", permit_status: "suspended", permit_status_label: "Suspended",
  latitude: null, longitude: null, remarks: "", open_complaints: 0, account_username: null,
};
const OTHER = { ...RECORD, id: 42, business_name: "Synthetic Other Est" };
const mockCtx = {
  establishments: [RECORD, OTHER], businessTypes: [{ id: 18, name: "Resort / Picnic Ground", requirements: [] }],
  inspections: [], complaintData: { rows: [] }, renewalData: { rows: [] }, loading: false, error: "",
  createEstablishment: jest.fn(), updateEstablishment: jest.fn(), deleteEstablishment: jest.fn(),
};
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const EstablishmentRecords = require("./EstablishmentRecords").default;

test("?establishment=<id> opens that establishment's existing detail view", async () => {
  mockSearch = "?search=Synthetic%20Cove%20Est&establishment=41";
  render(<EstablishmentRecords />);
  await act(async () => {}); // let the detail view's photo loader settle
  expect(screen.getByRole("dialog", { name: "Synthetic Cove Est establishment details" })).toBeInTheDocument();
  expect(screen.queryByRole("dialog", { name: "Synthetic Other Est establishment details" })).not.toBeInTheDocument();
  expect(screen.getByRole("dialog")).toHaveTextContent("Non-Compliant");
});

test("an unknown id opens nothing and the page works as before", () => {
  mockSearch = "?establishment=999";
  render(<EstablishmentRecords />);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByText("Synthetic Cove Est")).toBeInTheDocument();
});

test("without the parameter no record opens", () => {
  mockSearch = "";
  render(<EstablishmentRecords />);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
