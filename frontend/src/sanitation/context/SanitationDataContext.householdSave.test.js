/**
 * Owner request (before the defense): saving a household shows ONE loader only. The "Please wait..."
 * overlay (actionLoading) covers only the save request; the full-screen "Loading Sanitation
 * Monitoring System..." (loading) never appears after a save; the saved household is shown from the
 * response at once; the household list and dashboard refresh quietly afterwards (the household data
 * stays "success" meanwhile) and an older answer never overwrites a newer save. Same approach as the
 * inspection-save fix (0112c76).
 */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");
let context;
const seen = { loading: [], householdStatus: [] };
function Probe() {
  context = useSanitationData();
  seen.loading.push(context.loading);
  seen.householdStatus.push(context.householdStatus);
  return null;
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

const bootstrap = (rows, dashboard = { summary: { totalHouseholds: rows.length } }) => ({
  barangays: [], householdRecords: rows, householdDashboardData: dashboard,
});

beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationBootstrap.mockResolvedValue({ establishments: [], inspections: [] });
  api.fetchHouseholdBootstrap.mockResolvedValue(bootstrap([{ id: 1, household_head: "Old" }]));
  api.fetchSanitationReports.mockResolvedValue({});
});

async function mounted() {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  await waitFor(() => expect(context.householdStatus).toBe("success"));
  seen.loading = [];
  seen.householdStatus = [];
}

test.each(["create", "update"])(
  "%s: the saved household shows at once, no full-screen loader, the refresh is quiet", async (operation) => {
    await mounted();
    const saved = { id: operation === "create" ? 7 : 1, household_head: "Saved", status: "for_completion" };
    (operation === "create" ? api.createHouseholdRecord : api.updateHouseholdRecord).mockResolvedValue(saved);
    const reload = deferred();
    api.fetchHouseholdBootstrap.mockImplementationOnce(() => reload.promise);

    let result;
    await act(async () => {
      result = await (operation === "create" ? context.createHousehold({}) : context.updateHousehold(1, {}));
    });
    // Resolved while the quiet refresh is still pending.
    expect(result).toEqual(saved);
    expect(context.actionLoading).toBe(false);
    expect(context.householdRecords.find((row) => row.id === saved.id)).toEqual(saved);
    expect(context.householdStatus).toBe("success");
    expect(api.fetchHouseholdBootstrap).toHaveBeenCalledTimes(2); // mount + one quiet refresh

    await act(async () => { reload.resolve(bootstrap([saved, { id: 1, household_head: "Old" }], { summary: { totalHouseholds: 2 } })); });
    await waitFor(() => expect(context.householdDashboardData).toEqual({ summary: { totalHouseholds: 2 } }));
    expect(seen.loading).not.toContain(true);
    expect(seen.householdStatus).not.toContain("loading");
  });

test("the overlay stays on while the save request itself is in flight", async () => {
  await mounted();
  const save = deferred();
  api.createHouseholdRecord.mockImplementationOnce(() => save.promise);
  let pending;
  act(() => { pending = context.createHousehold({}); });
  await waitFor(() => expect(context.actionLoading).toBe(true));
  expect(context.loading).toBe(false);
  await act(async () => { save.resolve({ id: 8 }); await pending; });
  expect(context.actionLoading).toBe(false);
});

test("a failed save keeps the overlay off afterwards, starts no refresh and changes nothing", async () => {
  await mounted();
  api.updateHouseholdRecord.mockRejectedValue(Object.assign(new Error("Conflict"), { status: 409 }));
  await act(async () => { await expect(context.updateHousehold(1, {})).rejects.toThrow("Conflict"); });
  expect(context.actionLoading).toBe(false);
  expect(api.fetchHouseholdBootstrap).toHaveBeenCalledTimes(1);
  expect(context.householdRecords).toEqual([{ id: 1, household_head: "Old" }]);
  expect(seen.loading).not.toContain(true);
});

test("an older refresh that finishes last never overwrites a newer save", async () => {
  await mounted();
  const older = deferred();
  const newer = deferred();
  api.createHouseholdRecord.mockResolvedValue({ id: 9, household_head: "First" });
  api.updateHouseholdRecord.mockResolvedValue({ id: 9, household_head: "Second" });
  api.fetchHouseholdBootstrap.mockImplementationOnce(() => older.promise).mockImplementationOnce(() => newer.promise);
  await act(async () => { await context.createHousehold({}); });
  await act(async () => { await context.updateHousehold(9, {}); });
  await act(async () => { newer.resolve(bootstrap([{ id: 9, household_head: "Second" }])); });
  await act(async () => { older.resolve(bootstrap([{ id: 9, household_head: "STALE" }])); });
  expect(context.householdRecords).toEqual([{ id: 9, household_head: "Second" }]);
});

test("a failed quiet refresh keeps the saved household and the ready state", async () => {
  await mounted();
  api.createHouseholdRecord.mockResolvedValue({ id: 5, household_head: "Kept" });
  api.fetchHouseholdBootstrap.mockRejectedValueOnce(new Error("offline"));
  await act(async () => { await context.createHousehold({}); });
  await waitFor(() => expect(api.fetchHouseholdBootstrap).toHaveBeenCalledTimes(2));
  await act(async () => {});
  expect(context.householdStatus).toBe("success");
  expect(context.householdRecords.map((row) => row.id)).toEqual([5, 1]);
  expect(context.error).toBeFalsy();
});

test("deleting a household also refreshes quietly (no full-screen loader)", async () => {
  await mounted();
  api.deleteHouseholdRecord.mockResolvedValue(null);
  api.fetchHouseholdBootstrap.mockResolvedValueOnce(bootstrap([]));
  await act(async () => { await context.deleteHousehold(1); });
  expect(context.householdRecords).toEqual([]);
  expect(seen.loading).not.toContain(true);
});
