/**
 * Cleanup #2E Phase B1: background refresh by key, background participants,
 * and the remembered applied Reports filters. Synthetic data only.
 */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");

const TOKEN_KEY = "capstone_auth_token";
let context;
function Probe() { context = useSanitationData(); return null; }

const LISTS = {
  establishments: [{ id: 1, business_name: "Synthetic One", compliance_status: "for_completion" }],
  inspections: [{ id: 5, establishment: 1, is_draft: false, checklist_items: [] }],
  dashboardData: { generatedAt: "t0", summary: { totalEstablishments: 1 } },
};
const report = (marker, extra = {}) => ({
  generatedAt: marker, summary: { totalEstablishments: 1, marker }, byType: [], questionAnswers: [], ...extra,
});
const FILTERED = { barangay: "Polo", include_questions: true };

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function mount() {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  await act(async () => {});
}

beforeEach(() => {
  jest.resetAllMocks();
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  api.fetchSanitationBootstrap.mockResolvedValue({ ...LISTS, businessTypes: [], reportData: null });
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [], householdRecords: [], householdDashboardData: {} });
  api.fetchSanitationReports.mockResolvedValue(report("unfiltered"));
  api.fetchSanitationEstablishments.mockResolvedValue([{ id: 1, business_name: "Refreshed" }]);
  api.fetchSanitationInspections.mockResolvedValue([{ id: 6, establishment: 1, is_draft: false, checklist_items: [] }]);
  api.fetchSanitationDashboard.mockResolvedValue({ generatedAt: "t1", summary: { totalEstablishments: 9 } });
});
afterEach(() => window.localStorage.removeItem(TOKEN_KEY));

describe("refresh by key", () => {
  test("only the requested lists are read and published", async () => {
    await mount();
    let result;
    await act(async () => { result = await context.refreshCoreInBackground({ keys: ["establishments", "inspections"] }); });
    expect(result.status).toBe("published");
    expect(api.fetchSanitationEstablishments).toHaveBeenCalledTimes(1);
    expect(api.fetchSanitationInspections).toHaveBeenCalledTimes(1);
    expect(api.fetchSanitationDashboard).not.toHaveBeenCalled();
    expect(context.establishments).toEqual([{ id: 1, business_name: "Refreshed" }]);
    expect(context.dashboardData).toEqual(LISTS.dashboardData);
  });

  test("a malformed requested list keeps every requested list", async () => {
    await mount();
    api.fetchSanitationInspections.mockResolvedValue([{ id: 6 }]);
    let result;
    await act(async () => { result = await context.refreshCoreInBackground({ keys: ["establishments", "inspections"] }); });
    expect(result.status).toBe("failed");
    expect(context.establishments).toEqual(LISTS.establishments);
    expect(context.inspections).toEqual(LISTS.inspections);
  });

  test("the sync time is tracked per list", async () => {
    await mount();
    const before = context.getLastCoreSyncAt(["dashboardData"]);
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 5)); });
    await act(async () => { await context.refreshCoreInBackground({ keys: ["establishments"] }); });
    expect(context.getLastCoreSyncAt(["establishments"])).toBeGreaterThan(before);
    expect(context.getLastCoreSyncAt(["dashboardData"])).toBe(before);
    expect(context.getLastCoreSyncAt(["establishments", "dashboardData"])).toBe(before);
  });

  test("the current source of each list is recorded for consumers that need list-endpoint data", async () => {
    await mount();
    expect(context.getCoreListSource("establishments").source).toBe("bootstrap");
    await act(async () => { await context.refreshCoreInBackground({ keys: ["establishments"] }); });
    expect(context.getCoreListSource("establishments").source).toBe("list");
    expect(context.getCoreListSource("inspections").source).toBe("bootstrap");
    api.createSanitationEstablishment.mockResolvedValue({ id: 2 });
    api.fetchSanitationBootstrap.mockReturnValueOnce(new Promise(() => {}));
    await act(async () => { context.createEstablishment({}); await Promise.resolve(); });
    expect(context.getCoreListSource("establishments").source).toBe("local");
  });
});

describe("background participants", () => {
  test("a registered participant runs in the same batch with the batch signal; unregistering stops it", async () => {
    await mount();
    const participant = jest.fn(async () => ({ status: "published" }));
    let unregister;
    act(() => { unregister = context.registerBackgroundParticipant(participant); });
    const controller = new AbortController();
    await act(async () => { await context.refreshCoreInBackground({ signal: controller.signal, keys: ["establishments"] }); });
    expect(participant).toHaveBeenCalledTimes(1);
    expect(participant.mock.calls[0][0].signal).toBe(controller.signal);
    expect(participant.mock.calls[0][0].isCurrent()).toBe(true);
    act(() => unregister());
    await act(async () => { await context.refreshCoreInBackground({ keys: ["establishments"] }); });
    expect(participant).toHaveBeenCalledTimes(1);
  });

  test("a participant failure is a background failure but does not undo published lists", async () => {
    await mount();
    act(() => { context.registerBackgroundParticipant(async () => ({ status: "failed", error: new Error("Synthetic participant outage") })); });
    await act(async () => { await context.refreshCoreInBackground({ keys: ["establishments"] }); });
    expect(context.establishments).toEqual([{ id: 1, business_name: "Refreshed" }]);
    expect(context.backgroundRefresh).toMatchObject({ status: "error", error: "Synthetic participant outage" });
    expect([context.loading, context.actionLoading, context.error]).toEqual([false, false, ""]);
  });

  test("a throwing participant is contained", async () => {
    await mount();
    act(() => { context.registerBackgroundParticipant(() => { throw new Error("Synthetic throw"); }); });
    let result;
    await act(async () => { result = await context.refreshCoreInBackground({ keys: ["establishments"] }); });
    expect(result.status).toBe("published");
    expect(context.backgroundRefresh.status).toBe("error");
  });

  test("participants do not run when the batch is skipped", async () => {
    await mount();
    const participant = jest.fn(async () => ({ status: "published" }));
    act(() => { context.registerBackgroundParticipant(participant); });
    window.localStorage.removeItem(TOKEN_KEY);
    await act(async () => { await context.refreshCoreInBackground(); });
    expect(participant).not.toHaveBeenCalled();
  });
});

describe("remembered applied report filters", () => {
  test("background report refresh re-requests the last applied filters with the batch signal", async () => {
    await mount();
    api.fetchSanitationReports.mockResolvedValue(report("filtered"));
    await act(async () => { await context.refreshReportData(FILTERED); });
    expect(context.getReportParams()).toEqual(FILTERED);
    api.fetchSanitationReports.mockResolvedValue(report("filtered-2"));
    const controller = new AbortController();
    let result;
    await act(async () => { result = await context.refreshReportInBackground({ signal: controller.signal }); });
    expect(result.status).toBe("published");
    expect(api.fetchSanitationReports).toHaveBeenLastCalledWith(FILTERED, { signal: controller.signal });
    expect(context.reportData.generatedAt).toBe("filtered-2");
  });

  test("nothing is requested before any filters were applied", async () => {
    await mount();
    const calls = api.fetchSanitationReports.mock.calls.length;
    let result;
    await act(async () => { result = await context.refreshReportInBackground(); });
    expect(result.status).toBe("skipped");
    expect(api.fetchSanitationReports).toHaveBeenCalledTimes(calls);
  });

  test("a background report older than a newer applied-filter read is rejected", async () => {
    await mount();
    await act(async () => { await context.refreshReportData({ include_questions: true }); });
    const slow = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => slow.promise);
    let background;
    act(() => { background = context.refreshReportInBackground(); });
    api.fetchSanitationReports.mockResolvedValueOnce(report("applied-polo"));
    await act(async () => { await context.refreshReportData(FILTERED); });
    let result;
    await act(async () => { slow.resolve(report("old-unfiltered")); result = await background; });
    expect(result.status).toBe("stale");
    expect(context.reportData.generatedAt).toBe("applied-polo");
  });

  test("filters applied while a background report is in flight win even before their response", async () => {
    await mount();
    await act(async () => { await context.refreshReportData({ include_questions: true }); });
    const slow = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => slow.promise);
    let background;
    act(() => { background = context.refreshReportInBackground(); });
    const applied = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => applied.promise);
    let explicit;
    act(() => { explicit = context.refreshReportData(FILTERED); });
    let result;
    await act(async () => { slow.resolve(report("old-unfiltered")); result = await background; });
    expect(result.status).toBe("stale");
    await act(async () => { applied.resolve(report("applied-polo")); await explicit; });
    expect(context.reportData.generatedAt).toBe("applied-polo");
  });

  test("an older explicit read cannot overwrite a newer explicit read", async () => {
    await mount();
    const first = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => first.promise);
    let a;
    act(() => { a = context.refreshReportData({ include_questions: true }); });
    api.fetchSanitationReports.mockResolvedValueOnce(report("second"));
    await act(async () => { await context.refreshReportData(FILTERED); });
    let returned;
    await act(async () => { first.resolve(report("first")); returned = await a; });
    expect(returned.generatedAt).toBe("first");
    expect(context.reportData.generatedAt).toBe("second");
  });

  test("a background report from a previous session is discarded", async () => {
    await mount();
    await act(async () => { await context.refreshReportData(FILTERED); });
    const slow = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => slow.promise);
    let background;
    act(() => { background = context.refreshReportInBackground(); });
    window.localStorage.setItem(TOKEN_KEY, "synthetic-session-B");
    let result;
    await act(async () => { slow.resolve(report("other-session")); result = await background; });
    expect(result.status).toBe("cancelled");
    expect(context.reportData.generatedAt).not.toBe("other-session");
  });

  test.each([
    ["not an object", []],
    ["no summary", { byType: [], questionAnswers: [] }],
    ["byType not a list", { summary: {}, byType: {}, questionAnswers: [] }],
    ["questionAnswers not a list", { summary: {}, byType: [], questionAnswers: null }],
  ])("a malformed background report (%s) keeps the last good report", async (_label, bad) => {
    await mount();
    api.fetchSanitationReports.mockResolvedValue(report("good"));
    await act(async () => { await context.refreshReportData(FILTERED); });
    api.fetchSanitationReports.mockResolvedValue(bad);
    let result;
    await act(async () => { result = await context.refreshReportInBackground(); });
    expect(result.status).toBe("failed");
    expect(context.reportData.generatedAt).toBe("good");
    expect(context.error).toBe("");
  });

  test("a save's follow-up reload keeps the applied filters and never clears the report", async () => {
    await mount();
    api.fetchSanitationReports.mockResolvedValue(report("filtered"));
    await act(async () => { await context.refreshReportData(FILTERED); });
    const seen = [];
    let reportAfterBootstrap;
    api.fetchSanitationBootstrap.mockImplementationOnce(async () => {
      return { ...LISTS, businessTypes: [], reportData: null };
    });
    api.fetchSanitationReports.mockImplementation(async (params) => { seen.push(params); reportAfterBootstrap = context.reportData; return report("post-save-filtered"); });
    api.createSanitationInspection.mockResolvedValue({ id: 9 });
    await act(async () => { await context.createInspection({}); });
    await act(async () => {});
    expect(seen).toEqual([FILTERED]);
    expect(reportAfterBootstrap?.generatedAt).toBe("filtered");
    expect(context.reportData.generatedAt).toBe("post-save-filtered");
  });

  test("a household save's report reload keeps the applied filters", async () => {
    await mount();
    await act(async () => { await context.refreshReportData(FILTERED); });
    api.fetchSanitationReports.mockClear();
    api.createHouseholdRecord.mockResolvedValue({ id: 4 });
    await act(async () => { await context.createHousehold({}); });
    expect(api.fetchSanitationReports).toHaveBeenCalledWith(FILTERED);
  });

  test("a save marks reports as written, so an earlier background report is rejected", async () => {
    await mount();
    await act(async () => { await context.refreshReportData(FILTERED); });
    const slow = deferred();
    api.fetchSanitationReports.mockImplementationOnce(() => slow.promise);
    let background;
    act(() => { background = context.refreshReportInBackground(); });
    api.createSanitationInspection.mockResolvedValue({ id: 9 });
    api.fetchSanitationReports.mockResolvedValue(report("post-save"));
    await act(async () => { await context.createInspection({}); });
    let result;
    await act(async () => { slow.resolve(report("pre-save")); result = await background; });
    expect(result.status).toBe("stale");
    expect(context.reportData.generatedAt).toBe("post-save");
  });

  test("a plain refresh without filters (Household report page) is remembered as unfiltered", async () => {
    await mount();
    await act(async () => { await context.refreshReportData(FILTERED); });
    await act(async () => { await context.refreshReportData(); });
    expect(context.getReportParams()).toEqual({});
  });
});
