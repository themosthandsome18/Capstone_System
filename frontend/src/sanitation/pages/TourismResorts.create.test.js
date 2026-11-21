import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import {
  fetchSanitationTourismResorts,
  linkTourismResort,
  searchEstablishmentCandidates,
} from "../services/sanitationApi";

jest.mock("react-router-dom", () => require("../../../node_modules/react-router/dist/development/index.js"), { virtual: true });
jest.mock("../services/sanitationApi", () => ({
  fetchSanitationTourismResorts: jest.fn(),
  searchEstablishmentCandidates: jest.fn(),
  linkTourismResort: jest.fn(),
  unlinkTourismResort: jest.fn(),
}));
// The map picker (react-leaflet) and the Sitio picker are not under test here.
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("../components/SitioField", () => ({
  ...jest.requireActual("../components/SitioField"),
  __esModule: true,
  default: () => null,
}));
let mockCtx;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

global.TextEncoder = require("util").TextEncoder;
global.TextDecoder = require("util").TextDecoder;
const { MemoryRouter } = require("react-router-dom");
const TourismResorts = require("./TourismResorts").default;

const CONFIRM = "Linking does not issue a permit or indicate sanitary compliance.";
const CREATED_NOTICE = "Establishment created. Confirm the link below.";
const CREATED_LINK_FAILED =
  "The establishment was created and is in Establishment Records. You can link it here once the problem is resolved.";
const RESORT = { resort_id: 7, resort_name: "Synthetic Sunset Resort", type: "Beach Resort", location: "Synthetic Place", is_active: true, sanitation_establishment: null };
const CANDIDATES = [
  { id: 51, business_name: "Synthetic Sunset Beach", business_type: "Resort / Picnic Ground", barangay: "Abo-abo", permit_number: "SP-1", permit_status: "active", compliance_status: "good_standing", is_resort_type: true, linked_resort: null },
];
const CREATED = {
  id: 99, business_name: "Synthetic Sunset Resort", business_type: 18, business_type_name: "Resort / Picnic Ground",
  barangay: "Abo-abo", permit_number: "", permit_status: "no_permit", compliance_status: "not_yet_inspected",
};

function deferred() {
  let resolve;
  const promise = new Promise((res) => { resolve = res; });
  return { promise, resolve };
}

beforeEach(() => {
  jest.clearAllMocks();
  fetchSanitationTourismResorts.mockResolvedValue([RESORT]);
  searchEstablishmentCandidates.mockResolvedValue(CANDIDATES);
  mockCtx = {
    businessTypes: [
      { id: 18, name: "Resort / Picnic Ground", requirements: [] },
      { id: 17, name: "Drug Store", requirements: [] },
    ],
    barangays: [],
    establishments: [{ id: 3, business_name: "Existing Bakery" }],
    createEstablishment: jest.fn(),
    refreshEstablishments: jest.fn(() => Promise.resolve([])),
  };
});

async function openLinkModal() {
  render(<MemoryRouter><TourismResorts /></MemoryRouter>);
  const row = await screen.findByRole("row", { name: /Synthetic Sunset Resort/ });
  fireEvent.click(within(row).getByRole("button", { name: "Set up sanitation record" }));
  return screen.getByRole("dialog");
}

async function search(text, rows = CANDIDATES) {
  searchEstablishmentCandidates.mockResolvedValueOnce(rows);
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: text } });
  await waitFor(() => expect(searchEstablishmentCandidates).toHaveBeenLastCalledWith(text.trim()));
}

const createButton = () => screen.queryByRole("button", { name: "Create new establishment" });

async function openCreateForm() {
  await openLinkModal();
  await search("sunset");
  await waitFor(() => expect(createButton()).toBeEnabled());
  fireEvent.click(createButton());
  return screen.findByRole("dialog", { name: "Register New Establishment" }, { timeout: 10000 });
}

function fillRequired(form) {
  fireEvent.change(within(form).getByLabelText("Owner / Proprietor"), { target: { value: "Synthetic Owner" } });
  fireEvent.change(within(form).getByLabelText("Business Type"), { target: { value: "18" } });
  fireEvent.change(within(form).getByLabelText("Barangay"), { target: { value: "Abo-abo" } });
  fireEvent.change(within(form).getByLabelText("Complete Address"), { target: { value: "Synthetic Address" } });
}

test("Create new is offered only after a finished search of 2+ characters for the current text", async () => {
  await openLinkModal();
  expect(createButton()).toBeDisabled();
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: "s" } });
  await new Promise((resolve) => setTimeout(resolve, 450));
  expect(searchEstablishmentCandidates).not.toHaveBeenCalled();
  expect(createButton()).toBeDisabled();

  const pending = deferred();
  searchEstablishmentCandidates.mockReturnValueOnce(pending.promise);
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: "sun" } });
  await waitFor(() => expect(searchEstablishmentCandidates).toHaveBeenCalledWith("sun"));
  expect(screen.getByText("Searching...")).toBeInTheDocument();
  expect(createButton()).toBeDisabled();
  await act(async () => pending.resolve(CANDIDATES));
  expect(await screen.findByText("Synthetic Sunset Beach")).toBeInTheDocument();
  expect(createButton()).toBeEnabled();

  // New text: hidden until that search finishes; shown with the no-results state too.
  fireEvent.change(screen.getByLabelText(/Search establishments/), { target: { value: "zzz" } });
  expect(createButton()).toBeDisabled();
  searchEstablishmentCandidates.mockResolvedValueOnce([]);
  expect(await screen.findByText(/No matching establishment was found\./)).toBeInTheDocument();
  expect(createButton()).toBeEnabled();
  expect(createButton()).toHaveClass("tourism-action-quiet");
});

test("the form opens on top with only the business name pre-filled and the Tourism reference shown", async () => {
  const form = await openCreateForm();
  expect(screen.getByRole("dialog", { name: /Set up sanitation record/ })).toBeInTheDocument();
  expect(within(form).getByLabelText("Business Name")).toHaveValue("Synthetic Sunset Resort");
  expect(within(form).getByText("Synthetic Sunset Resort · Beach Resort · Synthetic Place")).toBeInTheDocument();
  expect(within(form).getByText("Name taken from the Tourism System. Edit it if the registered business name is different."))
    .toBeInTheDocument();
  for (const label of ["Owner / Proprietor", "Business Type", "Barangay", "Complete Address", "Contact Number", "Sanitary Permit Number"]) {
    expect(within(form).getByLabelText(label)).toHaveValue("");
  }
  expect(within(form).getByText("Sanitary Permit (optional)")).toBeInTheDocument();
  expect(mockCtx.refreshEstablishments).toHaveBeenCalledTimes(1);
});

test("validation errors match Establishment Records and nothing is created", async () => {
  const form = await openCreateForm();
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  expect(await within(form).findByRole("alert")).toHaveTextContent("Owner / proprietor is required.");
  expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
});

test("create sends exactly the Register New payload with no permit unless typed", async () => {
  mockCtx.createEstablishment.mockResolvedValueOnce(CREATED);
  const form = await openCreateForm();
  fillRequired(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  await waitFor(() => expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1));
  expect(mockCtx.createEstablishment).toHaveBeenCalledWith({
    business_name: "Synthetic Sunset Resort",
    owner_name: "Synthetic Owner",
    business_type: 18,
    barangay: "Abo-abo",
    address: "Synthetic Address",
    contact_number: "",
    latitude: null,
    longitude: null,
    has_permit: false,
    permit_number: "",
    permit_issued_date: null,
    permit_expiry_date: null,
    compliance_status: "not_yet_inspected",
    permit_status: "no_permit",
    sitio_reference: null,
    sitio: "",
  });
  expect(linkTourismResort).not.toHaveBeenCalled();
});

test("a duplicate-permit 400 is shown in the form, which stays open", async () => {
  mockCtx.createEstablishment.mockRejectedValueOnce(Object.assign(new Error("Sanitation API request failed."), {
    status: 400,
    details: { permit_number: ['Sanitary permit number "SP-2026-001" is already recorded for another establishment.'] },
  }));
  const form = await openCreateForm();
  fillRequired(form);
  fireEvent.change(within(form).getByLabelText("Sanitary Permit Number"), { target: { value: "SP-2026-001" } });
  fireEvent.change(within(form).getByLabelText("Date Issued"), { target: { value: "2026-01-10" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  expect(await within(form).findByRole("alert")).toHaveTextContent(
    'permit_number: Sanitary permit number "SP-2026-001" is already recorded for another establishment.');
  expect(mockCtx.createEstablishment.mock.calls[0][0]).toMatchObject({
    has_permit: true, permit_number: "SP-2026-001", permit_issued_date: "2026-01-10", permit_expiry_date: "2027-01-10",
  });
  expect(screen.getByRole("dialog", { name: "Register New Establishment" })).toBeInTheDocument();
  expect(linkTourismResort).not.toHaveBeenCalled();
});

test("exact-name duplicate warning is case/space-insensitive, never for similar names, and never blocks", async () => {
  mockCtx.establishments = [{ id: 4, business_name: "  synthetic   SUNSET resort " }, { id: 5, business_name: "Synthetic Sunset" }];
  mockCtx.createEstablishment.mockResolvedValueOnce(CREATED);
  const form = await openCreateForm();
  const warning = () => within(form).queryByText(/An establishment with this name already exists:/);
  expect(warning()).toHaveTextContent(
    "An establishment with this name already exists: synthetic SUNSET resort . Check the search results before creating another.".replace(/\s+/g, " "));
  fireEvent.change(within(form).getByLabelText("Business Name"), { target: { value: "Synthetic Sunset Resorts" } });
  expect(warning()).not.toBeInTheDocument();
  fireEvent.change(within(form).getByLabelText("Business Name"), { target: { value: "Synthetic Sunset Res" } });
  expect(warning()).not.toBeInTheDocument();
  fireEvent.change(within(form).getByLabelText("Business Name"), { target: { value: "synthetic sunset resort" } });
  expect(warning()).toBeInTheDocument();
  fillRequired(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  await waitFor(() => expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1));
});

test("after create the new record is preselected, unconfirmed, and linked only when staff confirm", async () => {
  mockCtx.createEstablishment.mockResolvedValueOnce(CREATED);
  const form = await openCreateForm();
  fillRequired(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Register New Establishment" })).not.toBeInTheDocument());
  expect(screen.getByText(CREATED_NOTICE)).toHaveAttribute("role", "status");
  const radio = screen.getByRole("radio", { name: "Synthetic Sunset Resort" });
  expect(radio).toBeChecked();
  expect(within(screen.getByRole("group", { name: "Establishments" })).getByText("Newly created")).toBeInTheDocument();
  const checkbox = screen.getByRole("checkbox", { name: CONFIRM });
  expect(checkbox).not.toBeChecked();
  expect(checkbox).toHaveFocus();
  expect(createButton()).not.toBeInTheDocument();
  expect(linkTourismResort).not.toHaveBeenCalled();

  linkTourismResort.mockResolvedValueOnce({ resort_id: 7, sanitation_establishment: { id: 99 } });
  fireEvent.click(checkbox);
  fireEvent.click(screen.getByRole("button", { name: "Link establishment" }));
  await waitFor(() => expect(linkTourismResort).toHaveBeenCalledTimes(1));
  expect(linkTourismResort).toHaveBeenCalledWith(7, 99);
  expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1);
});

test("a link failure after create explains, never retries or creates again, and keeps the record", async () => {
  mockCtx.createEstablishment.mockResolvedValueOnce(CREATED);
  const form = await openCreateForm();
  fillRequired(form);
  fireEvent.click(within(form).getByRole("button", { name: "Save & Register" }));
  await screen.findByText(CREATED_NOTICE);
  linkTourismResort.mockRejectedValueOnce(Object.assign(new Error("Sanitation API request failed."), {
    status: 409,
    details: { code: "resort_already_linked", detail: "This Tourism resort is already linked to another Sanitation establishment. Unlink it first." },
  }));
  fireEvent.click(screen.getByRole("checkbox", { name: CONFIRM }));
  fireEvent.click(screen.getByRole("button", { name: "Link establishment" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    `This Tourism resort is already linked to another Sanitation establishment. Unlink it first. ${CREATED_LINK_FAILED}`);
  await waitFor(() => expect(fetchSanitationTourismResorts).toHaveBeenCalledTimes(2));
  await new Promise((resolve) => setTimeout(resolve, 400));
  expect(linkTourismResort).toHaveBeenCalledTimes(1);
  expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("radio", { name: "Synthetic Sunset Resort" })).toBeChecked();
  expect(createButton()).not.toBeInTheDocument();
});

test("Cancel and Escape close only the form, create nothing, and return focus to Create new", async () => {
  let form = await openCreateForm();
  fireEvent.keyDown(within(form).getByLabelText("Business Name"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Register New Establishment" })).not.toBeInTheDocument());
  expect(screen.getByRole("dialog", { name: /Set up sanitation record/ })).toBeInTheDocument();
  expect(createButton()).toHaveFocus();

  fireEvent.click(createButton());
  form = await screen.findByRole("dialog", { name: "Register New Establishment" }, { timeout: 10000 });
  fireEvent.click(within(form).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Register New Establishment" })).not.toBeInTheDocument());
  expect(screen.getByRole("dialog", { name: /Set up sanitation record/ })).toBeInTheDocument();
  expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
  expect(createButton()).toBeInTheDocument();
});

test("the disabled Create new button shows its hint and does nothing when clicked", async () => {
  await openLinkModal();
  const button = createButton();
  const disabledHint = "Search first to make sure the establishment is not already registered.";
  expect(button).toBeDisabled();
  expect(screen.getByText(disabledHint)).toBeInTheDocument();
  expect(button).toHaveAttribute("aria-describedby", "tourism-create-hint");
  expect(screen.getByText(disabledHint)).toHaveAttribute("id", "tourism-create-hint");
  fireEvent.click(button);
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(screen.queryByRole("dialog", { name: "Register New Establishment" })).not.toBeInTheDocument();
  expect(mockCtx.createEstablishment).not.toHaveBeenCalled();

  await search("sunset");
  await screen.findByText("Synthetic Sunset Beach");
  expect(createButton()).toBeEnabled();
  expect(screen.getByText("Not found? You can create the establishment record here, then confirm the link."))
    .toHaveAttribute("id", "tourism-create-hint");
  expect(screen.queryByText(disabledHint)).not.toBeInTheDocument();
});
