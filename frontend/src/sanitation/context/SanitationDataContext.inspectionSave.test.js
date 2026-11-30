/**
 * Groupmate finding #3: an inspection save must not wait for the full post-save reload.
 * The "Please wait..." overlay (actionLoading) covers only the save request; the saved
 * inspection is shown at once; the full reload runs quietly afterwards under the existing
 * ticket rules, so an older response never overwrites newer data.
 */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");
let context;
function Probe() { context = useSanitationData(); return null; }

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationBootstrap.mockResolvedValue({ establishments: [{ id: 1 }], inspections: [{ id: 2 }] });
  api.fetchHouseholdBootstrap.mockResolvedValue({});
  api.fetchSanitationReports.mockResolvedValue({});
});

async function mounted() {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
}

test.each(["create", "update"])("%s resolves without waiting for the reload; overlay off; saved row shown at once", async (operation) => {
  await mounted();
  const saved = { id: operation === "create" ? 7 : 2, is_draft: false, status_after_inspection: "for_completion" };
  (operation === "create" ? api.createSanitationInspection : api.updateSanitationInspection).mockResolvedValue(saved);
  const reload = deferred();
  api.fetchSanitationBootstrap.mockImplementationOnce(() => reload.promise);

  let result;
  await act(async () => {
    result = await (operation === "create" ? context.createInspection({}) : context.updateInspection(2, {}));
  });
  // Resolved while the reload is still pending.
  expect(result).toEqual(saved);
  expect(context.actionLoading).toBe(false);
  expect(context.inspections.find((row) => row.id === saved.id)).toEqual(saved);
  expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(2); // mount + one quiet reload

  await act(async () => { reload.resolve({ establishments: [{ id: 1, compliance_status: "for_completion" }], inspections: [saved, { id: 2 }] }); });
  await waitFor(() => expect(context.establishments).toEqual([{ id: 1, compliance_status: "for_completion" }]));
  expect(context.loading).toBe(false);
});

test("the overlay stays on while the save request itself is in flight", async () => {
  await mounted();
  const save = deferred();
  api.updateSanitationInspection.mockImplementationOnce(() => save.promise);
  let pending;
  act(() => { pending = context.updateInspection(2, {}); });
  await waitFor(() => expect(context.actionLoading).toBe(true));
  await act(async () => { save.resolve({ id: 2 }); await pending; });
  expect(context.actionLoading).toBe(false);
});

test("refresh: false saves without starting a reload", async () => {
  await mounted();
  api.createSanitationInspection.mockResolvedValue({ id: 9, is_draft: true });
  await act(async () => { await context.createInspection({}, { refresh: false }); });
  expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(1); // mount only
  expect(context.inspections.map((row) => row.id)).toEqual([9, 2]);
});

test("an older reload that finishes last never overwrites a newer save's reload", async () => {
  await mounted();
  const older = deferred();
  const newer = deferred();
  api.createSanitationInspection.mockResolvedValue({ id: 9 });
  api.updateSanitationInspection.mockResolvedValue({ id: 9, is_draft: false });
  api.fetchSanitationBootstrap.mockImplementationOnce(() => older.promise).mockImplementationOnce(() => newer.promise);
  await act(async () => { await context.createInspection({}); });
  await act(async () => { await context.updateInspection(9, {}); });
  await act(async () => { newer.resolve({ establishments: [{ id: 1, compliance_status: "good_standing" }], inspections: [{ id: 9, is_draft: false }] }); });
  await act(async () => { older.resolve({ establishments: [{ id: 1, compliance_status: "STALE" }], inspections: [{ id: 9, is_draft: true }] }); });
  expect(context.establishments).toEqual([{ id: 1, compliance_status: "good_standing" }]);
  expect(context.inspections).toEqual([{ id: 9, is_draft: false }]);
});

test("a failed save keeps the overlay off afterwards and starts no reload", async () => {
  await mounted();
  api.updateSanitationInspection.mockRejectedValue(Object.assign(new Error("Conflict"), { status: 409 }));
  await act(async () => { await expect(context.updateInspection(2, {})).rejects.toThrow("Conflict"); });
  expect(context.actionLoading).toBe(false);
  expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(1);
  expect(context.inspections).toEqual([{ id: 2 }]);
});

test("refreshAfterInspectionSave starts one quiet reload", async () => {
  await mounted();
  await act(async () => { context.refreshAfterInspectionSave(); });
  await waitFor(() => expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(2));
  expect(context.loading).toBe(false);
  expect(context.actionLoading).toBe(false);
});
