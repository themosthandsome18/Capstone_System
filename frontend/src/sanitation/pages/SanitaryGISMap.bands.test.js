/**
 * Households map: the selected barangay is filled in bands of its households' statuses, as on the
 * mobile app. Leaflet itself is replaced; the polygon style and the gradient the page draws are checked.
 */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";
import geojson from "../assets/mauban_barangays.json";

const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };
let mockHouseholds;
let mockEstablishments;
let mockGeoJSON;

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="map-container">{children}</div>,
  TileLayer: () => null,
  GeoJSON: (props) => { mockGeoJSON = props; return null; },
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ position, title }) => <div data-testid="map-marker" data-position={JSON.stringify(position)} title={title} />,
  useMap: () => mockMap,
}));
jest.mock("../services/sanitationApi", () => ({ fetchHouseholdRecords: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: jest.fn(), householdRecords: mockHouseholds, establishments: mockEstablishments,
    complaintData: null, barangays: [], householdDashboardData: { summary: {}, riskByBarangay: [] },
    loading: false, error: null, refreshData: jest.fn(), refreshComplaintData: jest.fn(),
    createHousehold: jest.fn(), updateHousehold: jest.fn(),
  }),
}));

const feature = (name) => geojson.features.find((item) => item.properties.NAME_3 === name);
const house = (id, barangay, status, extra = {}) => ({
  id, household_code: `HH-${id}`, household_head: `Head ${id}`, barangay, status,
  latitude: 14.15 + id / 1000, longitude: 121.7 + id / 1000, ...extra });

beforeEach(() => {
  mockEstablishments = [{ id: 1, business_name: "Synthetic shop", barangay: "San Roque", compliance_status: "violation", latitude: 14.15, longitude: 121.7 }];
  mockHouseholds = [
    house(1, "San Roque", "violation"), house(2, "San Roque", "violation"),
    house(3, "San Roque", "for_completion", { latitude: null, longitude: null }),
    house(4, "San Isidro", "for_completion"), house(5, "San Isidro", "good_standing"),
    house(6, "Poblacion", "violation"), house(7, "Poblacion", "for_completion"), house(8, "Poblacion", "good_standing"),
  ];
  mockGeoJSON = null;
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
});

async function households() {
  render(<SanitaryGISMap />);
  fireEvent.click(screen.getByRole("button", { name: "Households" }));
  await screen.findByText("Total Households");
}
const pickBarangay = (name) => fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: name } });
const style = (name) => mockGeoJSON.style(feature(name));
const summary = () => screen.queryByRole("region", { name: "Household status of the selected barangay" });
const stops = () => [...document.querySelectorAll("#gis-household-bands stop")]
  .map((stop) => [Number(stop.getAttribute("offset")), stop.getAttribute("stop-color")]);
const BANDS = "url(#gis-household-bands)";

describe("selecting a barangay on the Households map", () => {
  test("from the barangay filter fills it with the bands, in the mobile colours and order", async () => {
    await households();
    pickBarangay("San Roque");
    expect(style("San Roque")).toMatchObject({ fillColor: BANDS, noClip: true });
    expect(style("San Roque").fillOpacity).toBeGreaterThan(0.3);
    const [red, orange, green] = ["#EF4444", "#F59E0B", "#22C55E"];
    expect(stops().map(([, color]) => color)).toEqual([red, red, orange, orange, green, green]);
    expect(stops().map(([offset]) => offset)).toEqual([0, 2 / 3, 2 / 3, 1, 1, 1]);
  });

  test("the gradient runs from the top-left to the bottom-right of the barangay", async () => {
    await households();
    pickBarangay("San Roque");
    const gradient = document.querySelector("#gis-household-bands");
    expect(gradient.getAttribute("x1")).toBe("0");
    expect(gradient.getAttribute("y1")).toBe("0");
    const [x2, y2] = [Number(gradient.getAttribute("x2")), Number(gradient.getAttribute("y2"))];
    expect(x2).toBeGreaterThan(0);
    expect(y2).toBeGreaterThan(0);
    expect(gradient.hasAttribute("gradientUnits") || gradient.hasAttribute("gradientunits")).toBe(false);
  });

  test("by clicking its polygon does the same", async () => {
    await households();
    const layer = { bindTooltip: jest.fn(), on: jest.fn() };
    mockGeoJSON.onEachFeature(feature("San Roque"), layer);
    fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: "All Barangays" } });
    layer.on.mock.calls[0][0].click();
    await waitFor(() => expect(style("San Roque").fillColor).toBe(BANDS));
    expect(screen.getByLabelText("Barangay:")).toHaveValue("San Roque");
  });

  test("other barangays keep today's look", async () => {
    await households();
    pickBarangay("San Roque");
    for (const other of ["San Isidro", "Lual", "Daungan"]) {
      expect(style(other).fillColor).toBe("transparent");
      expect(style(other).noClip).toBeUndefined();
    }
    expect(style("San Roque").weight).toBeGreaterThan(1.2);
  });

  test("nothing is banded before a barangay is chosen", async () => {
    await households();
    expect(geojson.features.every((item) => mockGeoJSON.style(item).fillColor === "transparent")).toBe(true);
    expect(document.querySelector("#gis-household-bands")).toBeNull();
    expect(summary()).toBeNull();
  });

  test("clearing the selection restores the normal map", async () => {
    await households();
    pickBarangay("San Roque");
    pickBarangay("All Barangays");
    expect(style("San Roque").fillColor).toBe("transparent");
    expect(document.querySelector("#gis-household-bands")).toBeNull();
    expect(summary()).toBeNull();
    pickBarangay("San Roque");
    fireEvent.click(screen.getByRole("button", { name: "Reset View" }));
    expect(style("San Roque").fillColor).toBe("transparent");
    expect(summary()).toBeNull();
  });

  test("the summary has a button that clears it", async () => {
    await households();
    pickBarangay("San Roque");
    fireEvent.click(within(summary()).getByRole("button", { name: "Clear selection" }));
    expect(screen.getByLabelText("Barangay:")).toHaveValue("All Barangays");
    expect(summary()).toBeNull();
  });

  test("the status filter does not change the bands", async () => {
    await households();
    pickBarangay("San Roque");
    fireEvent.change(screen.getByLabelText("Status:"), { target: { value: "violation" } });
    expect(style("San Roque").fillColor).toBe(BANDS);
    expect(stops().map(([offset]) => offset)).toEqual([0, 2 / 3, 2 / 3, 1, 1, 1]);
    expect(within(summary()).getByText("Total: 3 households")).toBeInTheDocument();
  });
});

describe("the barangay summary", () => {
  test("counts and percentages per status, the total and the largest share", async () => {
    await households();
    pickBarangay("San Roque");
    const box = within(summary());
    expect(box.getByText("Needs Assistance").closest("li")).toHaveTextContent("2 (67%)");
    expect(box.getByText("For Compliance").closest("li")).toHaveTextContent("1 (33%)");
    expect(box.getByText("Good Standing").closest("li")).toHaveTextContent("0 (0%)");
    expect(box.getByText("Total: 3 households")).toBeInTheDocument();
    expect(box.getByText("Needs Assistance is the largest: 2 of 3 (67%)")).toBeInTheDocument();
  });

  test("a tie names every status that shares the largest", async () => {
    await households();
    pickBarangay("San Isidro");
    expect(within(summary()).getByText("For Compliance and Good Standing are tied as the largest: 1 of 2 (50%) each")).toBeInTheDocument();
    expect(stops().map(([offset]) => offset)).toEqual([0, 0, 0, 0.5, 0.5, 1]);
  });

  test("a barangay with no households gets a plain fill and says so", async () => {
    await households();
    pickBarangay("Lual");
    expect(style("Lual").fillColor).not.toBe(BANDS);
    expect(within(summary()).getByText("No surveyed households")).toBeInTheDocument();
    expect(document.querySelector("#gis-household-bands")).toBeNull();
  });

  test("a barangay the map has no outline for still gets its summary", async () => {
    await households();
    pickBarangay("Poblacion");
    expect(within(summary()).getByText("Total: 3 households")).toBeInTheDocument();
    expect(geojson.features.some((item) => mockGeoJSON.style(item).fillColor === BANDS)).toBe(false);
  });

  test("an unknown status is counted apart and drawn with the green band, as on the mobile app", async () => {
    mockHouseholds = [house(1, "San Roque", "violation"), house(2, "San Roque", "good_standing"), house(3, "San Roque", "mystery")];
    await households();
    pickBarangay("San Roque");
    const box = within(summary());
    expect(box.getByText("Unknown status").closest("li")).toHaveTextContent("1 (33%)");
    expect(box.getByText(/shown with the green band/)).toBeInTheDocument();
    expect(stops().map(([offset]) => offset)).toEqual([0, 1 / 3, 1 / 3, 1 / 3, 1 / 3, 1]);
  });

  test("without unknown statuses the note and the row are absent", async () => {
    await households();
    pickBarangay("San Roque");
    expect(within(summary()).queryByText("Unknown status")).toBeNull();
    expect(within(summary()).queryByText(/green band/)).toBeNull();
  });

  test("while the household records are still loading nothing is claimed", async () => {
    fetchHouseholdRecords.mockImplementation(() => new Promise(() => {}));
    render(<SanitaryGISMap />);
    fireEvent.click(screen.getByRole("button", { name: "Households" }));
    pickBarangay("San Roque");
    expect(summary()).toBeNull();
    expect(screen.queryByText("No surveyed households")).toBeNull();
  });
});

describe("the other views", () => {
  test("Establishments keeps its own style and shows no household summary", async () => {
    render(<SanitaryGISMap />);
    pickBarangay("San Roque");
    expect(style("San Roque")).toMatchObject({ fillColor: "#0ea5e9", fillOpacity: 0.16 });
    expect(style("San Roque").noClip).toBeUndefined();
    expect(document.querySelector("#gis-household-bands")).toBeNull();
    expect(summary()).toBeNull();
  });

  test("pins and the household list keep working with a barangay selected", async () => {
    await households();
    pickBarangay("San Roque");
    expect(screen.getAllByTestId("map-marker")).toHaveLength(2);
    // The list holds every household of the barangay, including the one without coordinates.
    const list = within(document.querySelector(".gis-list"));
    expect(list.getByText("Head 1")).toBeInTheDocument();
    expect(list.getByText("Head 3")).toBeInTheDocument();
  });
});
