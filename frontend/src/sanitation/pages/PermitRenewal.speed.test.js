/**
 * Filing and ticking stay on the page: no full reload, no loader, the detail window and the
 * filters stay put. Ticks are saved one at a time and never silently lost or faked.
 *
 * The real data provider and page are used; only the server is faked. `Shell` does what the
 * app shell does: it replaces the whole page while the provider says it is loading.
 */
import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import PermitRenewal from "./PermitRenewal";
import { SanitationDataProvider, useSanitationData } from "../context/SanitationDataContext";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");

const ITEMS = ["Barangay Clearance", "Health Certificate", "Water Test"];
const WATER = {
  id: 8, name: "Water Refilling Station",
  requirements: ITEMS.map((requirement_name, index) => ({ id: index + 1, requirement_name, permit_size: "sp" })),
};
const SHOP = {
  id: 702, business_name: "Synthetic Trading", business_type: WATER.id, business_type_name: WATER.name,
  permit_size: "sp", permit_number: "SP-2099-1", permit_expiry_date: "2099-06-15",
};
// Has no renewal yet, so it is offered in the New Renewal form.
const FRESH = { ...SHOP, id: 703, business_name: "Fresh Trading", permit_number: "SP-2099-3" };
const renewal = (extra = {}) => ({
  id: 1, renewal_id: "RNW-SYN-1", establishment: SHOP.id, establishment_name: SHOP.business_name,
  owner_name: "Synthetic Owner", business_type_id: WATER.id, business_type_name: WATER.name,
  establishment_business_type: WATER.id, permit_size: "sp", permit_type: "Sanitary Permit",
  permit_number: "SP-2099-1", barangay: "Daungan", expiration_date: "2099-06-15",
  stage: "application_filed", stage_label: "Application Filed", progress: 33,
  submitted_requirements: [], remarks: "", released_at: null, ...extra,
});

let server;
let context;
let loaderShows;
let overlayShows;

const deferred = () => {
  let resolve, reject;
  const promise = new Promise((ok, no) => { resolve = ok; reject = no; });
  return { promise, resolve, reject };
};
const hang = () => new Promise(() => {});
const listPayload = () => ({
  rows: server.rows.map((row) => ({ ...row })),
  summary: { totalRenewals: server.rows.length },
  stageCounts: [{ stage: "application_filed", label: "Application Filed",
    count: server.rows.filter((row) => row.stage === "application_filed").length }],
  barangays: ["Daungan"],
});
const bootstrap = () => ({
  businessTypes: [WATER], establishments: [{ ...server.shop }, { ...FRESH }], inspections: [],
  dashboardData: {}, renewalData: null,
});

beforeEach(() => {
  server = { rows: [renewal()], shop: { ...SHOP }, patches: [] };
  loaderShows = 0;
  overlayShows = 0;
  api.fetchSanitationBootstrap.mockImplementation(async () => bootstrap());
  api.fetchSanitationRenewals.mockImplementation(async () => listPayload());
  api.fetchSanitationEstablishments.mockImplementation(async () => [{ ...server.shop }]);
  api.fetchSanitationReports.mockResolvedValue({});
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [], householdRecords: [], householdDashboardData: {} });
  // Every save waits for the test to answer it.
  api.updateSanitationRenewal.mockImplementation((id, payload) => {
    const call = deferred();
    server.patches.push({
      id, payload,
      ok: (extra = {}) => act(async () => {
        const row = server.rows.find((item) => item.id === id);
        const { action, ...changes } = payload;
        Object.assign(row, changes, extra);
        call.resolve({ ...row });
      }),
      fail: (message) => act(async () => { call.reject(new Error(message)); }),
    });
    return call.promise;
  });
});

function Shell() {
  context = useSanitationData();
  if (context.loading) { loaderShows += 1; return <p>FULL SCREEN LOADER</p>; }
  if (context.actionLoading) overlayShows += 1;
  return <PermitRenewal />;
}

async function open() {
  render(<SanitationDataProvider><Shell /></SanitationDataProvider>);
  if (server.rows[0].stage === "released") fireEvent.click(await screen.findByRole("button", { name: "History (1)" }));
  await screen.findByText("RNW-SYN-1");
  loaderShows = 0;
  api.fetchSanitationBootstrap.mockClear();
  api.fetchSanitationRenewals.mockClear();
  api.fetchSanitationReports.mockClear();
}
const noBlocking = () => {
  expect(loaderShows).toBe(0);
  expect(overlayShows).toBe(0);
  expect(document.querySelector(".loading-overlay")).toBeNull();
};
const table = () => within(screen.getByRole("table"));
const modal = () => document.querySelector(".renewal-form-modal");
const detail = () => document.querySelector(".renewal-detail-modal");
const item = (name) => within(detail()).getByText(name).closest(".renewal-req-item");
const box = (name) => within(item(name)).getByRole("checkbox");
const tick = (name) => fireEvent.click(box(name));
const badge = () => detail().querySelector(".renewal-req-progress-badge").textContent;

function startFiling(remarks = "Typed remarks") {
  fireEvent.click(screen.getByRole("button", { name: /New Renewal/ }));
  fireEvent.change(within(modal()).getByLabelText("Establishment"), { target: { value: String(FRESH.id) } });
  fireEvent.change(within(modal()).getByLabelText("Remarks"), { target: { value: remarks } });
}
const submit = () => act(async () => { fireEvent.submit(modal()); });
const created = () => renewal({ id: 2, renewal_id: "RNW-SYN-2", expiration_date: "2099-07-01",
  establishment: FRESH.id, establishment_name: FRESH.business_name });
const serverAccepts = () => api.createSanitationRenewal.mockImplementation(async () => {
  server.rows.push(created());
  return created();
});

async function openDetail() {
  await open();
  fireEvent.click(screen.getByTitle("View Full Details"));
}

describe("filing a renewal", () => {
  test("shows the new row at once, closes the form and says so, while the refresh is still running", async () => {
    await open();
    serverAccepts();
    api.fetchSanitationBootstrap.mockImplementation(hang);
    api.fetchSanitationRenewals.mockImplementation(hang);
    startFiling();
    await submit();
    expect(table().getByText("RNW-SYN-2")).toBeTruthy();
    expect(table().getByText("RNW-SYN-1")).toBeTruthy();
    expect(modal()).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Renewal RNW-SYN-2 filed.");
    noBlocking();
  });

  test("then refreshes bootstrap, renewals and reports quietly", async () => {
    await open();
    serverAccepts();
    startFiling();
    await submit();
    await waitFor(() => expect(screen.getByText("Total Renewals").parentElement.textContent).toBe("Total Renewals2"));
    expect(api.fetchSanitationBootstrap).toHaveBeenCalledTimes(1);
    expect(api.fetchSanitationRenewals).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(api.fetchSanitationReports).toHaveBeenCalled());
    noBlocking();
  });

  test("keeps the saved row and says quietly when the list cannot be refreshed", async () => {
    await open();
    serverAccepts();
    api.fetchSanitationRenewals.mockRejectedValue(new Error("Synthetic list failure"));
    startFiling();
    await submit();
    expect(await screen.findByText("Couldn't refresh the list.")).toBeTruthy();
    expect(table().getByText("RNW-SYN-2")).toBeTruthy();
    expect(modal()).toBeNull();
  });

  test("a refused filing keeps the form, the typed data and the server's message", async () => {
    await open();
    const call = deferred();
    api.createSanitationRenewal.mockReturnValue(call.promise);
    startFiling("Keep these words");
    await submit();
    noBlocking();
    await act(async () => { call.reject(new Error("Synthetic server refusal")); });
    expect(within(modal()).getByText("Synthetic server refusal")).toBeTruthy();
    expect(within(modal()).getByLabelText("Remarks").value).toBe("Keep these words");
    expect(within(modal()).getByLabelText("Establishment").value).toBe(String(FRESH.id));
    expect(within(modal()).getByRole("button", { name: "File Renewal" }).disabled).toBe(false);
    expect(table().queryByText("RNW-SYN-2")).toBeNull();
  });

  test("a double submit files once", async () => {
    await open();
    api.createSanitationRenewal.mockImplementation(hang);
    startFiling();
    await submit();
    await submit();
    expect(api.createSanitationRenewal).toHaveBeenCalledTimes(1);
    expect(within(modal()).getByRole("button", { name: "Filing…" }).disabled).toBe(true);
    noBlocking();
  });

  test("a bootstrap that carries no renewals never clears the list", async () => {
    await open();
    api.fetchSanitationRenewals.mockImplementation(hang);
    await act(async () => { await context.reload({ background: true, includeHouseholds: false }); });
    expect(table().getByText("RNW-SYN-1")).toBeTruthy();
    expect(screen.queryByText("No renewal records found.")).toBeNull();
    // ...and the kept list is brought up to date quietly.
    expect(api.fetchSanitationRenewals).toHaveBeenCalledTimes(1);
  });
});

describe("ticking a requirement", () => {
  test("shows at once with Saving… on that item, without reloading or closing anything", async () => {
    await openDetail();
    tick("Health Certificate");
    expect(box("Health Certificate").checked).toBe(true);
    expect(within(item("Health Certificate")).getByText("Saving…")).toBeTruthy();
    expect(within(item("Water Test")).queryByText("Saving…")).toBeNull();
    expect(badge()).toBe("0 of 3 submitted");
    await server.patches[0].ok();
    expect(within(item("Health Certificate")).queryByText("Saving…")).toBeNull();
    expect(box("Health Certificate").checked).toBe(true);
    expect(badge()).toBe("1 of 3 submitted");
    expect(server.patches[0].payload).toEqual({ submitted_requirements: ["Health Certificate"] });
    expect(api.fetchSanitationBootstrap).not.toHaveBeenCalled();
    expect(api.fetchSanitationReports).not.toHaveBeenCalled();
    noBlocking();
  });

  test("keeps the search and filters", async () => {
    await open();
    fireEvent.change(screen.getByPlaceholderText(/Search by ID/), { target: { value: "synthetic" } });
    fireEvent.change(screen.getByDisplayValue("All barangays"), { target: { value: "Daungan" } });
    fireEvent.click(screen.getByTitle("View Full Details"));
    tick("Water Test");
    await server.patches[0].ok();
    expect(detail()).toBeTruthy();
    expect(screen.getByPlaceholderText(/Search by ID/).value).toBe("synthetic");
    expect(screen.getByDisplayValue("Daungan")).toBeTruthy();
    noBlocking();
  });

  test("several quick ticks are saved one at a time, in order", async () => {
    await openDetail();
    tick("Water Test");
    tick("Barangay Clearance");
    tick("Water Test");
    expect(server.patches).toHaveLength(1);
    expect([box("Water Test").checked, box("Barangay Clearance").checked]).toEqual([false, true]);
    await server.patches[0].ok();
    expect(server.patches).toHaveLength(2);
    expect(within(item("Water Test")).getByText("Saving…")).toBeTruthy();
    await server.patches[1].ok();
    await server.patches[2].ok();
    expect(server.patches.map((patch) => patch.payload.submitted_requirements)).toEqual([
      ["Water Test"], ["Water Test", "Barangay Clearance"], ["Barangay Clearance"],
    ]);
    expect(within(detail()).queryByText("Saving…")).toBeNull();
    expect([box("Water Test").checked, box("Barangay Clearance").checked]).toEqual([false, true]);
    // One quiet list refresh once the queue is empty.
    expect(api.fetchSanitationRenewals).toHaveBeenCalledTimes(1);
  });

  test("a failed save goes back to the last confirmed state and says so; later ticks still save", async () => {
    await openDetail();
    tick("Barangay Clearance");
    tick("Health Certificate");
    tick("Water Test");
    await server.patches[0].ok();
    await server.patches[1].fail("Synthetic save failure");
    expect(box("Health Certificate").checked).toBe(false);
    expect(box("Barangay Clearance").checked).toBe(true);
    const alert = within(detail()).getByRole("alert").textContent;
    expect(alert).toContain("Health Certificate");
    expect(alert).toContain("Synthetic save failure");
    expect(server.patches[2].payload.submitted_requirements).toEqual(["Barangay Clearance", "Water Test"]);
    await server.patches[2].ok();
    expect(ITEMS.map((name) => box(name).checked)).toEqual([true, false, true]);
    expect(within(detail()).getByRole("alert")).toBeTruthy();
    noBlocking();
  });

  test("a failure is still shown when the detail window has been closed", async () => {
    await openDetail();
    tick("Water Test");
    fireEvent.click(within(detail()).getByRole("button", { name: "Close" }));
    await server.patches[0].fail("Synthetic late failure");
    expect(screen.getByRole("alert").textContent).toContain("Synthetic late failure");
  });

  test("a saved tick stays when the list cannot be refreshed", async () => {
    await openDetail();
    api.fetchSanitationRenewals.mockRejectedValue(new Error("Synthetic list failure"));
    tick("Water Test");
    await server.patches[0].ok();
    expect(await screen.findByText("Couldn't refresh the list.")).toBeTruthy();
    expect(box("Water Test").checked).toBe(true);
    expect(within(detail()).queryByRole("alert")).toBeNull();
  });

  test("the server's answer is the truth, and the pipeline counts follow it", async () => {
    await openDetail();
    tick("Water Test");
    await server.patches[0].ok({ submitted_requirements: ["Water Test", "Barangay Clearance"],
      stage: "requirements_review", stage_label: "Requirements Review", progress: 50 });
    expect(box("Barangay Clearance").checked).toBe(true);
    expect(table().getByText("50%")).toBeTruthy();
    await waitFor(() => expect(document.querySelector(".renewal-stage-tile strong").textContent).toBe("0"));
  });

  test("an older list read arriving late cannot undo a saved tick", async () => {
    await openDetail();
    const old = deferred();
    const before = listPayload();
    api.fetchSanitationRenewals.mockReturnValueOnce(old.promise);
    act(() => { context.refreshRenewalData().catch(() => {}); });
    tick("Water Test");
    api.fetchSanitationRenewals.mockImplementation(hang);
    await server.patches[0].ok();
    await act(async () => { old.resolve(before); });
    fireEvent.click(within(detail()).getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByTitle("View Full Details"));
    expect(box("Water Test").checked).toBe(true);
  });

  const release = () => fireEvent.click(within(detail()).getByRole("button", { name: "Mark as Released" }));

  test("a release clicked during a save is sent after the ticks", async () => {
    await openDetail();
    tick("Water Test");
    tick("Health Certificate");
    await act(async () => { release(); });
    expect(server.patches).toHaveLength(1);
    await server.patches[0].ok();
    expect(server.patches).toHaveLength(2);
    await server.patches[1].ok();
    expect(server.patches.map((patch) => patch.payload.action || "tick")).toEqual(["tick", "tick", "mark_released"]);
    noBlocking();
  });

  test("a release is not sent when a tick before it was refused", async () => {
    await openDetail();
    tick("Water Test");
    await act(async () => { release(); });
    await server.patches[0].fail("Synthetic save failure");
    expect(server.patches).toHaveLength(1);
    expect(within(detail()).getByText("A checklist change could not be saved, so the stage was not changed.")).toBeTruthy();
    expect(within(detail()).getByRole("button", { name: "Mark as Released" }).disabled).toBe(false);
  });
});

describe("stage actions", () => {
  test("releasing keeps the window open and shows the renewed permit, with no loader", async () => {
    await openDetail();
    fireEvent.click(within(detail()).getByRole("button", { name: "Mark as Released" }));
    server.shop.permit_expiry_date = "2100-06-15";
    await server.patches[0].ok({ stage: "released", stage_label: "Released", progress: 100, released_at: "2099-01-05" });
    await waitFor(() => expect(detail().textContent).toContain("Current permit valid untilJun 15, 2100"));
    expect(detail().textContent).toContain("Released onJan 05, 2099");
    noBlocking();
  });

  test("advancing from the table does not open the details", async () => {
    await open();
    fireEvent.click(table().getByTitle(/^Proceed to/));
    await server.patches[0].ok({ stage: "requirements_review", stage_label: "Requirements Review", progress: 50 });
    expect(table().getByText("50%")).toBeTruthy();
    expect(detail()).toBeNull();
    noBlocking();
  });
});

test("the audit log of a released renewal cannot be typed in", async () => {
  server.rows = [renewal({ stage: "released", stage_label: "Released", released_at: "2099-01-05", remarks: "Recorded" })];
  await openDetail();
  expect(within(detail()).getByLabelText("Remarks & Audit Log").readOnly).toBe(true);
});
