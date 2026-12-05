/**
 * One open renewal per establishment and permit type; Open / History views; filing never invents
 * a permit number or an expiry date; a countdown of zero reads "Expires today".
 */
import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import PermitRenewal from "./PermitRenewal";

const WATER = { id: 8, name: "Water Refilling Station",
  requirements: [{ id: 1, requirement_name: "Water Test", permit_size: "sp" }] };
const shop = (id, business_name, extra = {}) => ({
  id, business_name, business_type: WATER.id, business_type_name: WATER.name, permit_size: "sp",
  permit_number: `SP-2099-${id}`, permit_expiry_date: "2099-06-15", ...extra,
});
const BUSY = shop(701, "Busy Trading");
const FREE = shop(702, "Free Trading");
const BARE = shop(703, "Bare Trading", { permit_number: "", permit_expiry_date: null });
const row = (id, extra = {}) => ({
  id, renewal_id: `RNW-SYN-${id}`, establishment: BUSY.id, establishment_name: BUSY.business_name,
  owner_name: "Synthetic Owner", business_type_id: WATER.id, business_type_name: WATER.name,
  establishment_business_type: WATER.id, permit_size: "sp", permit_type: "Sanitary Permit",
  permit_number: "SP-2099-701", barangay: "Daungan", expiration_date: "2099-06-15",
  stage: "application_filed", stage_label: "Application Filed", progress: 33,
  submitted_requirements: [], remarks: "", released_at: null, ...extra,
});
const OPEN = row(1);
const LAPSED = row(2, { stage: "lapsed", stage_label: "Lapsed", establishment: 704, establishment_name: "Late Trading" });
const DONE = row(3, { stage: "released", stage_label: "Released", released_at: "2099-01-05",
  establishment: FREE.id, establishment_name: FREE.business_name, barangay: "Abo-abo" });

const mockCtx = { businessTypes: [WATER], loading: false, error: "", establishments: [], renewalData: null,
  refreshRenewalData: jest.fn(), createRenewal: jest.fn(), updateRenewal: jest.fn() };
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

function load(rows = [OPEN, LAPSED, DONE]) {
  mockCtx.renewalData = { rows, summary: {}, stageCounts: [
    { stage: "application_filed", label: "Application Filed", count: 1 },
    { stage: "released", label: "Released", count: 1 }], barangays: ["Daungan", "Abo-abo"] };
}
beforeEach(() => {
  mockCtx.establishments = [BUSY, FREE, BARE];
  load();
  mockCtx.refreshRenewalData.mockReset().mockResolvedValue(undefined);
  mockCtx.createRenewal.mockReset().mockResolvedValue({});
  mockCtx.updateRenewal.mockReset().mockResolvedValue({});
});

const table = () => within(screen.getByRole("table"));
const shownIds = () => table().queryAllByText(/^RNW-SYN-\d+$/).map((cell) => cell.textContent);
const view = (name) => screen.getByRole("button", { name: new RegExp(`^${name} \\(\\d+\\)$`) });
const form = () => document.querySelector(".renewal-form-modal");
const field = (label) => within(form()).queryByLabelText(label);
const choose = (establishment) => fireEvent.change(field("Establishment"), { target: { value: String(establishment.id) } });
const type = (label, value) => fireEvent.change(field(label), { target: { value } });
const submit = () => act(async () => { fireEvent.submit(form()); });
function startFiling(establishment) {
  render(<PermitRenewal />);
  fireEvent.click(screen.getByRole("button", { name: /New Renewal/ }));
  if (establishment) choose(establishment);
}
const listed = () => [...field("Establishment").options].filter((option) => option.value).map((option) => option.textContent);
const permitType = (value) => fireEvent.change(field("Permit Type"), { target: { value } });
const note = () => within(form()).queryByText(/already has a renewal in progress/);
const ALL_BUSY = "All establishments already have a renewal in progress.";

function refusal() {
  const error = new Error("Busy Trading already has an open Sanitary Permit renewal (RNW-SYN-1).");
  error.status = 409;
  error.details = { code: "renewal_already_open", detail: error.message, existing_renewal_id: "RNW-SYN-1", existing_renewal: 1 };
  return error;
}

// The safety net: the page's list does not hold the open renewal yet, so the server refuses.
describe("a second open renewal refused by the server", () => {
  test("shows the server's message and opens the existing renewal, fetched first", async () => {
    load([DONE]);
    mockCtx.refreshRenewalData.mockResolvedValue({ rows: [OPEN, DONE] });
    mockCtx.createRenewal.mockRejectedValue(refusal());
    startFiling(BUSY);
    await submit();
    expect(within(form()).getByText(/already has an open Sanitary Permit renewal \(RNW-SYN-1\)/)).toBeTruthy();
    await act(async () => { fireEvent.click(within(form()).getByRole("button", { name: "Open RNW-SYN-1" })); });
    expect(form()).toBeNull();
    expect(document.querySelector(".renewal-detail-modal").textContent).toContain("RNW-SYN-1");
  });

  test("says so when the existing renewal cannot be loaded", async () => {
    load([DONE]);
    mockCtx.refreshRenewalData.mockRejectedValue(new Error("Synthetic list failure"));
    mockCtx.createRenewal.mockRejectedValue(refusal());
    startFiling(BUSY);
    await submit();
    await act(async () => { fireEvent.click(within(form()).getByRole("button", { name: "Open RNW-SYN-1" })); });
    expect(within(form()).getByRole("alert").textContent).toMatch(/RNW-SYN-1 could not be loaded/);
  });

  test("any other refusal offers no such link", async () => {
    load([DONE]);
    mockCtx.createRenewal.mockRejectedValue(new Error("Synthetic other refusal"));
    startFiling(BUSY);
    await submit();
    expect(within(form()).getByText("Synthetic other refusal")).toBeTruthy();
    expect(within(form()).queryByRole("button", { name: /^Open RNW/ })).toBeNull();
  });
});

describe("the establishment list of a new renewal", () => {
  const LATE = shop(704, "Late Trading");

  test("leaves out establishments with a renewal in progress, Lapsed included", () => {
    mockCtx.establishments = [BUSY, FREE, BARE, LATE];
    startFiling();
    expect(listed()).toEqual(["Free Trading", "Bare Trading"]);
    expect(form().textContent).not.toContain("open renewal");
  });

  test("lists one again once its renewal is released", () => {
    load([row(1, { stage: "released", stage_label: "Released" })]);
    startFiling();
    expect(listed()).toEqual(["Busy Trading", "Free Trading", "Bare Trading"]);
  });

  test("is filtered again when the permit type changes", () => {
    load([OPEN, row(4, { permit_type: "Health Permit", establishment: FREE.id })]);
    startFiling();
    expect(listed()).toEqual(["Free Trading", "Bare Trading"]);
    permitType("Health Permit");
    expect(listed()).toEqual(["Busy Trading", "Bare Trading"]);
  });

  test("clears a choice the new permit type does not allow, and says why", () => {
    load([row(4, { permit_type: "Health Permit", establishment: FREE.id }), DONE]);
    startFiling(FREE);
    fireEvent.click(within(form()).getByText("Water Test"));
    expect(note()).toBeNull();
    permitType("Health Permit");
    expect(field("Establishment").value).toBe("");
    expect(note().textContent).toBe("Free Trading already has a renewal in progress (RNW-SYN-4). Open it from the Open list.");
    expect(within(form()).queryByText("Water Test")).toBeNull();
    choose(BUSY);
    expect(note()).toBeNull();
  });

  test("keeps a choice the new permit type allows", () => {
    startFiling(FREE);
    permitType("Health Permit");
    expect(field("Establishment").value).toBe(String(FREE.id));
    expect(note()).toBeNull();
  });

  test("says so when nobody is left to file for, instead of showing an empty list", () => {
    mockCtx.establishments = [BUSY, LATE];
    startFiling();
    expect(within(form()).getByText(ALL_BUSY)).toBeTruthy();
    expect(field("Establishment")).toBeNull();
    permitType("Health Permit");
    expect(within(form()).queryByText(ALL_BUSY)).toBeNull();
    expect(listed()).toEqual(["Busy Trading", "Late Trading"]);
  });
});

describe("Open and History", () => {
  test("Open is shown first: every stage but Released, Lapsed included", () => {
    render(<PermitRenewal />);
    expect(shownIds()).toEqual(["RNW-SYN-1", "RNW-SYN-2"]);
    expect(view("Open").textContent).toBe("Open (2)");
    expect(view("Open").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(view("History"));
    expect(shownIds()).toEqual(["RNW-SYN-3"]);
    expect(view("History").textContent).toBe("History (1)");
  });

  test("search and filters work in both views", () => {
    render(<PermitRenewal />);
    fireEvent.change(screen.getByPlaceholderText(/Search by ID/), { target: { value: "late" } });
    expect(shownIds()).toEqual(["RNW-SYN-2"]);
    fireEvent.click(view("History"));
    expect(shownIds()).toEqual([]);
    fireEvent.change(screen.getByPlaceholderText(/Search by ID/), { target: { value: "free" } });
    expect(shownIds()).toEqual(["RNW-SYN-3"]);
    fireEvent.change(screen.getByDisplayValue("All barangays"), { target: { value: "Daungan" } });
    expect(shownIds()).toEqual([]);
  });

  test("picking a stage goes to the view that holds it, and changing view drops a stage it cannot show", () => {
    render(<PermitRenewal />);
    fireEvent.click(document.querySelectorAll(".renewal-stage-tile")[1]);
    expect(shownIds()).toEqual(["RNW-SYN-3"]);
    fireEvent.click(view("Open"));
    expect(shownIds()).toEqual(["RNW-SYN-1", "RNW-SYN-2"]);
    expect(screen.getByDisplayValue("All renewal stages")).toBeTruthy();
    fireEvent.click(view("History"));
    fireEvent.change(screen.getByDisplayValue("All renewal stages"), { target: { value: "lapsed" } });
    expect(shownIds()).toEqual(["RNW-SYN-2"]);
  });

  test("a release says where the renewal went", async () => {
    mockCtx.updateRenewal.mockResolvedValue({ ...OPEN, stage: "released", stage_label: "Released" });
    render(<PermitRenewal />);
    await act(async () => { fireEvent.click(table().getAllByTitle("Mark as Released")[0]); });
    expect(screen.getByRole("status").textContent).toBe("Renewal RNW-SYN-1 released. It is now in History.");
  });
});

describe("filing never invents a value", () => {
  test("recorded values are used as they are, with nothing extra to type", async () => {
    startFiling(FREE);
    expect(field("Permit number")).toBeNull();
    expect(field("Permit expiry date")).toBeNull();
    await submit();
    expect(mockCtx.createRenewal.mock.calls[0][0]).toMatchObject({ permit_number: "SP-2099-702", expiration_date: "2099-06-15" });
  });

  test("missing values must be typed, with the reason shown, and filing waits for both", async () => {
    startFiling(BARE);
    expect(field("Permit number").required).toBe(true);
    expect(field("Permit expiry date").required).toBe(true);
    expect(within(form()).getByText(/has no permit number and expiry date on record/)).toBeTruthy();
    await submit();
    type("Permit number", "  LG-77  ");
    await submit();
    type("Permit number", "   ");
    type("Permit expiry date", "2099-09-09");
    await submit();
    expect(mockCtx.createRenewal).not.toHaveBeenCalled();
    expect(within(form()).getByRole("alert").textContent).toMatch(/permit number/i);
    type("Permit number", " LG-77 ");
    await submit();
    expect(mockCtx.createRenewal.mock.calls[0][0]).toMatchObject({ permit_number: "LG-77", expiration_date: "2099-09-09" });
  });

  test("only the missing value is asked for", async () => {
    mockCtx.establishments = [shop(705, "Half Trading", { permit_expiry_date: null })];
    startFiling({ id: 705 });
    expect(field("Permit number")).toBeNull();
    expect(within(form()).getByText(/has no permit expiry date on record/)).toBeTruthy();
    await submit();
    expect(mockCtx.createRenewal).not.toHaveBeenCalled();
    type("Permit expiry date", "2099-10-10");
    await submit();
    expect(mockCtx.createRenewal.mock.calls[0][0]).toMatchObject({ permit_number: "SP-2099-705", expiration_date: "2099-10-10" });
  });

  test("typed values do not follow to another establishment", () => {
    mockCtx.establishments = [BARE, shop(706, "Other Bare", { permit_number: "", permit_expiry_date: null })];
    startFiling(BARE);
    type("Permit number", "LG-77");
    type("Permit expiry date", "2099-09-09");
    choose({ id: 706 });
    expect([field("Permit number").value, field("Permit expiry date").value]).toEqual(["", ""]);
  });

  test("a Health Permit never borrows the sanitary permit's number or date", async () => {
    startFiling(FREE);
    fireEvent.change(field("Permit Type"), { target: { value: "Health Permit" } });
    expect(within(form()).getByText(/only the sanitary permit/)).toBeTruthy();
    expect([field("Permit number").value, field("Permit expiry date").value]).toEqual(["", ""]);
    await submit();
    expect(mockCtx.createRenewal).not.toHaveBeenCalled();
    type("Permit number", "HP-1");
    type("Permit expiry date", "2099-11-11");
    await submit();
    expect(mockCtx.createRenewal.mock.calls[0][0]).toMatchObject({ permit_type: "Health Permit", permit_number: "HP-1", expiration_date: "2099-11-11" });
  });
});

describe("a countdown of zero", () => {
  const today = () => {
    const now = new Date();
    return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
  };

  test.each(["application_filed", "lapsed"])("reads Expires today (%s)", async (stage) => {
    load([row(1, { stage, expiration_date: today() })]);
    render(<PermitRenewal />);
    const cells = within(table().getAllByRole("row")[1]).getAllByRole("cell").map((cell) => cell.textContent);
    expect(cells).toContain("Expires today");
    fireEvent.click(screen.getByTitle("View Full Details"));
    const info = document.querySelector(".renewal-detail-info").textContent;
    expect(info).toContain("Expires today");
    expect(document.querySelector(".renewal-detail-modal").textContent).not.toMatch(/\b0d|0 days overdue/);
    await waitFor(() => expect(mockCtx.updateRenewal).not.toHaveBeenCalled());
  });
});
