/**
 * Cleanup #2E Phase B1/C1: which lists the shell scheduler refreshes on each
 * route, measured as real request counts. Synthetic data; API mocked.
 */
import React from "react";
import { act, render } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "../../context/SanitationDataContext";
import { AUTO_REFRESH_INTERVAL_MS } from "../../context/useSanitationAutoRefresh";
import * as api from "../../services/sanitationApi";

// CRA 5's Jest cannot load react-router-dom's ESM entry; use the installed CJS build.
jest.mock("react-router-dom", () => require("../../../../node_modules/react-router/dist/development/index.js"), { virtual: true });
global.TextEncoder = require("util").TextEncoder;
global.TextDecoder = require("util").TextDecoder;
const { MemoryRouter, Route, Routes } = require("react-router-dom");
const SanitationAppShell = require("./SanitationAppShell").default;

jest.mock("../../services/sanitationApi");
jest.mock("../../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic" }, role: "sanitation" }) }));
jest.mock("./SanitationSidebar", () => () => null);
jest.mock("./SanitationTopbar", () => () => null);
jest.mock("../../../shared/useDocumentBranding", () => () => {});
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div>{children}</div>,
  TileLayer: () => null, GeoJSON: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ children }) => <div>{children}</div>,
  useMap: () => ({ stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() }),
}));

const TOKEN_KEY = "capstone_auth_token";
const LISTS = {
  establishments: [{ id: 1, business_name: "Synthetic One" }],
  inspections: [],
  dashboardData: { generatedAt: "t0", summary: { totalEstablishments: 1 } },
};
let participant;

function Participant() {
  const { registerBackgroundParticipant } = useSanitationData();
  React.useEffect(() => registerBackgroundParticipant(participant), [registerBackgroundParticipant]);
  return <p>reports page</p>;
}

function renderAt(path, element = <p>page</p>) {
  return render(
    <SanitationDataProvider>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/sanitation" element={<SanitationAppShell />}>
            <Route index element={<p>dashboard</p>} />
            <Route path="*" element={element} />
          </Route>
        </Routes>
      </MemoryRouter>
    </SanitationDataProvider>
  );
}

const counts = () => ({
  establishments: api.fetchSanitationEstablishments.mock.calls.length,
  inspections: api.fetchSanitationInspections.mock.calls.length,
  dashboard: api.fetchSanitationDashboard.mock.calls.length,
});
async function flush() { await act(async () => { await Promise.resolve(); }); }
async function advance(ms) { await act(async () => { jest.advanceTimersByTime(ms); }); await flush(); }

beforeEach(() => {
  jest.resetAllMocks();
  jest.useFakeTimers();
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  participant = jest.fn(async () => ({ status: "published" }));
  api.fetchSanitationBootstrap.mockResolvedValue({ ...LISTS, businessTypes: [] });
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [], householdRecords: [], householdDashboardData: {} });
  api.fetchSanitationReports.mockResolvedValue({ summary: {}, byType: [], questionAnswers: [] });
  api.fetchSanitationEstablishments.mockResolvedValue(LISTS.establishments);
  api.fetchSanitationInspections.mockResolvedValue(LISTS.inspections);
  api.fetchSanitationDashboard.mockResolvedValue(LISTS.dashboardData);
  api.fetchSanitationComplaints.mockResolvedValue({ rows: [], summary: {} });
  api.fetchHouseholdRecords.mockResolvedValue([]);
});
afterEach(() => {
  jest.useRealTimers();
  window.localStorage.removeItem(TOKEN_KEY);
});

test("Phase A pages still refresh all three lists", async () => {
  renderAt("/sanitation");
  await flush(); await flush();
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(counts()).toEqual({ establishments: 1, inspections: 1, dashboard: 1 });
});

test("the Reports route refreshes establishments and inspections (no dashboard) and runs its participants", async () => {
  renderAt("/sanitation/reports", <Participant />);
  await flush(); await flush();
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(counts()).toEqual({ establishments: 1, inspections: 1, dashboard: 0 });
  expect(participant).toHaveBeenCalledTimes(1);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(counts()).toEqual({ establishments: 2, inspections: 2, dashboard: 0 });
  expect(participant).toHaveBeenCalledTimes(2);
});

test("routes outside the refresh set make no background requests", async () => {
  renderAt("/sanitation/permits");
  await flush(); await flush();
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(counts()).toEqual({ establishments: 0, inspections: 0, dashboard: 0 });
});

describe("GIS route: exactly one scheduler", () => {
  const { fireEvent, screen } = require("@testing-library/react");
  const SanitaryGISMap = require("../../pages/SanitaryGISMap").default;

  test("establishment mode refreshes only establishments, once per interval; the shell scheduler stays off", async () => {
    renderAt("/sanitation/gis-map", <SanitaryGISMap />);
    await flush(); await flush();
    await advance(AUTO_REFRESH_INTERVAL_MS);
    expect(counts()).toEqual({ establishments: 1, inspections: 0, dashboard: 0 });
    await advance(AUTO_REFRESH_INTERVAL_MS);
    expect(counts()).toEqual({ establishments: 2, inspections: 0, dashboard: 0 });
  });

  test("household and community modes make no core requests; returning to establishments resumes", async () => {
    renderAt("/sanitation/gis-map", <SanitaryGISMap />);
    await flush(); await flush();
    fireEvent.click(screen.getByRole("button", { name: "Households" }));
    await flush();
    await advance(AUTO_REFRESH_INTERVAL_MS * 3);
    fireEvent.click(screen.getByRole("button", { name: "Community Reports" }));
    await flush();
    await advance(AUTO_REFRESH_INTERVAL_MS * 3);
    expect(counts()).toEqual({ establishments: 0, inspections: 0, dashboard: 0 });
    fireEvent.click(screen.getByRole("button", { name: "Establishments" }));
    await flush(); await flush();
    expect(counts()).toEqual({ establishments: 1, inspections: 0, dashboard: 0 });
    await advance(AUTO_REFRESH_INTERVAL_MS);
    expect(counts()).toEqual({ establishments: 2, inspections: 0, dashboard: 0 });
  });
});