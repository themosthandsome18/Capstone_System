import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen } from "@testing-library/react";

// CRA 5's Jest cannot load react-router-dom's ESM entry; use the installed CJS build.
jest.mock("react-router-dom", () => require("../../../../node_modules/react-router/dist/development/index.js"), { virtual: true });

global.TextEncoder = require("util").TextEncoder;
global.TextDecoder = require("util").TextDecoder;
const { MemoryRouter, Route, Routes, Link } = require("react-router-dom");
const SanitationSidebar = require("./SanitationSidebar").default;

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SanitationSidebar />
      <Routes>
        <Route path="*" element={<Link to="/sanitation/tourism-resorts">go-to-resorts</Link>} />
      </Routes>
    </MemoryRouter>
  );
}

const toggle = () => screen.getByRole("button", { name: /Establishment Records/ });

test("group is collapsed elsewhere, toggles with aria-expanded and reveals both child links", () => {
  renderAt("/sanitation");
  expect(toggle()).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: "Establishments" })).not.toBeInTheDocument();

  fireEvent.click(toggle());
  expect(toggle()).toHaveAttribute("aria-expanded", "true");
  const controlled = document.getElementById(toggle().getAttribute("aria-controls"));
  expect(controlled).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Establishments" })).toHaveAttribute("href", "/sanitation/establishments");
  expect(screen.getByRole("link", { name: "Tourism Resorts" })).toHaveAttribute("href", "/sanitation/tourism-resorts");

  fireEvent.click(toggle());
  expect(toggle()).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: "Tourism Resorts" })).not.toBeInTheDocument();
});

test("the toggle is a native, keyboard-focusable button", () => {
  renderAt("/sanitation");
  expect(toggle().tagName).toBe("BUTTON");
  expect(toggle()).toHaveAttribute("type", "button");
  toggle().focus();
  expect(toggle()).toHaveFocus();
});

test.each([
  ["/sanitation/establishments", "Establishments", "Tourism Resorts"],
  ["/sanitation/tourism-resorts", "Tourism Resorts", "Establishments"],
])("on %s the group auto-expands and highlights only the current child", (path, current, other) => {
  renderAt(path);
  expect(toggle()).toHaveAttribute("aria-expanded", "true");
  expect(toggle()).toHaveClass("active-parent");
  expect(screen.getByRole("link", { name: current })).toHaveClass("active");
  expect(screen.getByRole("link", { name: other })).not.toHaveClass("active");
});

test("navigating to a child route from a collapsed group expands it", () => {
  renderAt("/sanitation/inspections");
  expect(toggle()).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByRole("link", { name: "Inspection Management" })).toHaveClass("active");
  fireEvent.click(screen.getByRole("link", { name: "go-to-resorts" }));
  expect(toggle()).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("link", { name: "Tourism Resorts" })).toHaveClass("active");
});

test("all other existing sidebar links are unchanged", () => {
  renderAt("/sanitation");
  const expected = {
    "Sanitary Dashboard": "/sanitation",
    "Types & Requirements": "/sanitation/requirements",
    "Inspection Management": "/sanitation/inspections",
    "Permit Monitoring": "/sanitation/permits",
    "Permit Renewal": "/sanitation/renewals",
    "Submission Tracking": "/sanitation/submissions",
    "Households Records": "/sanitation/households",
    "Community Concerns & Schedules": "/sanitation/community-report",
    "GIS Map": "/sanitation/gis-map",
    "Activity Logs": "/sanitation/activity-logs",
    "Staff / Inspector Accounts": "/sanitation/staff",
  };
  Object.entries(expected).forEach(([name, href]) => {
    expect(screen.getByRole("link", { name })).toHaveAttribute("href", href);
  });
  expect(screen.getAllByRole("link", { name: "Report and Analytics" }).map((link) => link.getAttribute("href")))
    .toEqual(["/sanitation/reports", "/sanitation/household-reports"]);
});
