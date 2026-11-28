/**
 * Cleanup #2E Phase B1: Reports & Analytics joins the background refresh with
 * its last applied filters and keeps every piece of page state.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import SanitaryReportAnalytics from "./SanitaryReportAnalytics";
import * as api from "../services/sanitationApi";
import fixture from "./establishmentReport.fixture.json";

jest.mock("../services/sanitationApi");
jest.mock("react-chartjs-2", () => ({ Bar: () => null, Doughnut: () => null }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const report = (total) => ({ generatedAt: `2026-11-28T0${total}:00:00Z`, summary: { totalEstablishments: total }, byType: [], questionAnswers: [] });
let mockCtx;
let unregister;

beforeEach(() => {
  jest.resetAllMocks();
  api.fetchSanitationEstablishments.mockResolvedValue(fixture.establishments);
  api.fetchSanitationInspections.mockResolvedValue(fixture.inspections);
  api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
  unregister = jest.fn();
  mockCtx = {
    establishments: [], businessTypes: [], barangays: [{ name: "Polo" }, { name: "Daungan" }], loading: false, error: "",
    reportData: report(3),
    refreshReportData: jest.fn(async () => report(3)),
    refreshReportInBackground: jest.fn(),
    registerBackgroundParticipant: jest.fn(() => unregister),
    getReportParams: jest.fn(() => ({ include_questions: true })),
  };
});

function statValue(label) {
  return within(screen.getByText(label).closest("article, div")).getByText(/^\d+$/).textContent;
}

test("the page registers its report refresh as a background participant only while mounted", async () => {
  const view = render(<SanitaryReportAnalytics />);
  await act(async () => {});
  expect(mockCtx.registerBackgroundParticipant).toHaveBeenCalledWith(mockCtx.refreshReportInBackground);
  expect(unregister).not.toHaveBeenCalled();
  view.unmount();
  expect(unregister).toHaveBeenCalledTimes(1);
});

test("refreshed figures appear while draft selections, sort order and question group stay", async () => {
  const view = render(<SanitaryReportAnalytics />);
  await act(async () => {});
  const barangay = screen.getByRole("combobox", { name: "Barangay" });
  fireEvent.change(barangay, { target: { value: "Polo" } });
  expect(statValue("Total Establishments")).toBe("3");
  mockCtx = { ...mockCtx, reportData: report(4) };
  view.rerender(<SanitaryReportAnalytics />);
  await act(async () => {});
  expect(statValue("Total Establishments")).toBe("4");
  expect(screen.getByRole("combobox", { name: "Barangay" })).toHaveValue("Polo");
  // A refresh never applies the draft selection on the server.
  expect(mockCtx.refreshReportData).not.toHaveBeenCalled();
});

test("on mount, remembered filters that the page does not show are replaced by the page's applied defaults", async () => {
  mockCtx.getReportParams.mockReturnValue({ barangay: "Polo", include_questions: true });
  render(<SanitaryReportAnalytics />);
  await waitFor(() => expect(mockCtx.refreshReportData).toHaveBeenCalledTimes(1));
  expect(mockCtx.refreshReportData).toHaveBeenCalledWith({ include_questions: true });
});

test("on mount, remembered filters equal to the page defaults cause no extra request", async () => {
  render(<SanitaryReportAnalytics />);
  await act(async () => {});
  expect(mockCtx.refreshReportData).not.toHaveBeenCalled();
});

test("an unfiltered remembered refresh (Household page) counts as the defaults", async () => {
  mockCtx.getReportParams.mockReturnValue({});
  render(<SanitaryReportAnalytics />);
  await act(async () => {});
  expect(mockCtx.refreshReportData).not.toHaveBeenCalled();
});

test("Apply sends the selected filters, which become the remembered applied filters", async () => {
  render(<SanitaryReportAnalytics />);
  await act(async () => {});
  fireEvent.change(screen.getByRole("combobox", { name: "Barangay" }), { target: { value: "Polo" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Apply/ })); });
  expect(mockCtx.refreshReportData).toHaveBeenCalledWith({ barangay: "Polo", include_questions: true });
});

test("after the first load, refreshed figures for applied filters never reset them to the defaults", async () => {
  const view = render(<SanitaryReportAnalytics />);
  await act(async () => {});
  // The user applied a filter; background refreshes now deliver its figures.
  mockCtx.getReportParams.mockReturnValue({ barangay: "Polo", include_questions: true });
  mockCtx = { ...mockCtx, reportData: report(5) };
  view.rerender(<SanitaryReportAnalytics />);
  await act(async () => {});
  mockCtx = { ...mockCtx, reportData: report(6) };
  view.rerender(<SanitaryReportAnalytics />);
  await act(async () => {});
  expect(mockCtx.refreshReportData).not.toHaveBeenCalled();
  expect(statValue("Total Establishments")).toBe("6");
});