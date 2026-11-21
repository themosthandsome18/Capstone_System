import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import {
  fetchSanitationTourismResorts,
  linkTourismResort,
  searchEstablishmentCandidates,
  unlinkTourismResort,
} from "../services/sanitationApi";

jest.mock("react-router-dom", () => require("../../../node_modules/react-router/dist/development/index.js"), { virtual: true });
jest.mock("../services/sanitationApi", () => ({
  fetchSanitationTourismResorts: jest.fn(),
  searchEstablishmentCandidates: jest.fn(),
  linkTourismResort: jest.fn(),
  unlinkTourismResort: jest.fn(),
}));

global.TextEncoder = require("util").TextEncoder;
global.TextDecoder = require("util").TextDecoder;
const { MemoryRouter, Route, Routes, useLocation } = require("react-router-dom");
const TourismResorts = require("./TourismResorts").default;

const CONFIRM = "Linking does not issue a permit or indicate sanitary compliance.";
const LINKED_SUMMARY = { id: 41, business_name: "Synthetic Cove Est", compliance_status: "violation", permit_status: "suspended", linked_at: "2026-11-21T10:00:00+08:00" };
const UNLINKED = { resort_id: 7, resort_name: "Synthetic Sunset Resort", type: "Beach Resort", location: "Synthetic", is_active: true, sanitation_establishment: null };
const LINKED = { resort_id: 8, resort_name: "Synthetic Cove Resort", type: "Cove Resort", location: "Synthetic", is_active: true, sanitation_establishment: LINKED_SUMMARY };
const CANDIDATES = [
  { id: 51, business_name: "Synthetic Sunset Beach", business_type: "Resort / Picnic Ground", barangay: "Abo-abo", permit_number: "SP-1", permit_status: "active", compliance_status: "good_standing", is_resort_type: true, linked_resort: null },
  { id: 52, business_name: "Synthetic Sunset Pharmacy", business_type: "Drug Store", barangay: "Daungan", permit_number: "", permit_status: "no_permit", compliance_status: "no_permit", is_resort_type: false, linked_resort: null },
  { id: 53, business_name: "Synthetic Sunset Pool", business_type: "Pool / Resort", barangay: "Abo-abo", permit_number: "LG-2", permit_status: "active", compliance_status: "good_standing", is_resort_type: true, linked_resort: { resort_id: 9, resort_name: "Other Resort" } },
];

function conflict(code, detail, status = 409) {
  return Object.assign(new Error("Sanitation API request failed."), { status, details: { code, detail } });
}

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname + location.search}</p>;
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/sanitation/tourism-resorts"]}>
      <Routes>
        <Route path="/sanitation/tourism-resorts" element={<TourismResorts />} />
        <Route path="/sanitation/establishments" element={<LocationProbe />} />
      </Routes>
    </MemoryRouter>
  );
}

async function openLinkModal() {
  renderPage();
  const row = (await screen.findByText("Synthetic Sunset Resort")).closest("tr");
  const opener = within(row).getByRole("button", { name: "Set up sanitation record" });
  opener.focus();
  fireEvent.click(opener);
  return { dialog: screen.getByRole("dialog"), opener };
}

async function searchAndWait(text, rows = CANDIDATES) {
  searchEstablishmentCandidates.mockResolvedValueOnce(rows);
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: text } });
  await waitFor(() => expect(searchEstablishmentCandidates).toHaveBeenCalledWith(text.trim()));
  if (rows.length) await screen.findByText(rows[0].business_name);
}

beforeEach(() => {
  jest.clearAllMocks();
  fetchSanitationTourismResorts.mockResolvedValue([UNLINKED, LINKED]);
});

test("linked and unlinked rows show sanitation record, permit status and actions", async () => {
  renderPage();
  const linkedRow = (await screen.findByText("Synthetic Cove Resort")).closest("tr");
  const cells = within(linkedRow).getAllByRole("cell").map((cell) => cell.textContent);
  expect(cells.slice(4)).toEqual(["Linked: Synthetic Cove Est", "Suspended", "View sanitation record"]);
  expect(within(linkedRow).getByText("Suspended")).toHaveClass("permit-status", "suspended");
  const unlinkedRow = screen.getByText("Synthetic Sunset Resort").closest("tr");
  expect(within(unlinkedRow).getAllByRole("cell").map((cell) => cell.textContent).slice(4))
    .toEqual(["Not linked", "None", "Set up sanitation record"]);
});

test("modal opens with focus in the search box; no search below 2 characters", async () => {
  await openLinkModal();
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(within(dialog).getByRole("heading")).toHaveTextContent("Set up sanitation record for Synthetic Sunset Resort");
  expect(within(dialog).getByText("Search for the existing Sanitation establishment that is this resort, then confirm the link.")).toBeInTheDocument();
  const input = screen.getByLabelText(/Search establishments/);
  expect(input).toHaveFocus();
  expect(screen.getByText("Type at least 2 characters to search.")).toBeInTheDocument();
  fireEvent.change(input, { target: { value: " s " } });
  await new Promise((resolve) => setTimeout(resolve, 450));
  expect(searchEstablishmentCandidates).not.toHaveBeenCalled();
});

test("search is debounced and a stale response never overwrites a newer one", async () => {
  await openLinkModal();
  const first = { resolve: null };
  searchEstablishmentCandidates
    .mockImplementationOnce(() => new Promise((resolve) => { first.resolve = resolve; }))
    .mockResolvedValueOnce([CANDIDATES[0]]);
  const input = screen.getByLabelText(/Search establishments/);
  fireEvent.change(input, { target: { value: "su" } });
  fireEvent.change(input, { target: { value: "sun" } });
  await waitFor(() => expect(searchEstablishmentCandidates).toHaveBeenCalledTimes(1));
  expect(searchEstablishmentCandidates).toHaveBeenLastCalledWith("sun"); // "su" was debounced away
  fireEvent.change(input, { target: { value: "suns" } });
  await waitFor(() => expect(searchEstablishmentCandidates).toHaveBeenCalledTimes(2));
  await screen.findByText("Synthetic Sunset Beach");
  await act(async () => first.resolve([CANDIDATES[1]]));
  expect(screen.queryByText("Synthetic Sunset Pharmacy")).not.toBeInTheDocument();
  expect(screen.getByText("Synthetic Sunset Beach")).toBeInTheDocument();
});

test("results, disabled already-linked row, empty and error states", async () => {
  await openLinkModal();
  await searchAndWait("sunset");
  expect(screen.getByText(/Drug Store · Daungan · No permit number/)).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Synthetic Sunset Pool" })).toBeDisabled();
  expect(screen.getByText("Already linked to Other Resort")).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Synthetic Sunset Beach" })).toBeEnabled();
  await searchAndWait("nothing", []);
  expect(await screen.findByText(/No matching establishment was found\. Check the spelling, or search by permit number\. If it is not registered yet, you can create it below\./)).toBeInTheDocument();
  searchEstablishmentCandidates.mockRejectedValueOnce(Object.assign(new Error("x"), { details: { detail: "Search exploded." } }));
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: "boom" } });
  expect(await screen.findByText("Search exploded.")).toBeInTheDocument();
});

test("inline validation blocks the API: no selection, then unticked confirmation", async () => {
  await openLinkModal();
  fireEvent.click(screen.getByRole("button", { name: "Link establishment" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Choose an establishment first");
  await searchAndWait("sunset");
  fireEvent.click(screen.getByRole("radio", { name: "Synthetic Sunset Beach" }));
  fireEvent.click(screen.getByRole("button", { name: "Link establishment" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Confirm the statement above to continue");
  expect(linkTourismResort).not.toHaveBeenCalled();
});

test("soft non-resort warning does not block linking; link sends exactly the ids then refreshes", async () => {
  await openLinkModal();
  await searchAndWait("sunset");
  expect(screen.queryByText(/not a resort-type business/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("radio", { name: "Synthetic Sunset Pharmacy" }));
  expect(screen.getByText("This establishment is not a resort-type business. Make sure it is the same business as Synthetic Sunset Resort."))
    .toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: CONFIRM }));
  linkTourismResort.mockResolvedValueOnce({ resort_id: 7, sanitation_establishment: { id: 52 } });
  fetchSanitationTourismResorts.mockResolvedValueOnce([{ ...UNLINKED, sanitation_establishment: { ...LINKED_SUMMARY, id: 52, business_name: "Synthetic Sunset Pharmacy" } }, LINKED]);
  fireEvent.click(screen.getByRole("button", { name: "Link establishment" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(linkTourismResort).toHaveBeenCalledTimes(1);
  expect(linkTourismResort).toHaveBeenCalledWith(7, 52);
  expect(await screen.findByText("Linked: Synthetic Sunset Pharmacy")).toBeInTheDocument();
  expect(screen.getByText("Linked Synthetic Sunset Pharmacy to Synthetic Sunset Resort.")).toBeInTheDocument();
  expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2);
});

test("409 keeps the modal open with the server's text, refreshes data; double submit is prevented", async () => {
  await openLinkModal();
  await searchAndWait("sunset");
  fireEvent.click(screen.getByRole("radio", { name: "Synthetic Sunset Beach" }));
  fireEvent.click(screen.getByRole("checkbox", { name: CONFIRM }));
  let reject;
  linkTourismResort.mockImplementationOnce(() => new Promise((_, rej) => { reject = rej; }));
  searchEstablishmentCandidates.mockResolvedValue(CANDIDATES);
  const submit = screen.getByRole("button", { name: "Link establishment" });
  fireEvent.click(submit);
  fireEvent.click(submit);
  fireEvent.submit(screen.getByRole("dialog"));
  expect(linkTourismResort).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Linking..." })).toBeDisabled();
  await act(async () => reject(conflict("resort_already_linked",
    "This Tourism resort is already linked to another Sanitation establishment. Unlink it first.")));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("This Tourism resort is already linked to another Sanitation establishment. Unlink it first.");
  await waitFor(() => expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2));
  expect(screen.getByRole("button", { name: "Link establishment" })).toBeEnabled();
});

test("Escape and Cancel close the modal and return focus to the opener", async () => {
  const { opener } = await openLinkModal();
  fireEvent.keyDown(screen.getByLabelText(/Search establishments/), { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
  fireEvent.click(opener);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(linkTourismResort).not.toHaveBeenCalled();
});

test("unlink asks for confirmation, sends only the resort, then refreshes", async () => {
  renderPage();
  const row = (await screen.findByText("Synthetic Cove Resort")).closest("tr");
  fireEvent.click(within(row).getByRole("button", { name: "More actions for Synthetic Cove Resort" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Unlink" }));
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveTextContent(
    "Unlink Synthetic Cove Est from Synthetic Cove Resort? The establishment's inspections, permits and history are not changed.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(unlinkTourismResort).not.toHaveBeenCalled();
  fireEvent.click(within(row).getByRole("button", { name: "More actions for Synthetic Cove Resort" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Unlink" }));
  unlinkTourismResort.mockResolvedValueOnce({ resort_id: 8, sanitation_establishment: null });
  fetchSanitationTourismResorts.mockResolvedValueOnce([UNLINKED, { ...LINKED, sanitation_establishment: null }]);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Unlink" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(unlinkTourismResort).toHaveBeenCalledWith(8);
  expect(screen.getByText("Unlinked Synthetic Cove Est from Synthetic Cove Resort.")).toBeInTheDocument();
  await waitFor(() => expect(screen.getAllByText("Not linked")).toHaveLength(2));
});

test("unlink 409 not_linked shows the message and refreshes", async () => {
  renderPage();
  const row = (await screen.findByText("Synthetic Cove Resort")).closest("tr");
  fireEvent.click(within(row).getByRole("button", { name: "More actions for Synthetic Cove Resort" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Unlink" }));
  unlinkTourismResort.mockRejectedValueOnce(conflict("not_linked", "This Tourism resort is not linked to a Sanitation establishment."));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Unlink" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This Tourism resort is not linked to a Sanitation establishment.");
  await waitFor(() => expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2));
});

test("View sanitation record opens the linked establishment's record", async () => {
  renderPage();
  const row = (await screen.findByText("Synthetic Cove Resort")).closest("tr");
  fireEvent.click(within(row).getByRole("button", { name: "View sanitation record" }));
  expect(await screen.findByTestId("location"))
    .toHaveTextContent("/sanitation/establishments?search=Synthetic%20Cove%20Est&establishment=41");
});
