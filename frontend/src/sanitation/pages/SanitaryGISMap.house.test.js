/** Household pins are small coloured houses; establishments and community reports keep their pins. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";

let mockHouseholds;
let mockEstablishments;
let mockComplaints;
let mockGeoJSON;
const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
  GeoJSON: (props) => { mockGeoJSON = props; return null; },
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ position, icon, title, eventHandlers, children }) => (
    <div data-testid="marker" title={title} data-position={JSON.stringify(position)} data-html={icon.options.html}
      data-anchor={JSON.stringify(icon.options.iconAnchor)} data-size={JSON.stringify(icon.options.iconSize)}
      data-popup-anchor={JSON.stringify(icon.options.popupAnchor)} data-class={icon.options.className}
      onClick={eventHandlers?.click}>{children}</div>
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

const COLORS = { violation: "#dc2626", for_completion: "#f59e0b", good_standing: "#16a34a", unknown: "#64748b" };
const LABELS = { violation: "Needs Assistance", for_completion: "For Compliance", good_standing: "Good Standing", unknown: "Unknown status" };
const house = (id, status) => ({ id, household_code: `HH-${id}`, household_head: `Head ${id}`, barangay: "San Roque", status,
  latitude: 14.15 + id / 1000, longitude: 121.7 + id / 1000 });

beforeEach(() => {
  mockHouseholds = [house(1, "violation"), house(2, "for_completion"), house(3, "good_standing"), house(4, "mystery")];
  mockEstablishments = [{ id: 9, business_name: "Synthetic shop", barangay: "San Roque", compliance_status: "violation", latitude: 14.15, longitude: 121.7 }];
  mockComplaints = [{ id: 7, complaint_id: "RPT-7", complainant_name: "Reporter", barangay: "San Roque", status: "pending", priority: "high",
    location_source: "reporter_provided", map_location_eligible: true, latitude: 14.16, longitude: 121.71 }];
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
});

async function households() {
  render(<SanitaryGISMap />);
  fireEvent.click(screen.getByRole("button", { name: "Households" }));
  await screen.findByText("Total Households");
}
const marker = (head) => screen.getAllByTestId("marker").find((item) => item.title.startsWith(`${head} —`));
const html = (element) => {
  const holder = document.createElement("div");
  holder.innerHTML = element.dataset.html;
  return holder;
};

describe("household markers", () => {
  test.each([["Head 1", "violation"], ["Head 2", "for_completion"], ["Head 3", "good_standing"], ["Head 4", "unknown"]])(
    "%s is a house in the %s colour with a white outline", async (head, status) => {
      await households();
      const root = html(marker(head));
      const body = root.querySelector(`path[fill='${COLORS[status]}']`);
      expect(body).not.toBeNull();
      expect(body.getAttribute("stroke")).toBe("white");
      expect(root.querySelector("svg path[d]")).not.toBeNull();
      expect(marker(head).dataset.html).not.toContain("C7.163");
      expect(marker(head).dataset.class).toContain("gis-pin-marker");
    });

  test("an unknown status is grey and is never drawn as Good Standing", async () => {
    await households();
    expect(marker("Head 4").dataset.html).toContain("#64748b");
    expect(marker("Head 4").dataset.html).not.toContain("#16a34a");
    expect(marker("Head 4").title).toBe("Head 4 — Unknown status");
  });

  test("the location point is the bottom centre of the house", async () => {
    await households();
    for (const head of ["Head 1", "Head 2", "Head 3", "Head 4"]) {
      const [width, height] = JSON.parse(marker(head).dataset.size);
      expect(JSON.parse(marker(head).dataset.anchor)).toEqual([width / 2, height]);
    }
    const [lat, lng] = JSON.parse(marker("Head 1").dataset.position);
    expect([lat, lng].map((value) => Number(value.toFixed(6)))).toEqual([14.151, 121.701]);
  });

  test("is named '<household head> — <status>' for the title and for assistive technology", async () => {
    await households();
    for (const [head, status] of [["Head 1", "violation"], ["Head 2", "for_completion"], ["Head 3", "good_standing"]]) {
      expect(marker(head).title).toBe(`${head} — ${LABELS[status]}`);
      expect(html(marker(head)).querySelector("[role='img']").getAttribute("aria-label")).toBe(`${head} — ${LABELS[status]}`);
    }
  });

  test("the selected house is larger and ringed, and the others are not", async () => {
    await households();
    const before = JSON.parse(marker("Head 2").dataset.size);
    expect(html(marker("Head 2")).querySelectorAll("path")).toHaveLength(1);
    fireEvent.click(marker("Head 2"));
    const after = JSON.parse(marker("Head 2").dataset.size);
    expect(after[0]).toBeGreaterThan(before[0]);
    expect(html(marker("Head 2")).querySelectorAll("path")).toHaveLength(2);
    expect(JSON.parse(marker("Head 1").dataset.size)).toEqual(JSON.parse(marker("Head 3").dataset.size));
    expect(html(marker("Head 1")).querySelectorAll("path")).toHaveLength(1);
  });

  test("the popup and the household list still work", async () => {
    await households();
    expect(within(marker("Head 1")).getByText("Head 1")).toBeInTheDocument();
    const list = within(document.querySelector(".gis-list"));
    fireEvent.click(list.getByText("Head 3"));
    await waitFor(() => expect(html(marker("Head 3")).querySelectorAll("path")).toHaveLength(2));
  });

  test("the barangay band fill still applies", async () => {
    await households();
    fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: "San Roque" } });
    const feature = require("../assets/mauban_barangays.json").features.find((item) => item.properties.NAME_3 === "San Roque");
    expect(mockGeoJSON.style(feature).fillColor).toBe("url(#gis-household-bands)");
  });
});

describe("the legend", () => {
  test("shows the same small houses with their labels", async () => {
    await households();
    const legend = within(document.querySelector(".gis-legend"));
    for (const status of ["violation", "for_completion", "good_standing", "unknown"]) {
      const entry = legend.getByText(LABELS[status]).closest("span");
      const glyph = entry.querySelector("svg.gis-house-glyph");
      expect(glyph).not.toBeNull();
      expect(glyph.querySelector(`path[fill='${COLORS[status]}']`)).not.toBeNull();
      expect(entry.querySelector("i")).toBeNull();
    }
  });
});

describe("the other views are not houses", () => {
  test("establishments are buildings, not houses, in their own colours", () => {
    render(<SanitaryGISMap />);
    const pin = screen.getByTestId("marker");
    expect(pin.dataset.class).toContain("gis-building-marker");
    expect(pin.dataset.class).not.toContain("gis-house-marker");
    expect(pin.dataset.html).toContain('fill="#dc2626"');
    expect(pin.title).toBe("Synthetic shop — Non-Compliant");
    // The first record is selected, so its marker is the large one: 40 x 33, anchored at its bottom centre.
    expect(JSON.parse(pin.dataset.size)).toEqual([40, 33]);
    expect(JSON.parse(pin.dataset.anchor)).toEqual([20, 33]);
    expect(document.querySelector(".gis-legend svg.gis-house-glyph")).toBeNull();
  });

  test("community reports are megaphones, not houses", () => {
    render(<SanitaryGISMap />);
    fireEvent.click(screen.getByRole("button", { name: "Community Reports" }));
    const pin = screen.getByTestId("marker");
    expect(pin.dataset.class).toContain("gis-megaphone-marker");
    expect(pin.dataset.class).not.toContain("gis-house-marker");
    expect(pin.title).toBe("RPT-7 — Pending");
    expect(document.querySelector(".gis-legend svg.gis-house-glyph")).toBeNull();
  });
});
