/** Community Concerns: "View on Map" opens the GIS map on that report, and ?report=<id> opens its details. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import ComplaintsManagement from "./ComplaintsManagement";
import { fetchSanitationInspectors } from "../services/sanitationApi";

const mockNavigate = jest.fn();
let mockRows;
const report = (id, extra = {}) => ({ id, complaint_id: `CMP-${id}`, category: `Category ${id}`, barangay: "Daungan", status: "pending",
  priority: "medium", complainant_name: "Maria Reporter", description: `Synthetic description ${id}`, location_address: "Purok 1",
  reported_date: "2026-11-10", latitude: 14.19, longitude: 121.73, location_source: "reporter_provided", map_location_eligible: true, ...extra });

jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "tester", display_name: "Tester" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationInspectors: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    complaintData: { rows: mockRows, summary: {} }, loading: false, error: "",
    refreshComplaintData: jest.fn(), updateComplaint: jest.fn(), deleteComplaint: jest.fn(),
  }),
}));

beforeEach(() => {
  mockRows = [report(1), report(2), report(3)];
  mockNavigate.mockReset();
  fetchSanitationInspectors.mockResolvedValue([]);
  window.history.pushState({}, "", "/sanitation/community-report");
  window.HTMLElement.prototype.scrollIntoView = jest.fn();
});
afterEach(() => window.history.pushState({}, "", "/"));

const panel = () => within(document.querySelector(".community-detail-panel"));

test("the detail panel's View on Map opens the GIS map on that report", () => {
  render(<ComplaintsManagement />);
  fireEvent.click(panel().getByText(/View on Map/));
  expect(mockNavigate).toHaveBeenCalledWith("/sanitation/gis-map", { state: { mode: "community_reports", reportId: 1 } });
});

test("?report=<id> opens that report's details", () => {
  window.history.pushState({}, "", "/sanitation/community-report?report=3");
  render(<ComplaintsManagement />);
  expect(panel().getByText("CMP-3")).toBeInTheDocument();
  expect(panel().queryByText("CMP-1")).toBeNull();
  fireEvent.click(panel().getByText(/View on Map/));
  expect(mockNavigate).toHaveBeenCalledWith("/sanitation/gis-map", { state: { mode: "community_reports", reportId: 3 } });
});

test("without the parameter the first report is shown, as before", () => {
  render(<ComplaintsManagement />);
  expect(panel().getByText("CMP-1")).toBeInTheDocument();
});

test("a report that does not exist leaves the page as it was", () => {
  window.history.pushState({}, "", "/sanitation/community-report?report=999");
  render(<ComplaintsManagement />);
  expect(panel().getByText("CMP-1")).toBeInTheDocument();
});

test("a report hidden by the list's filters still opens", () => {
  mockRows = [report(1), report(2, { status: "resolved" })];
  window.history.pushState({}, "", "/sanitation/community-report?report=2");
  render(<ComplaintsManagement />);
  expect(panel().getByText("CMP-2")).toBeInTheDocument();
});
