/**
 * Archive instead of delete (backend 0087) outside Establishment Records:
 * - GIS hides archived establishments unless "Show archived establishments" is on (grey pins).
 * - The Individual Establishment Report shows the archived banner; its history stays.
 */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const mockTileUrls = [];
jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }),
  { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="map-container">{children}</div>,
  TileLayer: ({ url }) => { mockTileUrls.push(url); return null; },
  GeoJSON: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ icon, title, children }) => (
    <div data-testid="map-marker" data-icon={icon.options.html} title={title}>{children}</div>
  ),
  useMap: () => ({ stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() }),
}));
jest.mock("../services/sanitationApi");

const mockBase = {
  business_type_name: "Food Establishment", barangay: "Daungan", address: "Synthetic St",
  compliance_status: "good_standing", compliance_status_label: "Good Standing", permit_status: "active",
  latitude: 14.19, longitude: 121.73, is_archived: false, archived_at: null, archived_by_name: "", archive_reason: "",
};
const mockActive = { ...mockBase, id: 1, business_name: "Open Bakery" };
const mockArchived = { ...mockBase, id: 2, business_name: "Closed Carinderia", latitude: 14.191, longitude: 121.731,
  is_archived: true, archived_at: "2026-11-30T03:00:00Z", archived_by_name: "Sol Staff", archive_reason: "Business closed" };

jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    establishments: [mockActive, mockArchived], complaintData: null, householdRecords: [], barangays: [], loading: false,
    error: null, householdStatus: "success", refreshComplaintData: jest.fn(),
  }),
}));

/* eslint-disable import/first */
import SanitaryGISMap from "./SanitaryGISMap";
import EstablishmentHistoryReport from "./EstablishmentHistoryReport";
import * as api from "../services/sanitationApi";
import fixture from "./establishmentReport.fixture.json";
/* eslint-enable import/first */

const markerTitles = () => screen.queryAllByTestId("map-marker").map((marker) => marker.getAttribute("title"));

test("GIS map tiles are requested over https (street and satellite)", () => {
  mockTileUrls.length = 0;
  render(<SanitaryGISMap />);
  fireEvent.click(screen.getByRole("button", { name: "Satellite" }));
  expect(mockTileUrls.length).toBeGreaterThanOrEqual(2);
  expect(new Set(mockTileUrls)).toEqual(new Set([
    "https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}",
    "https://mt0.google.com/vt/lyrs=y&hl=en&x={x}&y={y}&z={z}",
  ]));
});

test("GIS hides archived establishments unless the optional layer is on, and shows them grey", () => {
  render(<SanitaryGISMap />);
  expect(markerTitles().some((title) => title.startsWith("Open Bakery"))).toBe(true);
  expect(markerTitles().some((title) => title.startsWith("Closed Carinderia"))).toBe(false);
  const toggle = screen.getByLabelText("Show archived establishments (grey)");
  expect(toggle).not.toBeChecked();
  fireEvent.click(toggle);
  const archived = screen.queryAllByTestId("map-marker").find((marker) => marker.getAttribute("title").startsWith("Closed Carinderia"));
  expect(archived).toBeTruthy();
  expect(archived.getAttribute("data-icon")).toContain("#9ca3af");
});

test("the Individual Establishment Report shows the archived banner and keeps the history", async () => {
  window.localStorage.setItem("capstone_auth_token", "synthetic-session");
  const archivedRecord = { ...fixture.establishments[0], is_archived: true, archived_at: "2026-11-30T03:00:00Z",
    archived_by_name: "Sol Staff", archive_reason: "Business closed" };
  api.fetchSanitationEstablishments.mockResolvedValue([archivedRecord, ...fixture.establishments.slice(1)]);
  api.fetchSanitationInspections.mockResolvedValue(fixture.inspections);
  api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
  render(<EstablishmentHistoryReport />);
  await waitFor(() => expect(screen.getByRole("button", { name: "Reload report data" })).toBeEnabled());
  fireEvent.change(screen.getByLabelText("Select establishment"), { target: { value: String(archivedRecord.id) } });
  const banner = await screen.findByRole("note");
  expect(banner).toHaveTextContent("Archived Nov 30, 2026 by Sol Staff · Business closed");
  expect(banner).toHaveTextContent("Its history below is complete.");
  expect(document.querySelector(".ehr-body")).toHaveTextContent("finalized");
  // An active record has no banner.
  fireEvent.change(screen.getByLabelText("Select establishment"), { target: { value: String(fixture.establishments[1].id) } });
  await waitFor(() => expect(screen.queryByRole("note")).toBeNull());
  window.localStorage.removeItem("capstone_auth_token");
});
