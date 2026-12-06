/** An inspection photo travels beside the same inspection; without one nothing changes. */
import React from "react";
import { act, render, waitFor } from "@testing-library/react";
import { SanitationDataProvider, useSanitationData } from "./SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");
let context;
function Probe() { context = useSanitationData(); return null; }

beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationBootstrap.mockResolvedValue({ establishments: [], inspections: [] });
  api.fetchHouseholdBootstrap.mockResolvedValue({});
  api.fetchSanitationReports.mockResolvedValue({});
  api.createSanitationInspection.mockResolvedValue({ id: 9, is_draft: true });
});

async function create(...args) {
  render(<SanitationDataProvider><Probe /></SanitationDataProvider>);
  await waitFor(() => expect(context.loading).toBe(false));
  await act(async () => { await context.createInspection(...args); });
  return api.createSanitationInspection.mock.calls[0];
}

test("a chosen photo reaches the request", async () => {
  const photo = new File(["x"], "visit.jpg", { type: "image/jpeg" });
  expect(await create({ establishment: 1 }, { refresh: false, photo })).toEqual([{ establishment: 1 }, photo]);
});

test("without a photo the request is made exactly as before", async () => {
  expect(await create({ establishment: 1 }, { refresh: false })).toEqual([{ establishment: 1 }]);
});
