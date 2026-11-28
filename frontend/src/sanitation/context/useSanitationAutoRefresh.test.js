/**
 * Scheduler for the Phase A background refresh: timer, visibility, network,
 * session, coalescing and StrictMode behaviour. Synthetic data only.
 */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import useSanitationAutoRefresh, {
  AUTO_REFRESH_INTERVAL_MS,
  AUTO_REFRESH_TIMEOUT_MS,
} from "./useSanitationAutoRefresh";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");
let mockAuth = { user: { username: "synthetic" } };
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => mockAuth }));

const TOKEN_KEY = "capstone_auth_token";
let context;
function Harness({ enabled }) {
  context = useSanitationData();
  useSanitationAutoRefresh(enabled && !context.loading);
  return null;
}

const BASE = {
  establishments: [{ id: 1, business_name: "Synthetic One" }],
  inspections: [],
  dashboardData: { generatedAt: "t0", summary: { totalEstablishments: 1 } },
};
let visibility = "visible";
let online = true;
let pending = [];

function batchCount() { return api.fetchSanitationEstablishments.mock.calls.length; }
function getCount() {
  return api.fetchSanitationEstablishments.mock.calls.length +
    api.fetchSanitationInspections.mock.calls.length +
    api.fetchSanitationDashboard.mock.calls.length;
}
function lastSignal() {
  const calls = api.fetchSanitationEstablishments.mock.calls;
  return calls[calls.length - 1][0].signal;
}
async function flush() { await act(async () => { await Promise.resolve(); }); }
async function advance(ms) { await act(async () => { jest.advanceTimersByTime(ms); }); await flush(); }
function setVisibility(value) {
  visibility = value;
  act(() => { document.dispatchEvent(new Event("visibilitychange")); });
}
function setOnline(value) {
  online = value;
  act(() => { window.dispatchEvent(new Event(value ? "online" : "offline")); });
}
function holdRequests() {
  // Every request waits until released (or rejects like fetch when aborted).
  const make = (kind) => (options = {}) => new Promise((resolve, reject) => {
    pending.push({ resolve, kind });
    options.signal?.addEventListener("abort", () => {
      const error = new Error("aborted"); error.name = "AbortError"; reject(error);
    });
  });
  api.fetchSanitationEstablishments.mockImplementation(make("establishments"));
  api.fetchSanitationInspections.mockImplementation(make("inspections"));
  api.fetchSanitationDashboard.mockImplementation(make("dashboardData"));
}
function serveImmediately() {
  api.fetchSanitationEstablishments.mockResolvedValue(BASE.establishments);
  api.fetchSanitationInspections.mockResolvedValue(BASE.inspections);
  api.fetchSanitationDashboard.mockResolvedValue(BASE.dashboardData);
}
async function releaseAll() {
  const entries = pending; pending = [];
  await act(async () => { entries.forEach(({ resolve, kind }) => resolve(BASE[kind])); });
}

async function mount(element) {
  const view = render(element);
  await flush();
  await waitFor(() => expect(context.loading).toBe(false));
  return view;
}

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => online });
});
beforeEach(() => {
  jest.resetAllMocks();
  jest.useFakeTimers();
  visibility = "visible"; online = true; pending = [];
  mockAuth = { user: { username: "synthetic" } };
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  api.fetchSanitationBootstrap.mockResolvedValue({ ...BASE });
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [], householdRecords: [], householdDashboardData: {} });
  api.fetchSanitationReports.mockResolvedValue({});
  api.fetchSanitationEstablishments.mockResolvedValue(BASE.establishments);
  api.fetchSanitationInspections.mockResolvedValue(BASE.inspections);
  api.fetchSanitationDashboard.mockResolvedValue(BASE.dashboardData);
});
afterEach(() => {
  jest.useRealTimers();
  window.localStorage.removeItem(TOKEN_KEY);
});

test("first activation after bootstrap waits one interval, then refreshes about six GETs per minute", async () => {
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  expect(getCount()).toBe(0);
  await advance(AUTO_REFRESH_INTERVAL_MS - 1);
  expect(getCount()).toBe(0);
  await advance(1);
  expect(getCount()).toBe(3);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(getCount()).toBe(6);
  expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(1);
  expect(api.fetchSanitationEstablishments).toHaveBeenCalledWith({ signal: expect.any(Object) });
});

test("never starts a second batch while one is in flight and coalesces triggers into one follow-up", async () => {
  holdRequests();
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(batchCount()).toBe(1);
  setOnline(true);
  setVisibility("visible");
  setOnline(true);
  await advance(AUTO_REFRESH_TIMEOUT_MS - 1);
  expect(batchCount()).toBe(1);
  serveImmediately();
  await releaseAll();
  await flush();
  expect(context.backgroundRefresh.status).toBe("idle");
  expect(batchCount()).toBe(2);
  await flush();
  expect(batchCount()).toBe(2);
  // The cadence restarts after the follow-up.
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(batchCount()).toBe(3);
});

test("hiding the page cancels the batch and stops the timer; showing it refreshes immediately", async () => {
  holdRequests();
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  const signal = lastSignal();
  setVisibility("hidden");
  expect(signal.aborted).toBe(true);
  await advance(AUTO_REFRESH_INTERVAL_MS * 4);
  expect(batchCount()).toBe(1);
  setVisibility("visible");
  await flush();
  expect(batchCount()).toBe(2);
  expect(context.backgroundRefresh.status).not.toBe("error");
});

test("going offline cancels; reconnecting refreshes immediately", async () => {
  holdRequests();
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  const signal = lastSignal();
  setOnline(false);
  expect(signal.aborted).toBe(true);
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(batchCount()).toBe(1);
  setOnline(true);
  await flush();
  expect(batchCount()).toBe(2);
});

test("not starting while hidden at activation; the first visible moment refreshes", async () => {
  visibility = "hidden";
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(getCount()).toBe(0);
  setVisibility("visible");
  await flush();
  expect(batchCount()).toBe(1);
});

test("deactivation stops it; reactivation of an eligible page refreshes immediately", async () => {
  const view = await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  view.rerender(<SanitationDataProvider><Harness enabled={false} /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(getCount()).toBe(0);
  view.rerender(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await flush();
  expect(batchCount()).toBe(1);
});

test("deactivation cancels an in-flight batch", async () => {
  holdRequests();
  const view = await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  const signal = lastSignal();
  view.rerender(<SanitationDataProvider><Harness enabled={false} /></SanitationDataProvider>);
  expect(signal.aborted).toBe(true);
});

test("logging out (token cleared) cancels and stops the scheduler", async () => {
  holdRequests();
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  const signal = lastSignal();
  act(() => {
    window.localStorage.removeItem(TOKEN_KEY);
    window.dispatchEvent(new Event("capstone-auth-changed"));
  });
  expect(signal.aborted).toBe(true);
  setVisibility("visible");
  setOnline(true);
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(batchCount()).toBe(1);
});

test("a token replaced by another session stops this scheduler", async () => {
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  act(() => {
    window.localStorage.setItem(TOKEN_KEY, "synthetic-session-B");
    window.dispatchEvent(new Event("storage"));
  });
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(getCount()).toBe(0);
});

test("without an authenticated user nothing is requested", async () => {
  mockAuth = { user: null };
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS * 3);
  expect(getCount()).toBe(0);
});

test("unmount cancels the batch and clears the timer", async () => {
  holdRequests();
  const view = await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  const signal = lastSignal();
  view.unmount();
  expect(signal.aborted).toBe(true);
  serveImmediately();
  await advance(AUTO_REFRESH_INTERVAL_MS * 4);
  setVisibility("visible");
  setOnline(true);
  await flush();
  expect(batchCount()).toBe(1);
});

test("a timed-out batch is reported as a background failure and the snapshot is kept", async () => {
  holdRequests();
  await mount(<SanitationDataProvider><Harness enabled /></SanitationDataProvider>);
  const before = context.establishments;
  await advance(AUTO_REFRESH_INTERVAL_MS);
  await advance(AUTO_REFRESH_TIMEOUT_MS);
  await flush();
  expect(context.backgroundRefresh.status).toBe("error");
  expect(context.establishments).toBe(before);
  expect(context.error).toBe("");
  // The scheduler keeps going after a failure.
  serveImmediately();
  await advance(AUTO_REFRESH_INTERVAL_MS);
  await flush();
  expect(batchCount()).toBe(2);
  expect(context.backgroundRefresh.status).toBe("idle");
});

test("StrictMode double effects never leave two live batches or two timers", async () => {
  await mount(
    <React.StrictMode><SanitationDataProvider><Harness enabled /></SanitationDataProvider></React.StrictMode>
  );
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(batchCount()).toBe(1);
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(batchCount()).toBe(2);
});

function Scheduler() { useSanitationAutoRefresh(true); return null; }
function ModuleSwitch({ shell }) {
  context = useSanitationData();
  return shell && !context.loading ? <React.StrictMode><Scheduler /></React.StrictMode> : null;
}

test("StrictMode remount of the shell after a module switch leaves exactly one live batch", async () => {
  holdRequests();
  const view = await mount(<SanitationDataProvider><ModuleSwitch shell={false} /></SanitationDataProvider>);
  await advance(10000);
  view.rerender(<SanitationDataProvider><ModuleSwitch shell /></SanitationDataProvider>);
  await flush();
  const signals = api.fetchSanitationEstablishments.mock.calls.map((call) => call[0].signal);
  expect(signals.length).toBeGreaterThanOrEqual(1);
  expect(signals.filter((signal) => !signal.aborted)).toHaveLength(1);
  serveImmediately();
  await releaseAll();
  await flush();
  expect(context.backgroundRefresh.status).toBe("idle");
  const after = batchCount();
  await advance(AUTO_REFRESH_INTERVAL_MS);
  expect(batchCount()).toBe(after + 1);
});
