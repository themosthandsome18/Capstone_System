import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { fetchSanitationTourismResorts } from "../services/sanitationApi";

// CRA 5's Jest cannot load react-router-dom's ESM entry; use the installed CJS build.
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

const NOTE =
  "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation.";
const ACTIVE = [
  { resort_id: 2, resort_name: "Synthetic Alpha Beach", type: "Camping Resort", location: "Synthetic Place A", is_active: true, sanitation_establishment: null },
  { resort_id: 1, resort_name: "Synthetic Bravo Cove", type: "Beach Resort", location: "Synthetic Place B", is_active: true, sanitation_establishment: null },
];
const INACTIVE = { resort_id: 3, resort_name: "Synthetic Charlie", type: "Beach Resort", location: "", is_active: false, sanitation_establishment: null };

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function renderPage() {
  return render(<MemoryRouter initialEntries={["/sanitation/tourism-resorts"]}><TourismResorts /></MemoryRouter>);
}

beforeEach(() => fetchSanitationTourismResorts.mockReset());

test("shows loading, then the table with the source note and set-up actions only", async () => {
  const pending = deferred();
  fetchSanitationTourismResorts.mockReturnValue(pending.promise);
  renderPage();
  expect(screen.getByRole("status")).toHaveTextContent("Loading Tourism resorts...");
  expect(fetchSanitationTourismResorts).toHaveBeenCalledWith({ includeInactive: false });
  expect(screen.getByText(NOTE)).toBeInTheDocument();
  expect(screen.getByText("Resorts registered in the Tourism System.")).toBeInTheDocument();

  await act(async () => pending.resolve(ACTIVE));
  const table = screen.getByRole("table");
  expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent))
    .toEqual(["Resort Name", "Type", "Location", "Tourism Status", "Sanitation Record", "Permit Status", "Action"]);
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows.map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent))).toEqual([
    ["Synthetic Alpha Beach", "Camping Resort", "Synthetic Place A", "Active", "Not linked", "None", "Set up sanitation record"],
    ["Synthetic Bravo Cove", "Beach Resort", "Synthetic Place B", "Active", "Not linked", "None", "Set up sanitation record"],
  ]);
  // Only Refresh plus one set-up action per unlinked resort; nothing derived from Tourism data.
  expect(screen.getAllByRole("button").map((button) => button.textContent.trim()))
    .toEqual(["Refresh", "Set up sanitation record", "Set up sanitation record"]);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(screen.queryByText(/good standing|compliant|violation|compliance status/i)).not.toBeInTheDocument();
});

test("Show inactive requests include_inactive and labels inactive resorts", async () => {
  fetchSanitationTourismResorts.mockResolvedValueOnce(ACTIVE).mockResolvedValueOnce([...ACTIVE, INACTIVE]);
  renderPage();
  await screen.findByText("Synthetic Bravo Cove");
  fireEvent.click(screen.getByRole("checkbox", { name: "Show inactive" }));
  expect(fetchSanitationTourismResorts).toHaveBeenLastCalledWith({ includeInactive: true });
  const row = (await screen.findByText("Synthetic Charlie")).closest("tr");
  expect(within(row).getByText("Inactive")).toBeInTheDocument();
  expect(within(row).getAllByRole("cell")[2]).toHaveTextContent("—");
});

test("a slower earlier response cannot overwrite the latest toggle result", async () => {
  const first = deferred();
  fetchSanitationTourismResorts.mockReturnValueOnce(first.promise).mockResolvedValueOnce([...ACTIVE, INACTIVE]);
  renderPage();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show inactive" }));
  await screen.findByText("Synthetic Charlie");
  await act(async () => first.resolve([]));
  expect(screen.getByText("Synthetic Charlie")).toBeInTheDocument();
});

test("empty states distinguish active-only from all resorts", async () => {
  fetchSanitationTourismResorts.mockResolvedValue([]);
  renderPage();
  expect(await screen.findByText("No active resorts are registered in the Tourism System.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show inactive" }));
  expect(await screen.findByText("No resorts are registered in the Tourism System.")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

test("error state shows the message and retries the same request", async () => {
  fetchSanitationTourismResorts
    .mockRejectedValueOnce(new Error("You do not have access to this module."))
    .mockResolvedValueOnce(ACTIVE);
  renderPage();
  expect(await screen.findByRole("alert")).toHaveTextContent("You do not have access to this module.");
  expect(screen.getByText(NOTE)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Synthetic Alpha Beach");
  expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2);
  expect(fetchSanitationTourismResorts).toHaveBeenLastCalledWith({ includeInactive: false });
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
});
