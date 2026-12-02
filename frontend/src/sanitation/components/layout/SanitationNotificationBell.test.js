/**
 * N2: the Sanitation web notification bell (backend N1). Badge from a cheap poll
 * (?module=sanitation&limit=1) every 60 s only while visible, online and signed in; the list of 30
 * loads only when the panel opens; mark read / mark all read / remove are shown at once and a late
 * poll or an older session can never undo them.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const mockNavigate = jest.fn();
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("../../services/sanitationApi");

/* eslint-disable import/first */
import SanitationNotificationBell, { badgeText, noticeKind, noticeTarget } from "./SanitationNotificationBell";
import * as api from "../../services/sanitationApi";
/* eslint-enable import/first */

const TOKEN_KEY = "capstone_auth_token";
const minutesAgo = (minutes) => new Date(Date.now() - minutes * 60 * 1000).toISOString();
const ITEMS = [
  { id: 1, title: "Sanitary Violation: Synthetic Bakery", message: "A sanitary violation was recorded.",
    notification_type: "violation_alert", related_model: "SanitaryEstablishment", related_object_id: "7",
    action_url: "/sanitation/establishments/7", is_read: false, created_at: minutesAgo(5) },
  { id: 2, title: "New community report", message: "Community report CMP-1: Water in Daungan (priority: High).",
    notification_type: "system", related_model: "SanitaryComplaint", related_object_id: "3",
    action_url: "/sanitation/complaints", is_read: false, created_at: minutesAgo(30) },
  { id: 3, title: "Households surveyed", message: "2 households surveyed in Daungan today.",
    notification_type: "system", related_model: "HouseholdSurveyDay", related_object_id: "Daungan",
    action_url: "/sanitation/households", is_read: true, created_at: minutesAgo(90) },
  { id: 4, title: "New establishment", message: "Synthetic Cafe in Lual was registered.",
    notification_type: "system", related_model: "SanitaryEstablishment", related_object_id: "9",
    action_url: "/sanitation/establishments?establishment=9", is_read: true, created_at: minutesAgo(600) },
  { id: 5, title: "Staff password reset", message: "The password of Ana (syn_ana) was reset.",
    notification_type: "system", related_model: "StaffAccount", related_object_id: "12",
    action_url: "/sanitation/staff", is_read: true, created_at: minutesAgo(3000) },
];

let visibility = "visible";
let online = true;
function setVisibility(value) {
  visibility = value;
  act(() => { document.dispatchEvent(new Event("visibilitychange")); });
}

function answer(unread, results = []) {
  return { unread_count: unread + 4, module_unread_count: unread, results };
}

beforeAll(() => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => online });
});

beforeEach(() => {
  jest.useFakeTimers();
  visibility = "visible";
  online = true;
  window.localStorage.setItem(TOKEN_KEY, "synthetic-session");
  mockNavigate.mockReset();
  api.fetchSanitationNotifications.mockReset().mockImplementation((limit) =>
    Promise.resolve(limit === 1 ? answer(2, ITEMS.slice(0, 1)) : answer(2, ITEMS)));
  api.markSanitationNotificationRead.mockReset().mockResolvedValue({});
  api.markAllSanitationNotificationsRead.mockReset().mockResolvedValue({ count: 2 });
  api.deleteSanitationNotification.mockReset().mockResolvedValue(null);
});

afterEach(() => {
  act(() => { jest.runOnlyPendingTimers(); });
  jest.useRealTimers();
  window.localStorage.removeItem(TOKEN_KEY);
});

const bell = () => screen.getByRole("button", { name: /^Notifications/ });
const limits = () => api.fetchSanitationNotifications.mock.calls.map(([limit]) => limit);

async function renderBell() {
  render(<SanitationNotificationBell />);
  await act(async () => {});
}

async function openPanel() {
  await act(async () => { fireEvent.click(bell()); });
  return screen.getByRole("dialog", { name: "Notifications" });
}

async function tick(ms = 60 * 1000) {
  await act(async () => { jest.advanceTimersByTime(ms); });
}

test("helpers: badge cap, kind by event and a safe target", () => {
  expect([badgeText(1), badgeText(99), badgeText(100), badgeText(250)]).toEqual(["1", "99", "99+", "99+"]);
  expect(ITEMS.map(noticeKind)).toEqual(["violation", "report", "household", "establishment", "other"]);
  expect(ITEMS.map(noticeTarget)).toEqual([
    "/sanitation/establishments?establishment=7", "/sanitation/complaints", "/sanitation/households",
    "/sanitation/establishments?establishment=9", "/sanitation/staff",
  ]);
  expect(noticeTarget({ action_url: "https://evil.example/x" })).toBe("");
  expect(noticeTarget({ action_url: "//evil.example" })).toBe("");
  expect(noticeTarget({ related_model: "SanitaryEnforcementStage", related_object_id: "4" }))
    .toBe("/sanitation/establishments?establishment=4");
});

test("related_model decides over the title; its id gives the link", () => {
  // A title that looks like a report, about an establishment: the model wins.
  expect(noticeKind({ title: "New community report", related_model: "SanitaryEstablishment", related_object_id: "5" }))
    .toBe("establishment");
  expect(noticeKind({ title: "Households surveyed", related_model: "StaffAccount" })).toBe("other");
  // The violation alert (type) and the due notices (about an establishment) open the detail view.
  expect(noticeKind({ notification_type: "violation_alert", related_model: "SanitaryEstablishment" })).toBe("violation");
  expect(noticeTarget({ notification_type: "inspection_due", related_model: "SanitaryEstablishment",
    related_object_id: "11", action_url: "/sanitation/establishments/11" }))
    .toBe("/sanitation/establishments?establishment=11");
  // Pages by model, whatever the action_url says.
  expect(noticeTarget({ related_model: "SanitaryPermitRenewal", related_object_id: "R-1", action_url: "/elsewhere" }))
    .toBe("/sanitation/renewals");
  expect(noticeTarget({ related_model: "SanitaryComplaint", related_object_id: "3", action_url: "" }))
    .toBe("/sanitation/complaints");
  // An inspection has no page of its own: its (safe) action_url is used.
  expect(noticeTarget({ related_model: "SanitaryInspection", related_object_id: "40",
    action_url: "/sanitation/establishments?establishment=7" })).toBe("/sanitation/establishments?establishment=7");
  expect(noticeTarget({ related_model: "SanitaryInspection", related_object_id: "40", action_url: "https://x.example" }))
    .toBe("");
});

test("an older answer without related_model: the N1 titles and paths still decide", () => {
  const bare = ITEMS.map(({ related_model: _model, related_object_id: _id, ...rest }) => rest);
  expect(bare.map(noticeKind)).toEqual(["violation", "report", "household", "establishment", "other"]);
  expect(["Establishment archived", "Establishment restored", "Inspection finalized", "Permit released"]
    .map((title) => noticeKind({ title, notification_type: "system" })))
    .toEqual(["establishment", "establishment", "other", "other"]);
  expect(bare.map(noticeTarget)).toEqual([
    "/sanitation/establishments?establishment=7", "/sanitation/complaints", "/sanitation/households",
    "/sanitation/establishments?establishment=9", "/sanitation/staff",
  ]);
  expect(noticeTarget({ action_url: "/sanitation/establishments/7/extra" })).toBe("");
});

test("the badge shows the sanitation unread count, capped at 99+, with an accessible label", async () => {
  await renderBell();
  expect(limits()).toEqual([1]);
  expect(bell()).toHaveAccessibleName("Notifications, 2 unread");
  expect(screen.getByTestId("san-notif-badge")).toHaveTextContent("2");
  api.fetchSanitationNotifications.mockResolvedValue(answer(140));
  await tick();
  expect(screen.getByTestId("san-notif-badge")).toHaveTextContent("99+");
  expect(bell()).toHaveAccessibleName("Notifications, 140 unread");
  api.fetchSanitationNotifications.mockResolvedValue(answer(0));
  await tick();
  expect(screen.queryByTestId("san-notif-badge")).toBeNull();
  expect(bell()).toHaveAccessibleName("Notifications");
});

test("polls every 60 s only while the tab is visible and the browser is online", async () => {
  await renderBell();
  await tick();
  expect(limits()).toEqual([1, 1]);
  setVisibility("hidden");
  await tick(5 * 60 * 1000);
  expect(limits()).toEqual([1, 1]);
  setVisibility("visible");
  await act(async () => {});
  expect(limits()).toEqual([1, 1, 1]);
  online = false;
  await tick();
  expect(limits()).toEqual([1, 1, 1]);
  online = true;
  await act(async () => { window.dispatchEvent(new Event("online")); });
  expect(limits()).toEqual([1, 1, 1, 1]);
});

test("nothing is asked without a signed-in session", async () => {
  window.localStorage.removeItem(TOKEN_KEY);
  await renderBell();
  await tick();
  expect(api.fetchSanitationNotifications).not.toHaveBeenCalled();
});

test("opening loads the latest 30; unread rows are marked and each event has its colour", async () => {
  await renderBell();
  expect(limits()).toEqual([1]);
  const panel = await openPanel();
  expect(limits()).toEqual([1, 30]);
  const rows = within(panel).getAllByRole("listitem");
  expect(rows).toHaveLength(5);
  expect(rows.map((row) => row.classList.contains("unread"))).toEqual([true, true, false, false, false]);
  expect(within(rows[0]).getByText("Unread")).toHaveClass("san-notif-sr");
  expect(rows[0].querySelector(".san-notif-dot")).not.toBeNull();
  expect(rows[2].querySelector(".san-notif-dot")).toBeNull();
  expect(rows.map((row) => row.querySelector(".san-notif-icon").dataset.kind))
    .toEqual(["violation", "report", "household", "establishment", "other"]);
  expect(within(rows[0]).getByText("5 min ago")).toBeInTheDocument();
});

test("clicking an item marks it read and opens its record", async () => {
  await renderBell();
  const panel = await openPanel();
  await act(async () => { fireEvent.click(within(panel).getByText("Sanitary Violation: Synthetic Bakery")); });
  expect(api.markSanitationNotificationRead).toHaveBeenCalledWith(1);
  expect(mockNavigate).toHaveBeenCalledWith("/sanitation/establishments?establishment=7");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(bell()).toHaveAccessibleName("Notifications, 1 unread");
  // An already-read item only navigates.
  const again = await openPanel();
  await act(async () => { fireEvent.click(within(again).getByText("Households surveyed")); });
  expect(api.markSanitationNotificationRead).toHaveBeenCalledTimes(1);
  expect(mockNavigate).toHaveBeenLastCalledWith("/sanitation/households");
});

test("a refused mark-read puts the item back to unread", async () => {
  api.markSanitationNotificationRead.mockRejectedValue(new Error("offline"));
  await renderBell();
  const panel = await openPanel();
  await act(async () => { fireEvent.click(within(panel).getByText("New community report")); });
  expect(bell()).toHaveAccessibleName("Notifications, 2 unread");
});

test("Mark all read clears the badge and the unread rows", async () => {
  await renderBell();
  const panel = await openPanel();
  await act(async () => { fireEvent.click(within(panel).getByRole("button", { name: "Mark all read" })); });
  expect(api.markAllSanitationNotificationsRead).toHaveBeenCalledTimes(1);
  expect(screen.queryByTestId("san-notif-badge")).toBeNull();
  expect(within(panel).getAllByRole("listitem").some((row) => row.classList.contains("unread"))).toBe(false);
  expect(within(panel).getByRole("button", { name: "Mark all read" })).toBeDisabled();
});

test("a late poll that started before Mark all read cannot bring the badge back", async () => {
  await renderBell();
  const panel = await openPanel();
  let resolveLate;
  api.fetchSanitationNotifications.mockImplementation(() => new Promise((resolve) => { resolveLate = resolve; }));
  await tick(); // a poll is now in flight
  await act(async () => { fireEvent.click(within(panel).getByRole("button", { name: "Mark all read" })); });
  await act(async () => { resolveLate(answer(2)); });
  expect(screen.queryByTestId("san-notif-badge")).toBeNull();
});

test("an answer for an older session is ignored", async () => {
  let resolveOld;
  api.fetchSanitationNotifications.mockImplementation(() => new Promise((resolve) => { resolveOld = resolve; }));
  render(<SanitationNotificationBell />);
  window.localStorage.setItem(TOKEN_KEY, "another-session");
  await act(async () => { resolveOld(answer(7)); });
  expect(screen.queryByTestId("san-notif-badge")).toBeNull();
});

test("an item can be removed from this list", async () => {
  await renderBell();
  const panel = await openPanel();
  await act(async () => {
    fireEvent.click(within(panel).getByRole("button", { name: "Remove notification: New community report" }));
  });
  expect(api.deleteSanitationNotification).toHaveBeenCalledWith(2);
  expect(within(panel).getAllByRole("listitem")).toHaveLength(4);
  expect(bell()).toHaveAccessibleName("Notifications, 1 unread");
});

test("empty and error states; Retry loads again and never blocks the page", async () => {
  api.fetchSanitationNotifications.mockImplementation((limit) =>
    (limit === 1 ? Promise.resolve(answer(0)) : Promise.reject(new Error("down"))));
  await renderBell();
  const panel = await openPanel();
  expect(within(panel).getByText("The notifications could not be loaded.")).toBeInTheDocument();
  api.fetchSanitationNotifications.mockResolvedValue(answer(0, []));
  await act(async () => { fireEvent.click(within(panel).getByRole("button", { name: "Retry" })); });
  expect(within(panel).getByText("No notifications yet")).toBeInTheDocument();
});

test("keyboard: the panel is a labelled dialog, Escape closes it and focus returns to the bell", async () => {
  await renderBell();
  expect(bell()).toHaveAttribute("aria-expanded", "false");
  const panel = await openPanel();
  expect(bell()).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(panel).toHaveFocus());
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(bell()).toHaveFocus();
});
