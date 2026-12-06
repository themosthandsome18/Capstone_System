/**
 * "Locate on map": the GIS map opens in FOCUS mode (only that record's marker, its card open, on the
 * right tab), and the card opens the record's profile. Leaflet is replaced; the page's own logic runs.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";
import geojson from "../assets/mauban_barangays.json";

let mockLocationState;
let mockHouseholds;
let mockEstablishments;
let mockComplaints;
let mockGeoJSON;
const mockNavigate = jest.fn();
const mockOpenPopup = jest.fn();
const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: mockLocationState }), useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("react-leaflet", () => {
  const React = require("react");
  return {
    MapContainer: ({ children }) => <div>{children}</div>,
    TileLayer: () => null,
    GeoJSON: (props) => { mockGeoJSON = props; return null; },
    Popup: ({ children }) => <div data-testid="popup">{children}</div>,
    Marker: React.forwardRef(({ position, icon, title, eventHandlers, children }, ref) => {
      React.useImperativeHandle(ref, () => ({ openPopup: mockOpenPopup }));
      return (
        <div data-testid="marker" title={title} data-position={JSON.stringify(position)} data-class={icon.options.className}
          onClick={eventHandlers?.click}>{children}</div>
      );
    }),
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

const house = (id, extra = {}) => ({ id, household_code: `HH-${id}`, household_head: `Head ${id}`, barangay: "San Roque", status: "violation",
  latitude: 14.15 + id / 100, longitude: 121.7 + id / 100, ...extra });
const shop = (id, extra = {}) => ({ id, business_name: `Shop ${id}`, barangay: "San Roque", compliance_status: "good_standing",
  latitude: 14.15 + id / 100, longitude: 121.7 + id / 100, ...extra });
const concern = (id, extra = {}) => ({ id, complaint_id: `RPT-${id}`, complainant_name: `Private Reporter ${id}`, contact_number: "09171234567",
  barangay: "San Roque", category: "Garbage", status: "pending", priority: "low", location_source: "reporter_provided",
  map_location_eligible: true, latitude: 14.15 + id / 100, longitude: 121.7 + id / 100, ...extra });

beforeEach(() => {
  mockLocationState = null;
  mockHouseholds = [house(1), house(2, { status: "for_completion" }), house(3, { latitude: null, longitude: null })];
  mockEstablishments = [shop(1), shop(2, { compliance_status: "violation" }), shop(3)];
  mockComplaints = [concern(1), concern(2, { status: "resolved" }), concern(3)];
  mockNavigate.mockReset();
  mockOpenPopup.mockReset();
  Object.values(mockMap).forEach((fn) => fn.mockReset());
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
});

const titles = () => screen.queryAllByTestId("marker").map((marker) => marker.title);
const banner = () => screen.queryByRole("status", { name: "Map focus" });
const showAll = () => fireEvent.click(within(banner()).getByRole("button", { name: "Show all" }));
const tab = (name) => screen.getByRole("button", { name, exact: true });
const feature = (name) => geojson.features.find((item) => item.properties.NAME_3 === name);

async function arrive(state, ready = "Total Households") {
  mockLocationState = state;
  render(<SanitaryGISMap />);
  if (state?.mode === "households") await screen.findByText(ready);
}

describe("arriving from a locate action", () => {
  test("a household: only its marker, on the Households tab, with its card open", async () => {
    await arrive({ mode: "households", reportId: 2 });
    expect(titles()).toEqual(["Head 2 — For Compliance"]);
    expect(tab("Households")).toHaveClass("active");
    expect(banner()).toHaveTextContent("Showing only: Head 2");
    await waitFor(() => expect(mockOpenPopup).toHaveBeenCalled());
  });

  test("an establishment: only its marker, on the Establishments tab, with its card open", async () => {
    await arrive({ mode: "establishments", reportId: 2 });
    expect(titles()).toEqual(["Shop 2 — Non-Compliant"]);
    expect(tab("Establishments")).toHaveClass("active");
    expect(banner()).toHaveTextContent("Showing only: Shop 2");
    await waitFor(() => expect(mockOpenPopup).toHaveBeenCalled());
  });

  test("a community report: only its marker, named by its id and never by the reporter", async () => {
    await arrive({ mode: "community_reports", reportId: 2 });
    expect(titles()).toEqual(["RPT-2 — Resolved"]);
    expect(tab("Community Reports")).toHaveClass("active");
    expect(banner()).toHaveTextContent("Showing only: RPT-2");
    expect(banner().textContent + titles().join("")).not.toMatch(/Private Reporter|09171234567/);
    await waitFor(() => expect(mockOpenPopup).toHaveBeenCalled());
  });

  test("the map centres on the record and the band fill is not drawn", async () => {
    await arrive({ mode: "households", reportId: 2 });
    await waitFor(() => expect(mockMap.setView).toHaveBeenCalledWith([14.17, 121.72], 16, expect.anything()));
    expect(geojson.features.every((item) => mockGeoJSON.style(item).fillColor === "transparent")).toBe(true);
  });

  test("the side list shows only that record", async () => {
    await arrive({ mode: "households", reportId: 2 });
    const list = within(document.querySelector(".gis-list"));
    expect(list.getByText("Head 2")).toBeInTheDocument();
    expect(list.queryByText("Head 1")).toBeNull();
  });
});

describe("Show all and leaving focus", () => {
  test("Show all brings back every marker on the same tab and keeps the zoom", async () => {
    await arrive({ mode: "households", reportId: 2 });
    await waitFor(() => expect(mockMap.setView).toHaveBeenCalled());
    mockMap.setView.mockClear(); mockMap.fitBounds.mockClear(); mockMap.flyTo.mockClear();
    showAll();
    expect(titles()).toEqual(["Head 1 — Needs Assistance", "Head 2 — For Compliance"]);
    expect(banner()).toBeNull();
    expect(tab("Households")).toHaveClass("active");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 450)); });
    expect(mockMap.setView).not.toHaveBeenCalled();
    expect(mockMap.fitBounds).not.toHaveBeenCalled();
    expect(mockMap.flyTo).not.toHaveBeenCalled();
  });

  test.each([
    ["establishments", 3], ["community_reports", 3],
  ])("Show all on %s brings back every marker", async (mode, count) => {
    await arrive({ mode, reportId: 2 });
    showAll();
    expect(titles()).toHaveLength(count);
  });

  test("changing the tab leaves focus", async () => {
    await arrive({ mode: "households", reportId: 2 });
    fireEvent.click(tab("Establishments"));
    expect(banner()).toBeNull();
    expect(titles()).toHaveLength(3);
  });

  test("changing the barangay filter leaves focus", async () => {
    await arrive({ mode: "households", reportId: 2 });
    fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: "San Roque" } });
    expect(banner()).toBeNull();
    expect(titles()).toHaveLength(2);
  });

  test("changing the status filter leaves focus", async () => {
    await arrive({ mode: "households", reportId: 2 });
    fireEvent.change(screen.getByLabelText("Status:"), { target: { value: "violation" } });
    expect(banner()).toBeNull();
    expect(titles()).toEqual(["Head 1 — Needs Assistance"]);
  });

  test("Reset View leaves focus", async () => {
    await arrive({ mode: "establishments", reportId: 2 });
    fireEvent.click(screen.getByRole("button", { name: /Reset View/ }));
    expect(banner()).toBeNull();
    expect(titles()).toHaveLength(3);
  });

  test("clicking a barangay outline leaves focus", async () => {
    await arrive({ mode: "establishments", reportId: 2 });
    const layer = { bindTooltip: jest.fn(), on: jest.fn() };
    act(() => { mockGeoJSON.onEachFeature(feature("San Roque"), layer); layer.on.mock.calls[0][0].click(); });
    expect(banner()).toBeNull();
  });
});

describe("the card opens the record's profile", () => {
  test.each([
    ["households", 2, "Open profile", "/sanitation/households?household=2"],
    ["establishments", 2, "Open details", "/sanitation/establishments?establishment=2"],
    ["community_reports", 2, "Open details", "/sanitation/community-report?report=2"],
  ])("%s: the button opens the right record", async (mode, id, label, url) => {
    await arrive({ mode, reportId: id });
    const card = within(screen.getByTestId("popup"));
    fireEvent.click(card.getByRole("button", { name: label }));
    expect(mockNavigate).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith(url);
  });

  test.each([
    ["households", "/sanitation/households?household=2"],
    ["establishments", "/sanitation/establishments?establishment=2"],
    ["community_reports", "/sanitation/community-report?report=2"],
  ])("%s: clicking the card body does the same", async (mode, url) => {
    await arrive({ mode, reportId: 2 });
    fireEvent.click(screen.getByTestId("popup").querySelector(".gis-popup-card"));
    expect(mockNavigate).toHaveBeenCalledWith(url);
  });

  test("in the normal map every card has the action too", async () => {
    await arrive({ mode: "establishments" });
    expect(banner()).toBeNull();
    const popups = screen.getAllByTestId("popup");
    expect(popups).toHaveLength(3);
    fireEvent.click(within(popups[1]).getByRole("button", { name: "Open details" }));
    expect(mockNavigate).toHaveBeenCalledWith("/sanitation/establishments?establishment=2");
  });
});

describe("a record that cannot be shown", () => {
  test("without a location: a message, no marker, no crash, and the profile still opens", async () => {
    await arrive({ mode: "households", reportId: 3 });
    expect(titles()).toEqual([]);
    expect(banner()).toHaveTextContent("Showing only: Head 3");
    expect(screen.getByText("No location recorded for Head 3")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open profile" }));
    expect(mockNavigate).toHaveBeenCalledWith("/sanitation/households?household=3");
    showAll();
    expect(titles()).toHaveLength(2);
    expect(screen.queryByText("No location recorded for Head 3")).toBeNull();
  });

  test("an establishment without a location says so too", async () => {
    mockEstablishments = [shop(1), shop(2, { latitude: null, longitude: null })];
    await arrive({ mode: "establishments", reportId: 2 });
    expect(screen.getByText("No location recorded for Shop 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Open details" }));
    expect(mockNavigate).toHaveBeenCalledWith("/sanitation/establishments?establishment=2");
  });

  test("a record that is not in the list is said so, with a way back", async () => {
    await arrive({ mode: "community_reports", reportId: 999 });
    expect(screen.getByText("That record could not be found.")).toBeInTheDocument();
    expect(titles()).toEqual([]);
    showAll();
    expect(titles()).toHaveLength(3);
  });
});

describe("the normal map is unchanged", () => {
  test("without a target there is no banner and every marker is shown", async () => {
    await arrive({ mode: "households" });
    expect(banner()).toBeNull();
    expect(titles()).toEqual(["Head 1 — Needs Assistance", "Head 2 — For Compliance"]);
    expect(screen.queryByText(/No location recorded/)).toBeNull();
  });

  test("opening the map from the sidebar (no state) shows everything", () => {
    render(<SanitaryGISMap />);
    expect(banner()).toBeNull();
    expect(titles()).toHaveLength(3);
  });
});
