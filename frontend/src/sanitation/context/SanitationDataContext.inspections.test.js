import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";
jest.mock("../services/sanitationApi");
let context;
function Probe() { context = useSanitationData(); return null; }
beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationBootstrap.mockResolvedValue({ establishments: [{ id: 1 }], inspections: [] });
  api.fetchHouseholdBootstrap.mockResolvedValue({});
  api.fetchSanitationReports.mockResolvedValue({});
});
test.each(["create", "update"])("inspection %s refresh keeps mounted forms and saved provenance", async operation => {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  const saved = { id: 4, base_inspection_id: 2, expected_requirement_catalogue: { version: 1 } };
  const mutation = operation === "create" ? api.createSanitationInspection : api.updateSanitationInspection;
  mutation.mockResolvedValue(saved);
  let finish;
  api.fetchSanitationBootstrap.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  let pending;
  await act(async () => { pending = operation === "create" ? context.createInspection({}) : context.updateInspection(4, {}); });
  expect(context.loading).toBe(false);
  await act(async () => { finish({ inspections: [saved] }); expect(await pending).toEqual(saved); });
  expect(context.actionLoading).toBe(false);
  expect(context.inspections).toEqual([saved]);
});
test("post-save refresh error returns the saved inspection rather than risking another create", async () => {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  api.createSanitationInspection.mockResolvedValue({ id: 4 });
  api.fetchSanitationBootstrap.mockRejectedValue(new Error("Synthetic outage"));
  await act(async () => { expect(await context.createInspection({})).toEqual({ id: 4 }); });
  expect(context.error).toContain("Inspection saved");
});
