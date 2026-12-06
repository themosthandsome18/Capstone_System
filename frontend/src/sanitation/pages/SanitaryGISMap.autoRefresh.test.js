/**
 * Cleanup #2E Phase C1: the GIS map in establishment mode follows refreshed
 * establishment data without moving the map, remounting markers or the
 * boundary layer, and keeps the selection by ID. Synthetic data only.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, within } from "@testing-library/react";

const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };
let mockGeoJSON;
let mockGeoJSONMounts = 0;
let mockCtx;
let mockPopupHandlers;

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("react-leaflet", () => {
  const mockReact = require("react");
  return {
    MapContainer: ({ children }) => <div data-testid="map-container">{children}</div>,
    TileLayer: () => null,
    GeoJSON: (props) => {
      mockGeoJSON = props;
      mockReact.useEffect(() => { mockGeoJSONMounts += 1; }, []);
      return null;
    },
    Popup: ({ children, eventHandlers }) => { mockPopupHandlers = eventHandlers; return <div data-testid="popup">{children}</div>; },
    Marker: ({ position, icon, title, children, eventHandlers }) => (
      <div data-testid="map-marker" data-position={JSON.stringify(position)} data-icon={icon.options.html} title={title} onClick={eventHandlers?.click}>{children}</div>
    ),
    useMap: () => mockMap,
  };
});
jest.mock("../services/sanitationApi", () => ({ fetchHouseholdRecords: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const SanitaryGISMap = require("./SanitaryGISMap").default;

const A = { id: 1, business_name: "Synthetic Alpha", business_type_name: "Resort", barangay: "Daungan",
  compliance_status: "good_standing", latitude: 14.19, longitude: 121.73 };
const B = { id: 2, business_name: "Synthetic Bravo", business_type_name: "Resort", barangay: "Daungan",
  compliance_status: "good_standing", latitude: 14.2, longitude: 121.74 };
const C = { id: 3, business_name: "Synthetic Charlie", business_type_name: "Resort", barangay: "Polo",
  compliance_status: "for_completion", latitude: 14.21, longitude: 121.75 };

function context(establishments) {
  return {
    establishments, complaintData: null, loading: false, error: null, refreshComplaintData: jest.fn(),
    householdRecords: [], householdStatus: "success", barangays: [],
  };
}
const mapCalls = () => mockMap.flyTo.mock.calls.length + mockMap.fitBounds.mock.calls.length + mockMap.setView.mock.calls.length;
const marker = (name) => screen.getAllByTestId("map-marker").find((el) => el.title.startsWith(name));
// The chosen record is its highlighted row in the panel list (there is no separate card).
const sideCard = () => document.querySelector(".gis-item.active");
const NOTICE = "The selected establishment no longer matches the current filters";

async function refresh(view, establishments) {
  mockCtx = { ...mockCtx, establishments };
  view.rerender(<SanitaryGISMap />);
  await act(async () => {});
}

beforeEach(() => {
  Object.values(mockMap).forEach((fn) => fn.mockClear());
  mockGeoJSONMounts = 0;
  mockCtx = context([A, B, C]);
});

test("a data refresh never moves the map, even when coordinates change; the marker moves", async () => {
  const view = render(<SanitaryGISMap />);
  await act(async () => {});
  fireEvent.click(marker("Synthetic Bravo"));
  await act(async () => {});
  const before = mapCalls();
  await refresh(view, [A, { ...B, compliance_status: "violation", latitude: 14.25, longitude: 121.8 }, C]);
  await refresh(view, [A, { ...B, compliance_status: "violation", latitude: 14.26, longitude: 121.81 }, { ...C }]);
  expect(mapCalls()).toBe(before);
  expect(marker("Synthetic Bravo")).toHaveAttribute("data-position", "[14.26,121.81]");
});

test("marker colour, popup content and the side card update in place; markers are not remounted", async () => {
  const view = render(<SanitaryGISMap />);
  await act(async () => {});
  fireEvent.click(marker("Synthetic Bravo"));
  const node = marker("Synthetic Bravo");
  await refresh(view, [A, { ...B, compliance_status: "violation" }, C]);
  expect(marker("Synthetic Bravo")).toBe(node);
  expect(marker("Synthetic Bravo").getAttribute("data-icon")).toContain("#dc2626");
  expect(within(marker("Synthetic Bravo")).getByTestId("popup")).toHaveTextContent(/Non-Compliant/);
  expect(sideCard()).toHaveTextContent("Synthetic Bravo");
  expect(sideCard()).toHaveTextContent(/Non-Compliant/);
});

test("the selection is kept by ID when the list order changes", async () => {
  const view = render(<SanitaryGISMap />);
  await act(async () => {});
  fireEvent.click(marker("Synthetic Charlie"));
  await refresh(view, [{ ...C }, { ...B }, { ...A }]);
  expect(sideCard()).toHaveTextContent("Synthetic Charlie");
});

test("a selection that drops out of the filters shows the notice instead of another record, and returns", async () => {
  const view = render(<SanitaryGISMap />);
  await act(async () => {});
  fireEvent.change(screen.getByLabelText("Status:"), { target: { value: "good_standing" } });
  fireEvent.click(marker("Synthetic Bravo"));
  await refresh(view, [A, { ...B, compliance_status: "violation" }, C]);
  expect(screen.getByRole("status", { name: "Selected establishment" })).toHaveTextContent(NOTICE);
  expect(sideCard()).toBeNull();
  expect(document.querySelector(".gis-item.active")).toBeNull();
  await refresh(view, [A, { ...B, compliance_status: "good_standing" }, C]);
  expect(screen.queryByText(NOTICE)).toBeNull();
  expect(sideCard()).toHaveTextContent("Synthetic Bravo");
});

test("a selection removed by the user's own filter change also shows the notice", async () => {
  render(<SanitaryGISMap />);
  await act(async () => {});
  fireEvent.click(marker("Synthetic Charlie"));
  fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: "Daungan" } });
  expect(screen.getByRole("status", { name: "Selected establishment" })).toHaveTextContent(NOTICE);
  expect(sideCard()).toBeNull();
});

test("without a chosen selection the first record is still shown, as before", async () => {
  render(<SanitaryGISMap />);
  await act(async () => {});
  expect(sideCard()).toHaveTextContent("Synthetic Alpha");
});

test("user intents still fit the map: selection, barangay, status and reset", async () => {
  render(<SanitaryGISMap />);
  await act(async () => {});
  let before = mapCalls();
  fireEvent.click(marker("Synthetic Charlie"));
  await act(async () => {});
  expect(mockMap.flyTo).toHaveBeenLastCalledWith([14.21, 121.75], 16, { duration: 0.5 });
  before = mapCalls();
  fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: "Polo" } });
  await act(async () => {});
  expect(mapCalls()).toBeGreaterThan(before);
  before = mapCalls();
  fireEvent.change(screen.getByLabelText("Status:"), { target: { value: "for_completion" } });
  await act(async () => {});
  expect(mapCalls()).toBeGreaterThan(before);
  before = mapCalls();
  fireEvent.click(screen.getByRole("button", { name: /Reset View/ }));
  await act(async () => {});
  expect(mapCalls()).toBeGreaterThan(before);
});

test("the boundary layer is not rebuilt on refresh; its tooltips are updated in place", async () => {
  const view = render(<SanitaryGISMap />);
  await act(async () => {});
  const mounts = mockGeoJSONMounts;
  const layer = { bindTooltip: jest.fn(), on: jest.fn(), setTooltipContent: jest.fn() };
  act(() => { mockGeoJSON.onEachFeature({ properties: { NAME_3: "Daungan" } }, layer); });
  expect(layer.bindTooltip.mock.calls[0][0]).toContain("Good Standing: 2");
  await refresh(view, [A, { ...B, compliance_status: "violation" }, C]);
  expect(mockGeoJSONMounts).toBe(mounts);
  expect(layer.setTooltipContent).toHaveBeenLastCalledWith(expect.stringContaining("Non-Compliant: 1"));
  expect(layer.setTooltipContent).toHaveBeenLastCalledWith(expect.stringContaining("Good Standing: 1"));
});

test("an open popup auto-pans when opened but never when refreshed data updates it", async () => {
  render(<SanitaryGISMap />);
  await act(async () => {});
  const popup = { options: { autoPan: true } };
  mockPopupHandlers.add({ target: popup });
  expect(popup.options.autoPan).toBe(false);
  mockPopupHandlers.remove({ target: popup });
  expect(popup.options.autoPan).toBe(true);
});

