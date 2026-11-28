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
