/**
 * Clicking a barangay polygon on the GIS map selects it WITHOUT moving the map and without scrolling
 * the page; choosing one from the Barangay dropdown fits the map to it once, moderately; the chosen
 * record's row is brought into view inside the side panel only. All three tabs. Leaflet is replaced.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";
import geojson from "../assets/mauban_barangays.json";

let mockLocationState;
let mockHouseholds;
let mockEstablishments;
let mockComplaints;
let mockGeoJSON;
let mockMounts;
const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn(), on: jest.fn(), off: jest.fn() };

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: mockLocationState }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => {
  const React = require("react");
  return {
    MapContainer: ({ children }) => {
      React.useEffect(() => { mockMounts += 1; }, []);
      return <div data-testid="map-container">{children}</div>;
    },
    TileLayer: () => null,
    GeoJSON: (props) => { mockGeoJSON = props; return null; },
    Popup: ({ children }) => <div>{children}</div>,
    Marker: ({ position, title }) => <div data-testid="map-marker" data-position={JSON.stringify(position)} title={title} />,
    useMap: () => mockMap,
  };
});
jest.mock("../services/sanitationApi", () => ({ fetchHouseholdRecords: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: jest.fn(), householdRecords: mockHouseholds, establishments: mockEstablishments,
    complaintData: { rows: mockComplaints }, barangays: [], householdDashboardData: { summary: {}, riskByBarangay: [] },
    loading: false, error: null, refreshData: jest.fn(), refreshComplaintData: jest.fn(),
    createHousehold: jest.fn(), updateHousehold: jest.fn(),
  }),
}));

const pos = (id) => ({ latitude: 14.15 + id / 100, longitude: 121.7 + id / 100 });
const house = (id, barangay, status = "violation") => ({ id, household_code: `HH-${id}`, household_head: `Head ${id}`, barangay, status, ...pos(id) });
const shop = (id, barangay) => ({ id, business_name: `Shop ${id}`, barangay, compliance_status: "good_standing", ...pos(id) });
const concern = (id, barangay) => ({ id, complaint_id: `RPT-${id}`, barangay, category: "Garbage", status: "pending", priority: "low",
  location_source: "reporter_provided", map_location_eligible: true, ...pos(id) });
const feature = (name) => geojson.features.find((item) => item.properties.NAME_3 === name);

const TABS = [["establishments", "Establishments"], ["households", "Households"], ["community_reports", "Community Reports"]];
const moves = () => mockMap.fitBounds.mock.calls.length + mockMap.setView.mock.calls.length + mockMap.flyTo.mock.calls.length;
const wait = (ms = 450) => act(() => new Promise((resolve) => setTimeout(resolve, ms)));
const barangaySelect = () => screen.getByLabelText("Barangay:");

let scrollTo;
let scrollIntoView;

beforeEach(() => {
  mockLocationState = null;
  mockMounts = 0;
  mockEstablishments = [shop(1, "San Roque"), shop(2, "San Roque"), shop(3, "San Isidro")];
  mockHouseholds = [house(1, "San Roque"), house(2, "San Roque", "for_completion"), house(3, "San Isidro")];
  mockComplaints = [concern(1, "San Roque"), concern(2, "San Roque"), concern(3, "San Isidro")];
  mockGeoJSON = null;
  Object.values(mockMap).forEach((fn) => fn.mockReset());
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
  scrollTo = jest.spyOn(window, "scrollTo").mockImplementation(() => {});
  scrollIntoView = jest.fn();
  Element.prototype.scrollIntoView = scrollIntoView;
});
afterEach(() => {
  scrollTo.mockRestore();
  delete Element.prototype.scrollIntoView;
  jest.restoreAllMocks();
});

async function open(label) {
  render(<SanitaryGISMap />);
  if (label !== "Establishments") fireEvent.click(screen.getByRole("button", { name: label }));
  await waitFor(() => expect(screen.getAllByTestId("map-marker").length).toBeGreaterThan(0));
  await wait();
  Object.values(mockMap).forEach((fn) => fn.mockClear());
}

function clickPolygon(name, event) {
  const layer = { bindTooltip: jest.fn(), on: jest.fn() };
  mockGeoJSON.onEachFeature(feature(name), layer);
  act(() => layer.on.mock.calls[0][0].click(event));
}
const clickEmptyMap = () => {
  const handler = mockMap.on.mock.calls.filter(([type]) => type === "click").pop()[1];
  act(() => handler({ latlng: { lat: 14.2, lng: 121.7 } }));
};

describe.each(TABS)("%s tab", (mode, label) => {
  test("a polygon click selects the barangay and does not move the map", async () => {
    await open(label);
    clickPolygon("San Roque", { originalEvent: {} });
    await wait();
    expect(barangaySelect()).toHaveValue("San Roque");
    expect(moves()).toBe(0);
    expect(scrollTo).not.toHaveBeenCalled();
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(mockMounts).toBe(1);
  });

  test("the dropdown fits the barangay once, moderately", async () => {
    await open(label);
    fireEvent.change(barangaySelect(), { target: { value: "San Roque" } });
    await wait();
    expect(mockMap.fitBounds).toHaveBeenCalledTimes(1);
    expect(moves()).toBe(1);
    const [bounds, options] = mockMap.fitBounds.mock.calls[0];
    expect(typeof bounds.getSouthWest).toBe("function");
    expect(options.padding).toEqual([40, 40]);
    expect(options.maxZoom).toBeLessThanOrEqual(15);
    expect(options.animate).not.toBe(false);
    expect(scrollTo).not.toHaveBeenCalled();
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(mockMounts).toBe(1);
  });

  test("a click on the empty map deselects without moving the map", async () => {
    await open(label);
    clickPolygon("San Roque", { originalEvent: {} });
    await wait();
    clickEmptyMap();
    await wait();
    expect(barangaySelect()).toHaveValue("All Barangays");
    expect(moves()).toBe(0);
    expect(scrollTo).not.toHaveBeenCalled();
  });

  test("a polygon click stops the click reaching the map, so it is not taken for an empty click", async () => {
    await open(label);
    const event = { originalEvent: {} };
    clickPolygon("San Roque", event);
    // Leaflet's own way to stop a layer click bubbling up to the map (L.DomEvent.stopPropagation).
    expect(event.originalEvent._stopped).toBe(true);
  });

  test("the chosen row comes into view inside the side panel, never by scrolling the page", async () => {
    await open(label);
    jest.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function rect() {
      const box = (top, bottom) => ({ top, bottom, left: 0, right: 10, width: 10, height: bottom - top, x: 0, y: top });
      if (this.classList?.contains("gis-side")) return box(100, 400);
      if (this.getAttribute?.("aria-current") === "true") return box(600, 650);
      return box(0, 0);
    });
    const panel = document.querySelector(".gis-side");
    expect(panel.scrollTop).toBe(0);
    fireEvent.click(document.querySelectorAll(".gis-item")[1]);
    await wait(50);
    expect(panel.scrollTop).toBeGreaterThan(0);
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(scrollTo).not.toHaveBeenCalled();
  });
});

test("Households: Clear selection does not move the map", async () => {
  await open("Households");
  fireEvent.change(barangaySelect(), { target: { value: "San Roque" } });
  await wait();
  Object.values(mockMap).forEach((fn) => fn.mockClear());
  fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
  await wait();
  expect(barangaySelect()).toHaveValue("All Barangays");
  expect(moves()).toBe(0);
});

test("Locate-on-map focus mode still centres on its target", async () => {
  mockLocationState = { mode: "households", reportId: 2 };
  render(<SanitaryGISMap />);
  await waitFor(() => expect(mockMap.setView).toHaveBeenCalledWith([14.17, 121.72], 16, expect.anything()));
  expect(scrollIntoView).not.toHaveBeenCalled();
});
