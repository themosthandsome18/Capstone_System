import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { fetchSanitationTourismResorts, unlinkTourismResort } from "../services/sanitationApi";

jest.mock("react-router-dom", () => require("../../../node_modules/react-router/dist/development/index.js"), { virtual: true });
jest.mock("../services/sanitationApi", () => ({
  fetchSanitationTourismResorts: jest.fn(),
  searchEstablishmentCandidates: jest.fn(),
  linkTourismResort: jest.fn(),
  unlinkTourismResort: jest.fn(),
}));

global.TextEncoder = require("util").TextEncoder;
global.TextDecoder = require("util").TextDecoder;
const { MemoryRouter } = require("react-router-dom");
const TourismResorts = require("./TourismResorts").default;

const LINKED_SUMMARY = { id: 41, business_name: "Synthetic Cove Est", compliance_status: "violation", permit_status: "suspended", linked_at: "2026-11-21T10:00:00+08:00" };
const UNLINKED = { resort_id: 7, resort_name: "Synthetic Sunset Resort", type: "Beach Resort", location: "Synthetic", is_active: true, sanitation_establishment: null };
const LINKED = { resort_id: 8, resort_name: "Synthetic Cove Resort", type: "Cove Resort", location: "Synthetic", is_active: true, sanitation_establishment: LINKED_SUMMARY };
const INACTIVE = { resort_id: 9, resort_name: "Synthetic Closed Resort", type: "Beach Resort", location: "Synthetic", is_active: false, sanitation_establishment: null };

const MORE = "More actions for Synthetic Cove Resort";

function renderPage() {
  return render(<MemoryRouter><TourismResorts /></MemoryRouter>);
}

async function linkedRow() {
  renderPage();
  return (await screen.findByText("Synthetic Cove Resort")).closest("tr");
}

beforeEach(() => {
  jest.clearAllMocks();
  fetchSanitationTourismResorts.mockResolvedValue([UNLINKED, LINKED, INACTIVE]);
});

test("the More actions button appears only on linked rows", async () => {
  const row = await linkedRow();
  const more = within(row).getByRole("button", { name: MORE });
  expect(more).toHaveAttribute("aria-haspopup", "menu");
  expect(more).toHaveAttribute("aria-expanded", "false");
  expect(within(row).queryByRole("button", { name: /^Unlink/ })).not.toBeInTheDocument();
  for (const name of ["Synthetic Sunset Resort", "Synthetic Closed Resort"]) {
    const unlinked = screen.getByText(name).closest("tr");
    expect(within(unlinked).queryByRole("button", { name: /More actions/ })).not.toBeInTheDocument();
    expect(within(unlinked).getByRole("button", { name: "Set up sanitation record" })).toBeInTheDocument();
  }
  expect(screen.getAllByRole("button", { name: /More actions/ })).toHaveLength(1);
});

test("the menu opens with focus on its item and closes on Escape and outside click", async () => {
  const row = await linkedRow();
  const more = within(row).getByRole("button", { name: MORE });
  fireEvent.click(more);
  const menu = screen.getByRole("menu", { name: MORE });
  expect(more).toHaveAttribute("aria-expanded", "true");
  expect(more).toHaveAttribute("aria-controls", menu.id);
  const item = within(menu).getByRole("menuitem", { name: "Unlink" });
  expect(item).toHaveFocus();

  fireEvent.keyDown(item, { key: "Escape" });
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(more).toHaveAttribute("aria-expanded", "false");
  expect(more).toHaveFocus();

  fireEvent.keyDown(more, { key: "ArrowDown" });
  expect(screen.getByRole("menu")).toBeInTheDocument();
  fireEvent.mouseDown(document.body);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();

  fireEvent.click(more);
  fireEvent.click(more);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(unlinkTourismResort).not.toHaveBeenCalled();
});

test("Unlink in the menu opens the existing confirmation and focus returns to the menu button", async () => {
  const row = await linkedRow();
  const more = within(row).getByRole("button", { name: MORE });
  fireEvent.click(more);
  fireEvent.click(screen.getByRole("menuitem", { name: "Unlink" }));
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("heading")).toHaveTextContent("Unlink sanitation record");
  expect(dialog).toHaveTextContent(
    "Unlink Synthetic Cove Est from Synthetic Cove Resort? The establishment's inspections, permits and history are not changed.");
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(more).toHaveFocus();
  expect(unlinkTourismResort).not.toHaveBeenCalled();
});

test("the Tourism status and Action columns are centred, header and cells", async () => {
  renderPage();
  const table = await screen.findByRole("table");
  const headers = within(table).getAllByRole("columnheader");
  const centred = headers.filter((cell) => cell.classList.contains("tourism-col-center")).map((cell) => cell.textContent);
  expect(centred).toEqual(["Tourism Status", "Action"]);
  for (const row of within(table).getAllByRole("row").slice(1)) {
    const cells = within(row).getAllByRole("cell");
    expect(cells.map((cell) => cell.classList.contains("tourism-col-center")))
      .toEqual([false, false, false, true, false, false, true]);
  }
  // Unlinked rows keep an empty slot where linked rows have the More actions button.
  const unlinked = screen.getByText("Synthetic Sunset Resort").closest("tr");
  expect(within(unlinked).getAllByRole("cell")[6].querySelector(".tourism-action-more-slot")).toHaveAttribute("aria-hidden", "true");
});

test("the Active chip uses the success style and Inactive stays neutral", async () => {
  renderPage();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Show inactive" }));
  const inactiveRow = (await screen.findByText("Synthetic Closed Resort")).closest("tr");
  const active = within(screen.getByText("Synthetic Cove Resort").closest("tr")).getByText("Active");
  expect(active).toHaveClass("tourism-resort-status", "active");
  expect(active).not.toHaveClass("inactive");
  const inactive = within(inactiveRow).getByText("Inactive");
  expect(inactive).toHaveClass("tourism-resort-status", "inactive");
  expect(inactive).not.toHaveClass("active");
});
