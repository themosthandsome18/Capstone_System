/**
 * Reports opened directly by URL: Apply and Reset must become usable once the
 * report is loaded, whichever report read lands first, and must be disabled
 * only while a report request is really in flight. Real provider, API mocked.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SanitationDataProvider } from "../context/SanitationDataContext";
import SanitaryReportAnalytics from "./SanitaryReportAnalytics";
import * as api from "../services/sanitationApi";
import fixture from "./establishmentReport.fixture.json";

jest.mock("../services/sanitationApi");
jest.mock("react-chartjs-2", () => ({ Bar: () => null, Doughnut: () => null }));

const TOKEN_KEY = "capstone_auth_token";
const report = (total) => ({ generatedAt: "2026-11-28T10:00:00Z", summary: { totalEstablishments: total }, byType: [], questionAnswers: [] });
function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
const apply = () => screen.getByRole("button", { name: /Apply|Applying/ });
const reset = () => screen.getByRole("button", { name: /Reset/ });
const total = () => screen.getByText("Total Establishments").closest("article, div").textContent;

let reportCalls;
beforeEach(() => {
  jest.resetAllMocks();
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session-A");
  reportCalls = [];
  api.fetchSanitationBootstrap.mockResolvedValue({ establishments: fixture.establishments, inspections: fixture.inspections,
    businessTypes: [], dashboardData: { summary: {} }, reportData: null });
  api.fetchHouseholdBootstrap.mockResolvedValue({ barangays: [{ name: "Polo" }], householdRecords: [], householdDashboardData: {} });
  api.fetchSanitationReports.mockImplementation((params) => {
    const call = deferred(); reportCalls.push({ params, ...call }); return call.promise;
  });
  api.fetchSanitationEstablishments.mockResolvedValue(fixture.establishments);
  api.fetchSanitationInspections.mockResolvedValue(fixture.inspections);
  api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
});
afterEach(() => window.localStorage.removeItem(TOKEN_KEY));

function directLoad(strict = false) {
  const tree = <SanitationDataProvider><SanitaryReportAnalytics /></SanitationDataProvider>;
  return render(strict ? <React.StrictMode>{tree}</React.StrictMode> : tree);
}
async function settle() { await act(async () => {}); await act(async () => {}); }

test.each([
  ["the page's own read lands first", (calls) => [calls[calls.length - 1], ...calls.slice(0, -1)]],
  ["the bootstrap preload lands first", (calls) => calls],
])("direct load: Apply and Reset become usable when %s", async (_label, order) => {
  directLoad();
  await settle();
  // The preload (from the bootstrap) and the page's initial read are both in flight.
  await waitFor(() => expect(reportCalls.length).toBeGreaterThanOrEqual(2));
  for (const call of order([...reportCalls])) {
    await act(async () => { call.resolve(report(3)); });
  }
  await settle();
  await waitFor(() => expect(apply()).toBeEnabled());
  expect(reset()).toBeEnabled();
  expect(total()).toContain("3");
});

test("direct load under StrictMode also ends with Apply and Reset usable", async () => {
  directLoad(true);
  await settle();
  await waitFor(() => expect(reportCalls.length).toBeGreaterThanOrEqual(2));
  for (const call of [...reportCalls]) await act(async () => { call.resolve(report(3)); });
  await settle();
  await waitFor(() => expect(apply()).toBeEnabled());
  expect(reset()).toBeEnabled();
});

test("Apply is disabled only while its request is in flight, then the applied figures show", async () => {
  directLoad();
  await settle();
  for (const call of [...reportCalls]) await act(async () => { call.resolve(report(3)); });
  await settle();
  await waitFor(() => expect(apply()).toBeEnabled());
  const before = reportCalls.length;
  fireEvent.change(screen.getByRole("combobox", { name: "Barangay" }), { target: { value: "Polo" } });
  await act(async () => { fireEvent.click(apply()); });
  expect(reportCalls.length).toBe(before + 1);
  expect(reportCalls[before].params).toEqual({ barangay: "Polo", include_questions: true });
  expect(apply()).toBeDisabled();
  expect(reset()).toBeDisabled();
  await act(async () => { reportCalls[before].resolve(report(1)); });
  await settle();
  expect(apply()).toBeEnabled();
  expect(reset()).toBeEnabled();
  expect(total()).toContain("1");
});

test("a failed Apply re-enables the buttons and shows the error", async () => {
  directLoad();
  await settle();
  for (const call of [...reportCalls]) await act(async () => { call.resolve(report(3)); });
  await settle();
  await waitFor(() => expect(apply()).toBeEnabled());
  const before = reportCalls.length;
  await act(async () => { fireEvent.click(apply()); });
  await act(async () => { reportCalls[before].reject(new Error("Synthetic report outage")); });
  await settle();
  expect(apply()).toBeEnabled();
  expect(screen.getByText("Synthetic report outage")).toBeInTheDocument();
});

test("Reset is disabled while its request is in flight and restores the default figures", async () => {
  directLoad();
  await settle();
  for (const call of [...reportCalls]) await act(async () => { call.resolve(report(3)); });
  await settle();
  await waitFor(() => expect(reset()).toBeEnabled());
  const before = reportCalls.length;
  await act(async () => { fireEvent.click(reset()); });
  expect(reportCalls[before].params).toEqual({ include_questions: true });
  expect(reset()).toBeDisabled();
  await act(async () => { reportCalls[before].resolve(report(5)); });
  await settle();
  expect(reset()).toBeEnabled();
  expect(total()).toContain("5");
});

test("reaching Reports after the preload (in-app navigation) is usable at once with no extra read", async () => {
  function Switch({ show }) { return show ? <SanitaryReportAnalytics /> : <p>dashboard</p>; }
  const view = render(<SanitationDataProvider><Switch show={false} /></SanitationDataProvider>);
  await settle();
  await waitFor(() => expect(reportCalls.length).toBe(1));
  await act(async () => { reportCalls[0].resolve(report(3)); });
  await settle();
  view.rerender(<SanitationDataProvider><Switch show /></SanitationDataProvider>);
  await settle();
  expect(apply()).toBeEnabled();
  expect(reset()).toBeEnabled();
  expect(reportCalls.length).toBe(1);
});

test("direct load: Apply is never clickable before the first report arrives", async () => {
  directLoad();
  const seen = [];
  const observe = () => {
    const button = document.querySelector("form.sanitary-report-filter-card button[type='submit']");
    seen.push(button ? (button.disabled ? "disabled" : "enabled") : "absent");
  };
  observe();
  await settle(); observe();
  await waitFor(() => expect(reportCalls.length).toBeGreaterThanOrEqual(2));
  observe();
  expect(seen).not.toContain("enabled");
  for (const call of [...reportCalls]) await act(async () => { call.resolve(report(3)); });
  await settle();
  await waitFor(() => expect(apply()).toBeEnabled());
});

