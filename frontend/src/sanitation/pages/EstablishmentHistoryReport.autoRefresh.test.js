/**
 * Cleanup #2E Phase B2: the Individual Establishment Report follows the
 * background-refreshed establishment/inspection lists (list endpoints only)
 * and refreshes its own renewals as a participant, while keeping the selected
 * inspection, the open tab and any print snapshot. Synthetic data only.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import EstablishmentHistoryReport from "./EstablishmentHistoryReport";
import * as api from "../services/sanitationApi";
import fixture from "./establishmentReport.fixture.json";

jest.mock("../services/sanitationApi");

const TOKEN_KEY = "capstone_auth_token";
const select = (id) => fireEvent.change(screen.getByLabelText("Select establishment"), { target: { value: id } });
const ready = () => waitFor(() => expect(screen.getByRole("button", { name: "Reload report data" })).toBeEnabled());
const selected = () => document.querySelector(".ehr-screen-inspection .ehr-inspection");
const printPortal = () => document.querySelector("body > .establishment-history-print");
const NEW_INSPECTION = { id: 99, establishment: 1, is_draft: false, inspection_date: "2026-06-01",
  finalized_at: "2026-06-01T02:00:00.000001Z", status_after_inspection: "violation",
  status_after_inspection_label: "Non-Compliant", findings: "MOBILE FINALIZED SENTINEL", checklist_items: [] };

let sources;
let participants;
let live;
function Harness(props) {
  return <EstablishmentHistoryReport liveLists={live} registerBackgroundParticipant={(fn) => {
    participants.add(fn);
    return () => participants.delete(fn);
  }} {...props} />;
}
function publishLists({ establishments = live.establishments, inspections = live.inspections, source = "list", at = Date.now() + 1000 } = {}) {
  sources = { establishments: { source, at }, inspections: { source, at } };
  live = { ...live, establishments, inspections };
}
async function runParticipants(options = {}) {
  const results = [];
  await act(async () => {
    for (const fn of [...participants]) results.push(await fn({ signal: options.signal, isCurrent: options.isCurrent || (() => true) }));
  });
  return results;
}

beforeEach(() => {
  jest.resetAllMocks();
  window.print = jest.fn();
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  api.fetchSanitationEstablishments.mockResolvedValue(fixture.establishments);
  api.fetchSanitationInspections.mockResolvedValue(fixture.inspections);
  api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
  participants = new Set();
  sources = { establishments: { source: "bootstrap", at: 1 }, inspections: { source: "bootstrap", at: 1 } };
  live = { establishments: fixture.establishments, inspections: fixture.inspections, getCoreListSource: (key) => sources[key] };
});
afterEach(() => window.localStorage.removeItem(TOKEN_KEY));

async function mountAndOpen() {
  const view = render(<Harness />);
  await ready();
  select("1");
  fireEvent.click(screen.getByRole("button", { name: "Older inspection" }));
  fireEvent.click(screen.getByRole("tab", { name: "Checklist" }));
  expect(selected()).toHaveAttribute("aria-label", "Inspection 11");
  return view;
}

describe("following the refreshed lists", () => {
  test("newer list-endpoint lists update the report and keep the selected inspection and tab", async () => {
    const view = await mountAndOpen();
    publishLists({ inspections: [...fixture.inspections, NEW_INSPECTION] });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(screen.getByText("Inspection 3 of 5")).toBeInTheDocument();
    expect(selected()).toHaveAttribute("aria-label", "Inspection 11");
    expect(screen.getByRole("tab", { name: "Checklist" })).toHaveAttribute("aria-selected", "true");
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("MOBILE FINALIZED SENTINEL");
    expect(api.fetchSanitationInspections).toHaveBeenCalledTimes(1);
  });

  test.each(["bootstrap", "local", "none"])("lists whose current value came from %s are never adopted", async (source) => {
    const view = await mountAndOpen();
    publishLists({ inspections: [...fixture.inspections, NEW_INSPECTION], source });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(document.querySelector(".ehr-all-inspections-print")).not.toHaveTextContent("MOBILE FINALIZED SENTINEL");
  });

  test("lists older than the report's own retrieval are never adopted", async () => {
    const view = await mountAndOpen();
    publishLists({ inspections: [...fixture.inspections, NEW_INSPECTION], at: 5 });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(document.querySelector(".ehr-all-inspections-print")).not.toHaveTextContent("MOBILE FINALIZED SENTINEL");
  });

  test("lists failing the strict checks keep the last good report without an error", async () => {
    const view = await mountAndOpen();
    publishLists({ inspections: [{ id: 1, establishment: 1, is_draft: false, inspection_date: "2026-03-01" }] });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(screen.queryByRole("alert")).toBeNull();
    expect(selected()).toHaveAttribute("aria-label", "Inspection 11");
    expect(screen.getByText("Inspection 3 of 4")).toBeInTheDocument();
  });

  test("a removed selected inspection is announced, never silently replaced", async () => {
    const view = await mountAndOpen();
    publishLists({ inspections: fixture.inspections.filter((row) => row.id !== 11) });
    view.rerender(<Harness />);
    await waitFor(() => expect(screen.getByRole("status", { name: "Inspection selection update" })).toHaveTextContent(/no longer available/));
  });

  test("the retrieval time shown is the older of the lists and renewals", async () => {
    const view = await mountAndOpen();
    const before = document.querySelector(".ehr-metadata").textContent;
    publishLists({ inspections: [...fixture.inspections, NEW_INSPECTION] });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(document.querySelector(".ehr-metadata").textContent).toBe(before);
  });
});

describe("renewals participant", () => {
  test("is registered only while an establishment is selected", async () => {
    render(<Harness />);
    await ready();
    expect(participants.size).toBe(0);
    select("1");
    expect(participants.size).toBe(1);
    select("");
    expect(participants.size).toBe(0);
  });

  test("refreshes renewals with the batch signal and keeps the selection and tab", async () => {
    await mountAndOpen();
    api.fetchSanitationRenewals.mockResolvedValue({ rows: [...fixture.renewals.rows,
      { ...fixture.renewals.rows[0], id: 777, renewal_id: "RNW-NEW-SENTINEL", establishment: 1, created_at: "2026-07-01T00:00:00Z" }] });
    const controller = new AbortController();
    const [result] = await runParticipants({ signal: controller.signal });
    expect(result.status).toBe("published");
    expect(api.fetchSanitationRenewals).toHaveBeenLastCalledWith({ signal: controller.signal });
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("RNW-NEW-SENTINEL");
    expect(selected()).toHaveAttribute("aria-label", "Inspection 11");
    expect(screen.getByRole("tab", { name: "Checklist" })).toHaveAttribute("aria-selected", "true");
  });

  test("a failure or malformed answer keeps the last good renewals without an error", async () => {
    await mountAndOpen();
    api.fetchSanitationRenewals.mockRejectedValueOnce(new Error("Synthetic renewal outage"));
    let [result] = await runParticipants();
    expect(result.status).toBe("failed");
    api.fetchSanitationRenewals.mockResolvedValueOnce({ rows: fixture.renewals.rows, next: "/page2" });
    [result] = await runParticipants();
    expect(result.status).toBe("failed");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("RNW-A-FIRST");
  });

  test("a response for an older load, a cancelled batch or another session is discarded", async () => {
    await mountAndOpen();
    const sentinel = { rows: [{ ...fixture.renewals.rows[0], id: 778, renewal_id: "RNW-DISCARDED", establishment: 1 }] };
    api.fetchSanitationRenewals.mockResolvedValue(sentinel);
    let [result] = await runParticipants({ isCurrent: () => false });
    expect(result.status).toBe("cancelled");
    let release;
    api.fetchSanitationRenewals.mockImplementationOnce(() => new Promise((resolve) => { release = resolve; }));
    const fn = [...participants][0];
    let pending;
    act(() => { pending = fn({ isCurrent: () => true }); });
    window.localStorage.setItem(TOKEN_KEY, "synthetic-session-B");
    await act(async () => { release(sentinel); result = await pending; });
    expect(result.status).toBe("cancelled");
    window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
    api.fetchSanitationRenewals.mockImplementationOnce(() => new Promise((resolve) => { release = resolve; }));
    act(() => { pending = fn({ isCurrent: () => true }); });
    api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
    fireEvent.click(screen.getByRole("button", { name: "Reload report data" }));
    await ready();
    await act(async () => { release(sentinel); result = await pending; });
    expect(result.status).toBe("cancelled");
    expect(document.querySelector(".ehr-all-inspections-print")).not.toHaveTextContent("RNW-DISCARDED");
  });
});

describe("print hold", () => {
  async function printWithPendingUpdate() {
    const view = await mountAndOpen();
    fireEvent.click(screen.getByRole("button", { name: "Print selected establishment" }));
    const snapshot = printPortal().innerHTML;
    publishLists({ inspections: [...fixture.inspections, NEW_INSPECTION] });
    view.rerender(<Harness />);
    await act(async () => {});
    return { view, snapshot };
  }

  test("an open print snapshot and the screen do not change while printing; participants wait", async () => {
    const { snapshot } = await printWithPendingUpdate();
    expect(printPortal().innerHTML).toBe(snapshot);
    expect(printPortal()).not.toHaveTextContent("MOBILE FINALIZED SENTINEL");
    expect(document.querySelector(".ehr-all-inspections-print")).not.toHaveTextContent("MOBILE FINALIZED SENTINEL");
    const calls = api.fetchSanitationRenewals.mock.calls.length;
    const [result] = await runParticipants();
    expect(result.status).toBe("skipped");
    expect(api.fetchSanitationRenewals).toHaveBeenCalledTimes(calls);
  });

  test("release by afterprint resumes updates", async () => {
    await printWithPendingUpdate();
    act(() => { window.dispatchEvent(new Event("afterprint")); });
    await act(async () => {});
    expect(printPortal()).toBeNull();
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("MOBILE FINALIZED SENTINEL");
    expect(selected()).toHaveAttribute("aria-label", "Inspection 11");
    const [result] = await runParticipants();
    expect(result.status).toBe("published");
  });

  test("release by Reload resumes updates", async () => {
    const { view } = await printWithPendingUpdate();
    fireEvent.click(screen.getByRole("button", { name: "Reload report data" }));
    await ready();
    expect(printPortal()).toBeNull();
    publishLists({ inspections: [...fixture.inspections, { ...NEW_INSPECTION, id: 100, findings: "AFTER RELOAD SENTINEL" }], at: Date.now() + 5000 });
    view.rerender(<Harness />);
    await act(async () => {});
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("AFTER RELOAD SENTINEL");
    const [result] = await runParticipants();
    expect(result.status).toBe("published");
  });

  test("release by changing the selected establishment resumes updates", async () => {
    await printWithPendingUpdate();
    select("2");
    await act(async () => {});
    expect(printPortal()).toBeNull();
    select("1");
    await act(async () => {});
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("MOBILE FINALIZED SENTINEL");
    const [result] = await runParticipants();
    expect(result.status).toBe("published");
  });

  test("release by leaving the page: a new visit is never held", async () => {
    const { view } = await printWithPendingUpdate();
    view.unmount();
    expect(printPortal()).toBeNull();
    expect(participants.size).toBe(0);
    render(<Harness />);
    await ready();
    select("1");
    // The new visit shows the refreshed lists and is not held.
    expect(document.querySelector(".ehr-all-inspections-print")).toHaveTextContent("MOBILE FINALIZED SENTINEL");
    const [result] = await runParticipants();
    expect(result.status).toBe("published");
  });
});
