/**
 * Sanitation Activity Logs page on the server (GET /activity-logs/?page=&page_size=): rows per page
 * 10 (default) / 25 / 50, "x–y of N", ‹ › and page numbers with ellipsis, back to page 1 when the
 * filter or the page size changes, Refresh keeps the page (or the last page), cards = server totals.
 */
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import ActivityLogsPage, { pageItems } from "./ActivityLogsPage";
import { apiRequest } from "../apiClient";

jest.mock("../apiClient", () => ({
  ...jest.requireActual("../apiClient"),
  apiRequest: jest.fn(),
}));

let mockLogs = [];

function makeLogs(create, update, remove) {
  const actions = [...Array(create).fill("create"), ...Array(update).fill("update"), ...Array(remove).fill("delete")];
  return actions.map((action, i) => ({
    id: i + 1, created_at: "2026-11-29T17:24:00Z", user_display: `User ${i + 1}`, username: `user${i + 1}`, action,
    action_label: action, record_type: "Household", record_label: `Record ${i + 1}`, record_id: String(i + 1),
  }));
}

// A fake of the server: filter by action, page, and count totals over every log.
function serve(url) {
  const params = new URLSearchParams(url.split("?")[1] || "");
  const page = Number(params.get("page"));
  const size = Number(params.get("page_size"));
  const action = params.get("action");
  const filtered = action ? mockLogs.filter((log) => log.action === action) : mockLogs;
  const totals = { create: 0, update: 0, delete: 0 };
  mockLogs.forEach((log) => { totals[log.action] += 1; });
  return Promise.resolve({
    count: filtered.length, page, page_size: size,
    results: filtered.slice((page - 1) * size, page * size), totals,
  });
}

async function open(logs) {
  mockLogs = logs;
  apiRequest.mockImplementation(serve);
  render(<ActivityLogsPage module="sanitation" />);
  await screen.findByText(logs.length ? "Record 1" : "No activity logs found.");
}

const lastUrl = () => apiRequest.mock.calls[apiRequest.mock.calls.length - 1][0];
const lastQuery = () => Object.fromEntries(new URLSearchParams(lastUrl().split("?")[1]));
const rows = () => document.querySelectorAll(".activity-table-card tbody tr").length;
const range = () => document.querySelector(".activity-pager-range").textContent;
const sizeSelect = () => screen.getByLabelText("Rows per page");
const prev = () => screen.getByRole("button", { name: "Previous page" });
const next = () => screen.getByRole("button", { name: "Next page" });
const pageButton = (n) => screen.getByRole("button", { name: `Page ${n}` });
const pagerLabels = () => Array.from(document.querySelector(".activity-pager-buttons").children)
  .map((el) => el.getAttribute("aria-label") || el.textContent);
const card = (label) => screen.getByText(label, { selector: ".activity-summary-card span" })
  .parentElement.querySelector("strong").textContent;
const cards = () => [card("Created"), card("Updated"), card("Deleted")];
const settle = async (expected) => waitFor(() => expect(range()).toBe(expected));

beforeEach(() => apiRequest.mockReset());

test("10 rows by default, asked of the server, with 10 / 25 / 50 to choose from", async () => {
  await open(makeLogs(30, 20, 10));
  expect(lastQuery()).toEqual({ module: "sanitation", page: "1", page_size: "10" });
  expect(rows()).toBe(10);
  expect(range()).toBe("1–10 of 60");
  expect(sizeSelect()).toHaveValue("10");
  expect(Array.from(sizeSelect().options).map((o) => o.value)).toEqual(["10", "25", "50"]);
});

test("25 and 50 rows per page", async () => {
  await open(makeLogs(30, 20, 10));
  fireEvent.change(sizeSelect(), { target: { value: "25" } });
  await settle("1–25 of 60");
  expect(lastQuery()).toMatchObject({ page: "1", page_size: "25" });
  expect(rows()).toBe(25);
  fireEvent.change(sizeSelect(), { target: { value: "50" } });
  await settle("1–50 of 60");
  expect(rows()).toBe(50);
});

test("next, previous and page numbers, disabled at the edges", async () => {
  await open(makeLogs(30, 20, 10)); // 6 pages of 10
  expect(prev()).toBeDisabled();
  expect(next()).toBeEnabled();
  expect(pagerLabels()).toEqual(["Previous page", "Page 1", "Page 2", "…", "Page 6", "Next page"]);
  expect(pageButton(1)).toHaveAttribute("aria-current", "page");

  fireEvent.click(next());
  await settle("11–20 of 60");
  expect(screen.getByText("Record 11")).toBeInTheDocument();
  expect(prev()).toBeEnabled();

  fireEvent.click(pageButton(6));
  await settle("51–60 of 60");
  expect(next()).toBeDisabled();
  expect(pageButton(6)).toHaveAttribute("aria-current", "page");

  fireEvent.click(prev());
  await settle("41–50 of 60");
  expect(pagerLabels()).toEqual(["Previous page", "Page 1", "…", "Page 4", "Page 5", "Page 6", "Next page"]);
  fireEvent.click(pageButton(4));
  await settle("31–40 of 60");
  expect(pagerLabels()).toEqual(["Previous page", "Page 1", "…", "Page 3", "Page 4", "Page 5", "Page 6", "Next page"]);
});

test("changing the action filter goes back to page 1, filtered on the server", async () => {
  await open(makeLogs(30, 20, 10));
  fireEvent.click(pageButton(2));
  await settle("11–20 of 60");
  fireEvent.change(screen.getByDisplayValue("All Actions"), { target: { value: "update" } });
  await settle("1–10 of 20");
  expect(lastQuery()).toMatchObject({ action: "update", page: "1", page_size: "10" });
  expect(screen.getByText("Record 31")).toBeInTheDocument();
});

test("changing the rows per page goes back to page 1", async () => {
  await open(makeLogs(30, 20, 10));
  fireEvent.click(pageButton(6));
  await settle("51–60 of 60");
  fireEvent.change(sizeSelect(), { target: { value: "25" } });
  await settle("1–25 of 60");
  expect(lastQuery()).toMatchObject({ page: "1", page_size: "25" });
});

test("Refresh keeps the current page, or goes to the last page if it no longer exists", async () => {
  await open(makeLogs(30, 20, 10));
  fireEvent.click(pageButton(2));
  await settle("11–20 of 60");
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Refresh/ })); });
  await settle("11–20 of 60");
  expect(lastQuery()).toMatchObject({ page: "2" });

  fireEvent.click(pageButton(6));
  await settle("51–60 of 60");
  mockLogs = makeLogs(20, 10, 5); // 35 logs now: page 6 is gone, page 4 is the last
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: /Refresh/ })); });
  await settle("31–35 of 35");
  expect(lastQuery()).toMatchObject({ page: "4" });
  expect(next()).toBeDisabled();
});

test("the cards are the server totals: the same on every page and with any filter", async () => {
  await open(makeLogs(30, 20, 10)); // page 1 holds only Created rows
  expect(cards()).toEqual(["30", "20", "10"]);
  fireEvent.click(pageButton(6));
  await settle("51–60 of 60");
  expect(cards()).toEqual(["30", "20", "10"]);
  fireEvent.change(screen.getByDisplayValue("All Actions"), { target: { value: "delete" } });
  await settle("1–10 of 10");
  expect(cards()).toEqual(["30", "20", "10"]);
});

test("empty: 0–0 of 0, a message, and both arrows disabled", async () => {
  await open([]);
  expect(range()).toBe("0–0 of 0");
  expect(screen.getByText("No activity logs found.")).toBeInTheDocument();
  expect(prev()).toBeDisabled();
  expect(next()).toBeDisabled();
  expect(cards()).toEqual(["0", "0", "0"]);
});

test("the date and time sit on two lines", async () => {
  await open(makeLogs(1, 0, 0));
  const cell = document.querySelector(".activity-table-card tbody tr td");
  expect(within(cell).getByText("Nov 30, 2026")).toHaveClass("activity-date");
  expect(within(cell).getByText("01:24 AM")).toHaveClass("activity-time");
});

test("page items: first, current ±1, last, with a gap marker", () => {
  expect(pageItems(1, 1)).toEqual([1]);
  expect(pageItems(1, 3)).toEqual([1, 2, 3]);
  expect(pageItems(5, 10)).toEqual([1, "gap-4", 4, 5, 6, "gap-10", 10]);
  expect(pageItems(10, 10)).toEqual([1, "gap-9", 9, 10]);
});
