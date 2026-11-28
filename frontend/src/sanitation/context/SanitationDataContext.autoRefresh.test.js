/**
 * Cleanup #2E Phase A: quiet background refresh of establishments, inspections
 * and dashboard data. Synthetic data only; the API module is mocked.
 */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");

const TOKEN_KEY = "capstone_auth_token";
let context;
function Probe() { context = useSanitationData(); return null; }

const OLD = {
  establishments: [{ id: 1, business_name: "Synthetic One", compliance_status: "for_completion" }],
  inspections: [{ id: 5, establishment: 1, is_draft: false, checklist_items: [] }],
  dashboardData: { generatedAt: "t0", summary: { totalEstablishments: 1, violators: 0 } },
};
const NEW = {
  establishments: [{ id: 1, business_name: "Synthetic One", compliance_status: "violation" }],
  inspections: [...OLD.inspections, { id: 6, establishment: 1, is_draft: false, checklist_items: [] }],
  dashboardData: { generatedAt: "t1", summary: { totalEstablishments: 1, violators: 1 } },
};

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function serve(snapshot) {
  api.fetchSanitationEstablishments.mockResolvedValue(snapshot.establishments);
  api.fetchSanitationInspections.mockResolvedValue(snapshot.inspections);
  api.fetchSanitationDashboard.mockResolvedValue(snapshot.dashboardData);
}

function holdBatch() {
  const parts = { establishments: deferred(), inspections: deferred(), dashboardData: deferred() };
  api.fetchSanitationEstablishments.mockImplementationOnce(() => parts.establishments.promise);
  api.fetchSanitationInspections.mockImplementationOnce(() => parts.inspections.promise);
  api.fetchSanitationDashboard.mockImplementationOnce(() => parts.dashboardData.promise);
  return (snapshot) => {
    parts.establishments.resolve(snapshot.establishments);
    parts.inspections.resolve(snapshot.inspections);
    parts.dashboardData.resolve(snapshot.dashboardData);
  };
}

async function mount() {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
}

beforeEach(() => {
  jest.resetAllMocks();
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  api.fetchSanitationBootstrap.mockResolvedValue({ ...OLD, businessTypes: [{ id: 2 }] });
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [], householdRecords: [], householdDashboardData: {} });
  api.fetchSanitationReports.mockResolvedValue({});
  serve(NEW);
});
afterEach(() => window.localStorage.removeItem(TOKEN_KEY));

test("a background batch publishes all three responses together without global loading or errors", async () => {
  await mount();
  const flags = [];
  let result;
  await act(async () => {
    const pending = context.refreshCoreInBackground();
    flags.push([context.loading, context.actionLoading, context.error]);
    result = await pending;
  });
  expect(result.status).toBe("published");
  expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(1);
  expect(context.establishments).toEqual(NEW.establishments);
  expect(context.inspections).toEqual(NEW.inspections);
  expect(context.dashboardData).toEqual(NEW.dashboardData);
  expect(context.businessTypes).toEqual([{ id: 2 }]);
  expect(flags).toEqual([[false, false, ""]]);
  expect([context.loading, context.actionLoading, context.error]).toEqual([false, false, ""]);
  expect(context.backgroundRefresh.status).toBe("idle");
  expect(typeof context.backgroundRefresh.lastSuccessAt).toBe("number");
  expect(context.getLastCoreSyncAt()).toBe(context.backgroundRefresh.lastSuccessAt);
});

test("the abort signal is passed to every background request", async () => {
  await mount();
  const controller = new AbortController();
  await act(async () => { await context.refreshCoreInBackground({ signal: controller.signal }); });
  for (const fn of [api.fetchSanitationEstablishments, api.fetchSanitationInspections, api.fetchSanitationDashboard]) {
    expect(fn).toHaveBeenCalledWith({ signal: controller.signal });
  }
});

test.each([
  ["establishments not a list", { ...NEW, establishments: { rows: [] } }],
  ["establishment without an id", { ...NEW, establishments: [{ business_name: "No id" }] }],
  ["inspections not a list", { ...NEW, inspections: null }],
  ["inspection without a boolean draft flag", { ...NEW, inspections: [{ id: 6, establishment: 1, checklist_items: [] }] }],
  ["inspection without checklist rows", { ...NEW, inspections: [{ id: 6, establishment: 1, is_draft: false }] }],
  ["dashboard without summary", { ...NEW, dashboardData: { generatedAt: "t1" } }],
  ["dashboard as a list", { ...NEW, dashboardData: [] }],
])("a malformed response (%s) keeps the complete previous snapshot", async (_label, snapshot) => {
  await mount();
  serve(snapshot);
  let result;
  await act(async () => { result = await context.refreshCoreInBackground(); });
  expect(result.status).toBe("failed");
  expect(context.establishments).toEqual(OLD.establishments);
  expect(context.inspections).toEqual(OLD.inspections);
  expect(context.dashboardData).toEqual(OLD.dashboardData);
  expect(context.error).toBe("");
  expect(context.backgroundRefresh.status).toBe("error");
});

test("one failing request keeps all three previous values", async () => {
  await mount();
  api.fetchSanitationDashboard.mockRejectedValue(new Error("Synthetic outage"));
  let result;
  await act(async () => { result = await context.refreshCoreInBackground(); });
  expect(result.status).toBe("failed");
  expect(context.establishments).toEqual(OLD.establishments);
  expect(context.inspections).toEqual(OLD.inspections);
  expect(context.backgroundRefresh).toMatchObject({ status: "error", error: "Synthetic outage" });
  expect([context.loading, context.actionLoading, context.error]).toEqual([false, false, ""]);
});

test("a later success clears the background error", async () => {
  await mount();
  api.fetchSanitationDashboard.mockRejectedValueOnce(new Error("Synthetic outage"));
  await act(async () => { await context.refreshCoreInBackground(); });
  await act(async () => { await context.refreshCoreInBackground(); });
  expect(context.backgroundRefresh).toMatchObject({ status: "idle", error: "" });
  expect(context.dashboardData).toEqual(NEW.dashboardData);
});

test("a batch started before a local establishment save cannot overwrite it", async () => {
  await mount();
  const release = holdBatch();
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  api.createSanitationEstablishment.mockResolvedValue({ id: 2, business_name: "Saved locally" });
  api.fetchSanitationBootstrap.mockResolvedValue({ ...OLD, establishments: [...OLD.establishments, { id: 2, business_name: "Saved locally" }] });
  await act(async () => { await context.createEstablishment({}); });
  let result;
  await act(async () => { release(NEW); result = await batch; });
  expect(result.status).toBe("stale");
  expect(context.establishments.map((item) => item.id)).toEqual([1, 2]);
});

test("a batch started before an inspection save and its refresh is rejected", async () => {
  await mount();
  const release = holdBatch();
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  const saved = { id: 7, establishment: 1, is_draft: false, checklist_items: [] };
  api.updateSanitationInspection.mockResolvedValue(saved);
  api.fetchSanitationBootstrap.mockResolvedValue({ ...OLD, inspections: [saved] });
  await act(async () => { await context.updateInspection(7, {}); });
  let result;
  await act(async () => { release(NEW); result = await batch; });
  expect(result.status).toBe("stale");
  expect(context.inspections).toEqual([saved]);
});

test("a save that completes while a batch is in flight wins even if its own refresh fails", async () => {
  await mount();
  const release = holdBatch();
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  api.createSanitationInspection.mockResolvedValue({ id: 8 });
  api.fetchSanitationBootstrap.mockRejectedValue(new Error("Refresh offline"));
  await act(async () => { await context.createInspection({}); });
  let result;
  await act(async () => { release(OLD); result = await batch; });
  expect(result.status).toBe("stale");
});

test("a newer bootstrap read supersedes an older background batch", async () => {
  await mount();
  const release = holdBatch();
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  const fresh = { ...NEW, establishments: [{ id: 1, business_name: "From bootstrap" }] };
  api.fetchSanitationBootstrap.mockResolvedValue(fresh);
  await act(async () => { await context.reload({ includeHouseholds: false, background: true }); });
  let result;
  await act(async () => { release(OLD); result = await batch; });
  expect(result.status).toBe("stale");
  expect(context.establishments).toEqual(fresh.establishments);
});

test("an older bootstrap response cannot overwrite a newer background batch", async () => {
  await mount();
  const slow = deferred();
  api.fetchSanitationBootstrap.mockImplementationOnce(() => slow.promise);
  let reload;
  act(() => { reload = context.reload({ includeHouseholds: false, background: true }); });
  // A batch is skipped while a bootstrap read is running...
  let skipped;
  await act(async () => { skipped = await context.refreshCoreInBackground(); });
  expect(skipped.status).toBe("skipped");
  // ...but a manual read started later wins over the older bootstrap.
  api.fetchSanitationEstablishments.mockResolvedValue(NEW.establishments);
  await act(async () => { await context.refreshEstablishments(); });
  await act(async () => { slow.resolve({ ...OLD, businessTypes: [{ id: 3 }] }); await reload; });
  expect(context.establishments).toEqual(NEW.establishments);
  expect(context.businessTypes).toEqual([{ id: 3 }]);
});

test("a manual read that returns after a newer batch does not roll the list back", async () => {
  await mount();
  const slow = deferred();
  api.fetchSanitationEstablishments.mockImplementationOnce(() => slow.promise);
  let manual;
  act(() => { manual = context.refreshEstablishments(); });
  await act(async () => { await context.refreshCoreInBackground(); });
  expect(context.establishments).toEqual(NEW.establishments);
  let returned;
  await act(async () => { slow.resolve(OLD.establishments); returned = await manual; });
  expect(returned).toEqual(OLD.establishments);
  expect(context.establishments).toEqual(NEW.establishments);
});

test("a response belonging to a previous session is discarded", async () => {
  await mount();
  const release = holdBatch();
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-B");
  let result;
  await act(async () => { release(NEW); result = await batch; });
  expect(result.status).toBe("cancelled");
  expect(context.establishments).toEqual(OLD.establishments);
  expect(context.backgroundRefresh.status).toBe("idle");
});

test("a failure from a previous session is not reported", async () => {
  await mount();
  const parts = deferred();
  api.fetchSanitationEstablishments.mockImplementationOnce(() => parts.promise);
  let batch;
  act(() => { batch = context.refreshCoreInBackground(); });
  window.localStorage.removeItem(TOKEN_KEY);
  let result;
  await act(async () => { parts.reject(new Error("Unauthorized")); result = await batch; });
  expect(result.status).toBe("cancelled");
  expect(context.backgroundRefresh.status).toBe("idle");
});

test("a cancelled batch (isCurrent false) publishes nothing and reports nothing", async () => {
  await mount();
  const release = holdBatch();
  let current = true;
  let batch;
  act(() => { batch = context.refreshCoreInBackground({ isCurrent: () => current }); });
  current = false;
  let result;
  await act(async () => { release(NEW); result = await batch; });
  expect(result.status).toBe("cancelled");
  expect(context.establishments).toEqual(OLD.establishments);
});

test("a background old-session bootstrap is discarded too", async () => {
  await mount();
  const slow = deferred();
  api.fetchSanitationBootstrap.mockImplementationOnce(() => slow.promise);
  let reload;
  act(() => { reload = context.reload({ includeHouseholds: false, background: true }); });
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-B");
  await act(async () => { slow.resolve(NEW); await reload; });
  expect(context.establishments).toEqual(OLD.establishments);
});

test("no background batch runs without a session", async () => {
  await mount();
  window.localStorage.removeItem(TOKEN_KEY);
  let result;
  await act(async () => { result = await context.refreshCoreInBackground(); });
  expect(result.status).toBe("skipped");
  expect(api.fetchSanitationEstablishments).not.toHaveBeenCalled();
});

test("unchanged lists keep their references so screens do not recompute", async () => {
  await mount();
  serve({ ...OLD, dashboardData: { ...OLD.dashboardData, generatedAt: "t2" } });
  const establishments = context.establishments;
  const inspections = context.inspections;
  await act(async () => { await context.refreshCoreInBackground(); });
  expect(context.establishments).toBe(establishments);
  expect(context.inspections).toBe(inspections);
  expect(context.dashboardData.generatedAt).toBe("t2");
});

test("an unmounted provider ignores a late batch", async () => {
  const view = render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  const release = holdBatch();
  const batch = context.refreshCoreInBackground();
  const errors = jest.spyOn(console, "error").mockImplementation(() => {});
  try {
    view.unmount();
    release(NEW);
    expect((await batch).status).toBe("cancelled");
    expect(errors).not.toHaveBeenCalled();
  } finally { errors.mockRestore(); }
});
