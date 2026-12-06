/**
 * Leaving the GIS page (or anything that replaces it) while a zoom animation runs must not throw
 * "Cannot read properties of undefined (reading '_leaflet_pos')" from Leaflet's zoom timer.
 * The page's real map code runs against the real Leaflet.
 */
import React from "react";
import "@testing-library/jest-dom";
import L from "leaflet";
import { act, render, screen } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";

let mockRealMap;

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
  GeoJSON: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ children }) => <div>{children}</div>,
  useMap: () => mockRealMap,
}));
jest.mock("../services/sanitationApi", () => ({ fetchHouseholdRecords: jest.fn(async () => []) }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: jest.fn(), householdRecords: [],
    establishments: [{ id: 1, business_name: "Synthetic shop", barangay: "San Roque", compliance_status: "violation", latitude: 14.19, longitude: 121.72 },
      { id: 2, business_name: "Other shop", barangay: "San Roque", compliance_status: "good_standing", latitude: 14.18, longitude: 121.74 }],
    complaintData: { rows: [] }, barangays: [], householdDashboardData: { summary: {}, riskByBarangay: [] },
    loading: false, error: null, refreshData: jest.fn(), refreshComplaintData: jest.fn(),
    createHousehold: jest.fn(), updateHousehold: jest.fn(),
    refreshCore: jest.fn(),
  }),
}));

function realMap() {
  const container = document.createElement("div");
  Object.defineProperty(container, "clientWidth", { value: 800 });
  Object.defineProperty(container, "clientHeight", { value: 500 });
  document.body.appendChild(container);
  const map = L.map(container).setView([14.185, 121.731], 14);
  map._zoomAnimated = true;
  const layer = document.createElement("div");
  layer.className = "leaflet-zoom-animated";
  map.getPane("mapPane").appendChild(layer);
  return map;
}

beforeEach(() => { jest.useFakeTimers(); mockRealMap = realMap(); });
afterEach(() => { jest.useRealTimers(); });

test("a map removed while a zoom animation is running does not throw", () => {
  const { unmount } = render(<SanitaryGISMap />);
  expect(screen.getByRole("heading", { name: "Sanitary GIS Map" })).toBeInTheDocument();
  // The user zooms (or the page fits the map to its records), then the page is left.
  act(() => {
    mockRealMap._moveStart(true, false)._animateZoom(mockRealMap.getCenter(), mockRealMap.getZoom() + 1, true);
    jest.advanceTimersByTime(20);
  });
  expect(mockRealMap._animatingZoom).toBe(true);
  unmount();
  mockRealMap.remove();
  expect(() => jest.advanceTimersByTime(400)).not.toThrow();
});

test("the page leaves Leaflet's own method in place once it has gone", () => {
  const inherited = mockRealMap._onZoomTransitionEnd;
  const { unmount } = render(<SanitaryGISMap />);
  expect(mockRealMap._onZoomTransitionEnd).not.toBe(inherited);
  unmount();
  expect(mockRealMap._onZoomTransitionEnd).toBe(inherited);
});
