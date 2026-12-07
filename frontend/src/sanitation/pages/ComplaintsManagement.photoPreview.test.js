/** Community Concerns: the detail panel's photo evidence opens a full-size preview. */
import React from "react";
import "@testing-library/jest-dom";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ComplaintsManagement from "./ComplaintsManagement";
import { fetchSanitationInspectors } from "../services/sanitationApi";

let mockRows;
const FIRST = "https://photos.example.test/evidence-1.jpg";
const SECOND = "https://photos.example.test/evidence-2.jpg";
const report = (id, extra = {}) => ({ id, complaint_id: `CMP-${id}`, category: `Category ${id}`, barangay: "Daungan",
  status: "pending", priority: "medium", complainant_name: "Maria Reporter", description: `Synthetic description ${id}`,
  reported_date: "2026-11-10", photo_documentation: FIRST, ...extra });

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "tester" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationInspectors: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    complaintData: { rows: mockRows, summary: {} }, loading: false, error: "",
    refreshComplaintData: jest.fn(), updateComplaint: jest.fn(), deleteComplaint: jest.fn(),
  }),
}));

beforeEach(() => {
  mockRows = [report(1)];
  fetchSanitationInspectors.mockResolvedValue([]);
  window.HTMLElement.prototype.scrollIntoView = jest.fn();
});
afterEach(cleanup);

const panel = () => within(document.querySelector(".community-detail-panel"));
const thumbnail = (n = 1) => panel().queryByRole("button", { name: `View full size: Concern Evidence ${n}` });
const preview = () => screen.queryByRole("dialog", { name: "Photo preview" });
const previewImage = () => within(preview()).getByRole("img");

test("the photo is a button holding the image with its alt text", () => {
  render(<ComplaintsManagement />);
  expect(thumbnail().tagName).toBe("BUTTON");
  expect(thumbnail()).toHaveAttribute("type", "button");
  expect(within(thumbnail()).getByRole("img", { name: "Concern Evidence 1" })).toHaveAttribute("src", FIRST);
  expect(preview()).not.toBeInTheDocument();
});

test("clicking opens the preview with the same src and moves focus to Close", () => {
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail());
  expect(preview()).toHaveAttribute("aria-modal", "true");
  expect(previewImage()).toHaveAttribute("src", FIRST);
  expect(previewImage()).toHaveAttribute("alt", "Concern Evidence 1");
  expect(within(preview()).getByRole("button", { name: "Close photo" })).toHaveFocus();
});

test.each([["Enter", "{enter}"], ["Space", "{space}"]])("%s on the focused photo opens the preview", (_name, key) => {
  render(<ComplaintsManagement />);
  thumbnail().focus();
  userEvent.keyboard(key);
  expect(previewImage()).toHaveAttribute("src", FIRST);
});

test.each([
  ["Escape", () => fireEvent.keyDown(document.activeElement, { key: "Escape" })],
  ["the X button", () => fireEvent.click(within(preview()).getByRole("button", { name: "Close photo" }))],
  ["the backdrop", () => fireEvent.click(preview())],
])("%s closes it and focus returns to the photo", (_name, close) => {
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail());
  close();
  expect(preview()).not.toBeInTheDocument();
  expect(thumbnail()).toHaveFocus();
});

test("clicking the enlarged image does not close it", () => {
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail());
  fireEvent.click(previewImage());
  expect(preview()).toBeInTheDocument();
});

test("Tab stays inside the preview", () => {
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail());
  const closeButton = within(preview()).getByRole("button", { name: "Close photo" });
  const link = within(preview()).getByRole("link", { name: "Open in new tab" });
  userEvent.tab();
  expect(link).toHaveFocus();
  userEvent.tab();
  expect(closeButton).toHaveFocus();
  userEvent.tab({ shift: true });
  expect(link).toHaveFocus();
});

test("Open in new tab points at the same photo, safely", () => {
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail());
  const link = within(preview()).getByRole("link", { name: "Open in new tab" });
  expect(link).toHaveAttribute("href", FIRST);
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
});

test("each of several photos opens itself", () => {
  mockRows = [report(1, { photo_documentation: `${FIRST}, ${SECOND}` })];
  render(<ComplaintsManagement />);
  fireEvent.click(thumbnail(2));
  expect(previewImage()).toHaveAttribute("src", SECOND);
});

test("no photo: nothing to open", () => {
  mockRows = [report(1, { photo_documentation: "" })];
  render(<ComplaintsManagement />);
  expect(panel().getByText("No photo attached")).toBeInTheDocument();
  expect(thumbnail()).not.toBeInTheDocument();
  expect(preview()).not.toBeInTheDocument();
});

test("a photo that fails to load stays hidden and cannot be opened", () => {
  render(<ComplaintsManagement />);
  fireEvent.error(panel().getByRole("img", { name: "Concern Evidence 1" }));
  expect(thumbnail()).not.toBeInTheDocument();
  expect(panel().queryByRole("img", { name: "Concern Evidence 1" })).not.toBeInTheDocument();
  expect(preview()).not.toBeInTheDocument();
});

test("another report's photo is shown even after one failed to load", () => {
  mockRows = [report(1), report(2, { photo_documentation: SECOND })];
  render(<ComplaintsManagement />);
  fireEvent.error(panel().getByRole("img", { name: "Concern Evidence 1" }));
  fireEvent.click(screen.getByText("Synthetic description 2", { exact: false }));
  expect(within(thumbnail()).getByRole("img")).toHaveAttribute("src", SECOND);
  expect(within(thumbnail()).getByRole("img")).toBeVisible();
});

test("the stylesheet gives the photo a pointer and focus ring and fits the preview to the screen", () => {
  const fs = require("fs");
  const css = fs.readFileSync(require("path").join(__dirname, "../Sanitation_index.css"), "utf8");
  expect(css).toMatch(/\.community-photo-button\s*\{[^}]*cursor:\s*pointer/);
  expect(css).toMatch(/\.community-photo-button:focus-visible\s*\{[^}]*outline:/);
  expect(css).toMatch(/\.photo-preview-image\s*\{[^}]*max-width:\s*90vw;[^}]*max-height:\s*90vh;[^}]*object-fit:\s*contain/);
});
