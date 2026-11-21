import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import TourismResorts from "./TourismResorts";
import { fetchSanitationTourismResorts } from "../services/sanitationApi";

jest.mock("../services/sanitationApi", () => ({ fetchSanitationTourismResorts: jest.fn() }));

const NOTE =
  "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation.";
const ACTIVE = [
  { resort_id: 2, resort_name: "Synthetic Alpha Beach", type: "Camping Resort", location: "Synthetic Place A", is_active: true },
  { resort_id: 1, resort_name: "Synthetic Bravo Cove", type: "Beach Resort", location: "Synthetic Place B", is_active: true },
];
const INACTIVE = { resort_id: 3, resort_name: "Synthetic Charlie", type: "Beach Resort", location: "", is_active: false };

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

beforeEach(() => fetchSanitationTourismResorts.mockReset());

test("shows loading, then the read-only table with the source note and no actions", async () => {
  const pending = deferred();
  fetchSanitationTourismResorts.mockReturnValue(pending.promise);
  render(<TourismResorts />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading Tourism resorts...");
  expect(fetchSanitationTourismResorts).toHaveBeenCalledWith({ includeInactive: false });
  expect(screen.getByText(NOTE)).toBeInTheDocument();
  expect(screen.getByText("Resorts registered in the Tourism System.")).toBeInTheDocument();

  await act(async () => pending.resolve(ACTIVE));
  const table = screen.getByRole("table");
  expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent))
    .toEqual(["Resort Name", "Type", "Location", "Tourism Status"]);
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows.map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent))).toEqual([
    ["Synthetic Alpha Beach", "Camping Resort", "Synthetic Place A", "Active"],
    ["Synthetic Bravo Cove", "Beach Resort", "Synthetic Place B", "Active"],
  ]);
  // Only the toggle and Refresh: no link/create/edit actions or sanitation status.
  expect(screen.getAllByRole("button").map((button) => button.textContent.trim())).toEqual(["Refresh"]);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(screen.queryByText(/permit status|compliance status|sanitation status|link/i)).not.toBeInTheDocument();
});

test("Show inactive requests include_inactive and labels inactive resorts", async () => {
  fetchSanitationTourismResorts.mockResolvedValueOnce(ACTIVE).mockResolvedValueOnce([...ACTIVE, INACTIVE]);
  render(<TourismResorts />);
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
  render(<TourismResorts />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Show inactive" }));
  await screen.findByText("Synthetic Charlie");
  await act(async () => first.resolve([]));
  expect(screen.getByText("Synthetic Charlie")).toBeInTheDocument();
});

test("empty states distinguish active-only from all resorts", async () => {
  fetchSanitationTourismResorts.mockResolvedValue([]);
  render(<TourismResorts />);
  expect(await screen.findByText("No active resorts are registered in the Tourism System.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show inactive" }));
  expect(await screen.findByText("No resorts are registered in the Tourism System.")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
});

test("error state shows the message and retries the same request", async () => {
  fetchSanitationTourismResorts
    .mockRejectedValueOnce(new Error("You do not have access to this module."))
    .mockResolvedValueOnce(ACTIVE);
  render(<TourismResorts />);
  expect(await screen.findByRole("alert")).toHaveTextContent("You do not have access to this module.");
  expect(screen.getByText(NOTE)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Synthetic Alpha Beach");
  expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2);
  expect(fetchSanitationTourismResorts).toHaveBeenLastCalledWith({ includeInactive: false });
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
});
