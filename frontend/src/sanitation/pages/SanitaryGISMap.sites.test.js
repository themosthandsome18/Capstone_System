/** Establishments are coloured buildings and community reports coloured megaphones; households stay houses. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";

let mockEstablishments;
let mockComplaints;
let mockHouseholds;
const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
  GeoJSON: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ position, icon, title, eventHandlers, children }) => (
    <div data-testid="marker" title={title} data-position={JSON.stringify(position)} data-html={icon.options.html}
      data-anchor={JSON.stringify(icon.options.iconAnchor)} data-size={JSON.stringify(icon.options.iconSize)}
      data-class={icon.options.className} onClick={eventHandlers?.click}>{children}</div>
  ),
  useMap: () => mockMap,
}));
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

const GREY = "#64748b";
const establishment = (id, name, status, extra = {}) => ({ id, business_name: name, barangay: "San Roque", compliance_status: status,
  permit_status: "active", owner_name: "Private Owner", contact_number: "09171234567",
  latitude: 14.15 + id / 1000, longitude: 121.7 + id / 1000, ...extra });
const report = (id, status, priority, extra = {}) => ({ id, complaint_id: `RPT-${id}`, complainant_name: "Maria Private Reporter", contact_number: "09171234567",
  barangay: "San Roque", category: "Garbage", status, priority, location_source: "reporter_provided", map_location_eligible: true,
  latitude: 14.16 + id / 1000, longitude: 121.71 + id / 1000, description: "Synthetic", ...extra });

beforeEach(() => {
  mockEstablishments = [
    establishment(1, "A good", "good_standing"), establishment(2, "B upcoming", "upcoming"),
    establishment(3, "C completion", "for_completion"), establishment(4, "D violation", "violation"),
    establishment(5, "E no permit", "no_permit"), establishment(6, "F never inspected", "not_yet_inspected"),
    establishment(7, "G strange", "something_new"), establishment(8, "H archived", "good_standing", { is_archived: true }),
  ];
  mockComplaints = [
    report(1, "pending", "low"), report(2, "investigating", "low"), report(3, "resolved", "low"),
    report(4, "investigating", "high"), report(5, "resolved", "high"), report(6, "open", "medium"), report(7, "open", "low"),
  ];
  mockHouseholds = [{ id: 1, household_code: "HH-1", household_head: "Head 1", barangay: "San Roque", status: "violation", latitude: 14.15, longitude: 121.7 }];
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
});

const dom = (marker) => {
  const holder = document.createElement("div");
  holder.innerHTML = marker.dataset.html;
  return holder;
};
const markerNamed = (start) => screen.getAllByTestId("marker").find((item) => item.title.startsWith(start));
const body = (marker) => dom(marker).querySelector("svg > path[fill]:not([fill='none'])");
const colourOf = (marker) => body(marker).getAttribute("fill");
const isBuilding = (marker) => marker.dataset.class.includes("gis-building-marker");
const isMegaphone = (marker) => marker.dataset.class.includes("gis-megaphone-marker");
const showArchived = () => fireEvent.click(screen.getByLabelText(/Show archived establishments/));
const reports = () => { render(<SanitaryGISMap />); fireEvent.click(screen.getByRole("button", { name: "Community Reports" })); };

describe("establishment markers", () => {
  test.each([
    ["A good", "#16a34a"], ["B upcoming", "#f59e0b"], ["C completion", "#ea580c"], ["D violation", "#dc2626"],
    ["E no permit", "#991b1b"], ["F never inspected", GREY], ["G strange", "#0f766e"],
  ])("%s is a building in %s, the colour it has always had", (name, colour) => {
    render(<SanitaryGISMap />);
    const marker = markerNamed(`${name} —`);
    expect(isBuilding(marker)).toBe(true);
    expect(colourOf(marker)).toBe(colour);
    expect(body(marker).getAttribute("stroke")).toBe("white");
    expect(marker.dataset.html).not.toContain("C7.163");
  });

  test("an archived establishment is a grey building", () => {
    render(<SanitaryGISMap />);
    showArchived();
    expect(colourOf(markerNamed("H archived —"))).toBe("#9ca3af");
    expect(isBuilding(markerNamed("H archived —"))).toBe(true);
  });

  test("the location point is the bottom centre of the building", () => {
    render(<SanitaryGISMap />);
    for (const marker of screen.getAllByTestId("marker")) {
      const [width, height] = JSON.parse(marker.dataset.size);
      expect(JSON.parse(marker.dataset.anchor)).toEqual([width / 2, height]);
    }
    const [lat, lng] = JSON.parse(markerNamed("B upcoming —").dataset.position);
    expect([lat, lng].map((value) => Number(value.toFixed(6)))).toEqual([14.152, 121.702]);
  });

  test("is named '<name> — <status>' for the title and for assistive technology", () => {
    render(<SanitaryGISMap />);
    expect(markerNamed("D violation").title).toBe("D violation — Non-Compliant");
    expect(dom(markerNamed("D violation")).querySelector("[role='img']").getAttribute("aria-label")).toBe("D violation — Non-Compliant");
    expect(markerNamed("F never").title).toBe("F never inspected — Not Yet Inspected");
    expect(markerNamed("G strange").title).toBe("G strange — Unknown status");
  });

  test("the chosen building is larger with a dark ring, and the others are not", () => {
    render(<SanitaryGISMap />);
    // The first record starts selected.
    expect(JSON.parse(markerNamed("A good —").dataset.size)).toEqual([40, 33]);
    expect(dom(markerNamed("A good —")).querySelector("path[stroke='#0f172a']")).not.toBeNull();
    fireEvent.click(markerNamed("C completion —"));
    expect(JSON.parse(markerNamed("C completion —").dataset.size)).toEqual([40, 33]);
    expect(dom(markerNamed("C completion —")).querySelector("path[stroke='#0f172a']")).not.toBeNull();
    expect(JSON.parse(markerNamed("A good —").dataset.size)).toEqual([30, 25]);
    expect(dom(markerNamed("A good —")).querySelector("path[stroke='#0f172a']")).toBeNull();
  });

  test("the popup keeps its details", () => {
    render(<SanitaryGISMap />);
    expect(within(markerNamed("D violation —")).getByText("D violation")).toBeInTheDocument();
    expect(within(markerNamed("D violation —")).getByText("Private Owner")).toBeInTheDocument();
  });

  test("the legend shows the same buildings with their labels and colours", () => {
    render(<SanitaryGISMap />);
    const legend = within(document.querySelector(".gis-legend"));
    for (const [label, colour] of [["Not Yet Inspected", GREY], ["Good Standing", "#16a34a"], ["Upcoming", "#f59e0b"],
      ["For Completion", "#ea580c"], ["Non-Compliant", "#dc2626"], ["No Permit", "#991b1b"], ["Unknown status", "#0f766e"]]) {
      const entry = legend.getByText(label).closest("span");
      const glyph = entry.querySelector("svg.gis-building-glyph");
      expect(glyph).not.toBeNull();
      expect(glyph.querySelector(`path[fill='${colour}']`)).not.toBeNull();
      expect(entry.querySelector("i")).toBeNull();
    }
  });
});

describe("community report markers", () => {
  test.each([
    ["RPT-1", "pending, low priority", "#dc2626"], ["RPT-2", "investigating, low priority", "#f59e0b"],
    ["RPT-3", "resolved, low priority", "#16a34a"], ["RPT-4", "investigating, high priority", "#dc2626"],
    ["RPT-5", "resolved, high priority", "#16a34a"], ["RPT-6", "open, medium priority", "#f59e0b"], ["RPT-7", "open, low priority", "#16a34a"],
  ])("%s (%s) is a megaphone in %s, the colour it has always had", (id, _, colour) => {
    reports();
    const marker = markerNamed(`${id} —`);
    expect(isMegaphone(marker)).toBe(true);
    expect(colourOf(marker)).toBe(colour);
    expect(marker.dataset.html).not.toContain("C7.163");
  });

  test("the location point is the bottom centre of the megaphone", () => {
    reports();
    for (const marker of screen.getAllByTestId("marker")) {
      const [width, height] = JSON.parse(marker.dataset.size);
      expect(JSON.parse(marker.dataset.anchor)).toEqual([width / 2, height]);
    }
  });

  test("is named with the report id and status, never the reporter's name or phone number", () => {
    reports();
    const marker = markerNamed("RPT-1");
    expect(marker.title).toBe("RPT-1 — Pending");
    expect(dom(marker).querySelector("[role='img']").getAttribute("aria-label")).toBe("RPT-1 — Pending");
    for (const item of screen.getAllByTestId("marker")) {
      expect(item.title + item.dataset.html).not.toMatch(/Maria|Private Reporter|09171234567/);
    }
  });

  test("a report without an id is named by its category", () => {
    mockComplaints = [report(9, "pending", "low", { complaint_id: "", category: "Drainage" })];
    reports();
    expect(screen.getByTestId("marker").title).toBe("Drainage — Pending");
  });

  test("the chosen megaphone is larger with a dark ring", () => {
    reports();
    fireEvent.click(markerNamed("RPT-2 —"));
    expect(JSON.parse(markerNamed("RPT-2 —").dataset.size)).toEqual([40, 33]);
    expect(dom(markerNamed("RPT-2 —")).querySelector("path[stroke='#0f172a']")).not.toBeNull();
    expect(JSON.parse(markerNamed("RPT-3 —").dataset.size)).toEqual([30, 25]);
  });

  test("the legend shows megaphones with their labels and colours", () => {
    reports();
    const legend = within(document.querySelector(".gis-legend"));
    for (const [label, colour] of [["Pending", "#dc2626"], ["Under Investigation", "#f59e0b"], ["Resolved", "#16a34a"]]) {
      const entry = legend.getByText(label).closest("span");
      expect(entry.querySelector("svg.gis-megaphone-glyph")).not.toBeNull();
      expect(entry.querySelector(`svg path[fill='${colour}']`)).not.toBeNull();
      expect(entry.querySelector("i")).toBeNull();
    }
  });
});

describe("households stay houses", () => {
  test("a household is still a house, and its legend still shows houses", async () => {
    render(<SanitaryGISMap />);
    fireEvent.click(screen.getByRole("button", { name: "Households" }));
    await screen.findByText("Total Households");
    const marker = markerNamed("Head 1 —");
    expect(marker.dataset.class).toContain("gis-house-marker");
    expect(marker.dataset.class).not.toContain("gis-building-marker");
    expect(document.querySelectorAll(".gis-legend svg.gis-house-glyph").length).toBe(4);
    expect(document.querySelector(".gis-legend svg.gis-building-glyph")).toBeNull();
  });
});
