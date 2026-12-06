/**
 * The right-hand record panel of the GIS map: blocks flow in normal order (no overlap), the selected record is
 * shown once (highlighted in the list, with its action), and the list items are compact buttons.
 * Structure and classes are asserted, not pixels; Leaflet itself is replaced.
 */
import React from "react";
import "@testing-library/jest-dom";
import fs from "fs";
import path from "path";
import { fireEvent, render, screen, within } from "@testing-library/react";
import SanitaryGISMap from "./SanitaryGISMap";
import { fetchHouseholdRecords } from "../services/sanitationApi";

const mockMap = { stop: jest.fn(), flyTo: jest.fn(), fitBounds: jest.fn(), setView: jest.fn() };
const mockNavigate = jest.fn();
let mockHouseholds;
let mockEstablishments;

jest.mock("react-router-dom", () => ({ useLocation: () => ({ state: null }), useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="map-container">{children}</div>,
  TileLayer: () => null,
  GeoJSON: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  Marker: ({ position, title }) => <div data-testid="map-marker" data-position={JSON.stringify(position)} title={title} />,
  useMap: () => mockMap,
}));
jest.mock("../services/sanitationApi", () => ({ fetchHouseholdRecords: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
    reloadHouseholds: jest.fn(), householdRecords: mockHouseholds, establishments: mockEstablishments,
    complaintData: null, barangays: [], householdDashboardData: { summary: {}, riskByBarangay: [] },
    loading: false, error: null, refreshData: jest.fn(), refreshComplaintData: jest.fn(),
    createHousehold: jest.fn(), updateHousehold: jest.fn(),
  }),
}));

const house = (id, barangay, status) => ({
  id, household_code: `HH-${id}`, household_head: `Head ${id}`, barangay, status,
  latitude: 14.15 + id / 1000, longitude: 121.7 + id / 1000 });
const shop = (id, name, status) => ({
  id, business_name: name, business_type_name: "Water Refilling Station", barangay: "San Roque",
  compliance_status: status, latitude: 14.15 + id / 1000, longitude: 121.7 + id / 1000 });

beforeEach(() => {
  mockNavigate.mockReset();
  Element.prototype.scrollIntoView = jest.fn();
  mockEstablishments = [shop(1, "Alpha Shop", "violation"), shop(2, "Bravo Shop", "good_standing")];
  mockHouseholds = [
    house(1, "San Roque", "violation"), house(2, "San Roque", "violation"), house(3, "San Roque", "for_completion"),
    house(4, "San Isidro", "for_completion"),
  ];
  fetchHouseholdRecords.mockReset();
  fetchHouseholdRecords.mockImplementation(async () => mockHouseholds);
});

async function households() {
  render(<SanitaryGISMap />);
  fireEvent.click(screen.getByRole("button", { name: "Households" }));
  await screen.findByText("Total Households");
}
const pickBarangay = (name) => fireEvent.change(screen.getByLabelText("Barangay:"), { target: { value: name } });
const aside = () => document.querySelector(".gis-side");
const list = () => within(document.querySelector(".gis-list"));
const row = (name) => list().getByRole("button", { name: new RegExp(name) });
const summary = () => screen.getByRole("region", { name: "Household status of the selected barangay" });
const before = (a, b) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("the panel's own CSS", () => {
  const css = fs.readFileSync(path.join(__dirname, "..", "Sanitation_index.css"), "utf8");
  const bodies = (selector) => [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((match) => match[1].split(",").map((part) => part.trim()).includes(selector))
    .map((match) => match[2]);
  const flowing = [".gis-side", ".gis-side-title", ".gis-barangay-summary", ".gis-barangay-summary-head", ".gis-list", ".gis-row", ".gis-item", ".gis-row-open", ".gis-band-largest"];

  test.each(flowing)("%s has no negative margin, absolute positioning or fixed height", (selector) => {
    for (const body of bodies(selector)) {
      expect(body).not.toMatch(/margin[a-z-]*:[^;]*-\d/);
      expect(body).not.toMatch(/position:\s*(absolute|fixed)/);
      expect(body).not.toMatch(/(^|[;\s])height:\s*\d/);
    }
  });

  test("the old selected-card rule, whose negative margin caused the overlap, is gone", () => {
    expect(bodies(".gis-selected-card")).toEqual([]);
  });

  test("the title has a small bottom margin and the panel scrolls on its own", () => {
    const margin = bodies(".gis-side-title").join(";").match(/margin:\s*0 0 (\d+)px/);
    expect(Number(margin[1])).toBeLessThanOrEqual(20);
    expect(bodies(".gis-side").join(";")).toMatch(/overflow-y:\s*auto/);
  });
});

describe("the Households panel", () => {
  test("blocks follow in normal order: title with count, barangay summary, list", async () => {
    await households();
    pickBarangay("San Roque");
    const kids = [...aside().children].map((el) => el.className || el.tagName);
    expect(kids).toEqual(["gis-side-title", "gis-barangay-summary", "gis-list"]);
    const title = aside().querySelector(".gis-side-title");
    expect(title).toHaveTextContent("Household Records");
    expect(title.querySelector(".gis-side-count")).toHaveTextContent(String(document.querySelectorAll(".gis-list .gis-item").length));
  });

  test("the summary reads: title and Clear selection on one row, bar, 3-row legend, total, largest", async () => {
    await households();
    pickBarangay("San Roque");
    const box = summary();
    const head = box.querySelector(".gis-barangay-summary-head");
    expect(within(head).getByRole("heading", { name: "Brgy. San Roque" })).toBeInTheDocument();
    expect(within(head).getByRole("button", { name: "Clear selection" })).toHaveClass("gis-ghost-button");
    const bar = box.querySelector(".gis-band-bar");
    const legend = box.querySelector("ul");
    const total = within(box).getByText("Total: 3 households");
    const largest = within(box).getByText("Needs Assistance is the largest: 2 of 3 (67%)");
    expect(largest).toHaveClass("gis-band-largest");
    expect([head, bar, legend, total, largest].every((el, i, all) => i === 0 || before(all[i - 1], el))).toBe(true);
    const rows = [...legend.querySelectorAll("li")];
    expect(rows).toHaveLength(3);
    for (const li of rows) {
      expect([...li.children].map((el) => el.tagName)).toEqual(["I", "SPAN", "STRONG", "SPAN"]);
    }
    expect(rows[0]).toHaveTextContent("Needs Assistance2 (67%)");
  });

  test("an unknown status is a separate row only when there is one", async () => {
    await households();
    pickBarangay("San Roque");
    expect(summary().querySelectorAll("li")).toHaveLength(3);
  });

  test("with an unknown status the summary adds a fourth row and its note after the largest line", async () => {
    mockHouseholds = [house(1, "San Roque", "violation"), house(2, "San Roque", "mystery")];
    await households();
    pickBarangay("San Roque");
    expect(summary().querySelectorAll("li")).toHaveLength(4);
    const note = within(summary()).getByText(/shown with the green band/);
    expect(note).toHaveClass("gis-band-note");
    expect(before(summary().querySelector(".gis-band-largest"), note)).toBe(true);
  });

  test("Clear selection clears the barangay and removes the summary", async () => {
    await households();
    pickBarangay("San Roque");
    fireEvent.click(within(summary()).getByRole("button", { name: "Clear selection" }));
    expect(screen.getByLabelText("Barangay:")).toHaveValue("All Barangays");
    expect(screen.queryByRole("region", { name: "Household status of the selected barangay" })).toBeNull();
    expect(aside().querySelector(".gis-side-title")).toHaveTextContent("Household Records");
  });

  test("the selected household is shown once: highlighted in the list, no separate card", async () => {
    await households();
    pickBarangay("San Roque");
    fireEvent.click(row("Head 2"));
    expect(document.querySelector(".gis-selected-card")).toBeNull();
    expect(within(aside()).getAllByText("Head 2")).toHaveLength(1);
    expect(row("Head 2")).toHaveAttribute("aria-current", "true");
    expect(row("Head 2")).toHaveClass("active");
    expect(aside().querySelectorAll('[aria-current="true"]')).toHaveLength(1);
    fireEvent.click(row("Head 3"));
    expect(row("Head 2")).not.toHaveAttribute("aria-current");
    expect(row("Head 3")).toHaveAttribute("aria-current", "true");
  });

  test("the selected row is brought into view in the side panel's own scroll, never the page", async () => {
    await households();
    pickBarangay("San Roque");
    Element.prototype.scrollIntoView.mockClear();
    const box = (top, bottom) => ({ top, bottom, left: 0, right: 10, width: 10, height: bottom - top, x: 0, y: top });
    const rect = jest.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function measure() {
      if (this.classList?.contains("gis-side")) return box(100, 400);
      if (this.getAttribute?.("aria-current") === "true") return box(600, 650);
      return box(0, 0);
    });
    const panel = document.querySelector(".gis-side");
    const before = panel.scrollTop;
    fireEvent.click(row("Head 3"));
    expect(panel.scrollTop).toBeGreaterThan(before);
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled();
    rect.mockRestore();
  });

  test("Open profile is reachable for the selected household, and only for it", async () => {
    await households();
    pickBarangay("San Roque");
    fireEvent.click(row("Head 2"));
    const open = within(document.querySelector(".gis-list")).getAllByRole("button", { name: "Open profile" });
    expect(open).toHaveLength(1);
    expect(open[0].closest(".gis-row")).toContainElement(row("Head 2"));
    fireEvent.click(open[0]);
    expect(mockNavigate).toHaveBeenCalledWith("/sanitation/households?household=2");
  });

  test("a row: name on one line, 'HH-… · Brgy. …' below, a status pill; it is a named button", async () => {
    await households();
    pickBarangay("San Roque");
    const button = row("Head 3");
    expect(button.tagName).toBe("BUTTON");
    expect(button.querySelector("strong.gis-item-name")).toHaveTextContent("Head 3");
    expect(button.querySelector("small.gis-item-meta")).toHaveTextContent("HH-3 · Brgy. San Roque");
    expect(button.querySelector(".status-pill")).toHaveTextContent("For Compliance");
    expect(button.querySelector(".dot")).toBeInTheDocument();
  });
});

describe("the Establishments panel (same component)", () => {
  test("same row structure, selected once with its own action, no duplicate card", async () => {
    render(<SanitaryGISMap />);
    const button = list().getByRole("button", { name: /Bravo Shop/ });
    fireEvent.click(button);
    expect(document.querySelector(".gis-selected-card")).toBeNull();
    expect(within(aside()).getAllByText("Bravo Shop")).toHaveLength(1);
    expect(button).toHaveAttribute("aria-current", "true");
    expect(button.querySelector("strong.gis-item-name")).toHaveTextContent("Bravo Shop");
    expect(button.querySelector("small.gis-item-meta")).toHaveTextContent("Water Refilling Station · Brgy. San Roque");
    expect(button.querySelector(".status-pill")).toHaveTextContent("Good Standing");
    fireEvent.click(within(document.querySelector(".gis-list")).getByRole("button", { name: "Open details" }));
    expect(mockNavigate).toHaveBeenCalledWith("/sanitation/establishments?establishment=2");
    expect(aside().querySelector(".gis-side-title")).toHaveTextContent("Establishment Records");
  });
});
