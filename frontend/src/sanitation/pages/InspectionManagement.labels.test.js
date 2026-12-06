/** "Next inspection" is the visit schedule, not the permit's expiry. The checklist wording stays. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import InspectionManagement from "./InspectionManagement";
import { fetchSanitationRequirementState } from "../services/sanitationApi";
import { exportCsv } from "../../shared/csvExport";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic-inspector" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
jest.mock("../../shared/csvExport", () => ({ exportCsv: jest.fn(), datedCsvFilename: () => "synthetic.csv" }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const establishment = { id: 1, business_name: "Synthetic resort", business_type: 2, permit_size: "sp", inspection_frequency: "monthly" };
const inspection = { id: 30, establishment: 1, is_draft: false, inspection_date: "2026-01-01", next_due_date: "2026-02-01",
  status_after_inspection: "good_standing", checklist_items: [{ id: 1, requirement_name: "Recorded requirement", is_complied: true, notes: "" }] };
const mockCtx = { establishments: [establishment], businessTypes: [{ id: 2, requirements: [] }], inspections: [inspection],
  loading: false, createInspection: jest.fn(), updateInspection: jest.fn() };

beforeEach(() => {
  fetchSanitationRequirementState.mockResolvedValue({ establishment_id: 1, base_inspection_id: 30, zero_requirements: false,
    requirements: [{ requirement_id: 3, name: "Recorded requirement", is_complied: true, from_base: true, note: "" }] });
});

test("the table and the export say Next inspection", () => {
  render(<InspectionManagement />);
  const headers = screen.getAllByRole("columnheader").map((header) => header.textContent);
  expect(headers).toContain("Next inspection");
  expect(headers).not.toContain("Next Due");
  fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
  expect(exportCsv.mock.calls[0][1]).toContain("Next inspection");
  expect(exportCsv.mock.calls[0][1]).not.toContain("Next Due");
});

test("the printed report says Next inspection", () => {
  const written = [];
  window.open = jest.fn(() => ({ document: { open() {}, write: (html) => written.push(html), close() {} }, focus() {}, print() {} }));
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Print inspection report for Synthetic resort"));
  expect(written.join("")).toContain("<span>Next inspection</span>");
  expect(written.join("")).not.toContain("Next Due");
  expect(written.join("")).toContain("Complied");
});

test("the inspection details say Next inspection and keep the checklist wording", () => {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("View inspection history for Synthetic resort"));
  fireEvent.click(document.querySelector(".inspection-history-row"));
  const detail = within(document.querySelector(".inspection-detail-modal"));
  expect(detail.getByText("Next inspection")).toBeInTheDocument();
  expect(detail.queryByText("Next Due")).toBeNull();
  expect(detail.getByText("Complied")).toBeInTheDocument();
});

test("the form asks for the Next inspection date", async () => {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  await waitFor(() => expect(screen.queryByText("Loading current requirements...")).toBeNull());
  const form = within(document.querySelector(".inspection-modal"));
  expect(form.getByText("Next inspection date")).toBeInTheDocument();
  expect(form.queryByText("Next Due Date")).toBeNull();
});
