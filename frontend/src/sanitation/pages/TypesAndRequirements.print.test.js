import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen } from "@testing-library/react";

let mockCtx;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));
const TypesAndRequirements = require("./TypesAndRequirements").default;

// Stored in an order that differs from the page's: the sheet must follow the page.
const STANDARD = ["Xerox copy of DTI/SEC/CDA", "Barangay Clearance of owner", "1x1 picture of owner and employees"];
function rows(typeId, extra) {
  let id = typeId * 100;
  return ["sp", "large"].flatMap((size) => [...[...STANDARD].reverse(), ...extra].map((name) => ({
    id: ++id, business_type: typeId, permit_size: size, requirement_name: name, is_required: true,
  })));
}

let sheet;
beforeEach(() => {
  mockCtx = {
    loading: false,
    error: "",
    businessTypes: [
      { id: 1, name: "Water Refilling Station", inspection_frequency: "monthly",
        requirements: rows(1, ["Bacteriological Test of Product Water", "Water Source <Permit> & Receipt"]) },
      { id: 2, name: "Resort / Picnic Ground", inspection_frequency: "quarterly", requirements: rows(2, ["Trained Lifeguard"]) },
      { id: 3, name: "Boatman", inspection_frequency: "annual", requirements: rows(3, []) },
    ],
  };
  sheet = { html: "", print: jest.fn(), focus: jest.fn(),
    document: { open: jest.fn(), write: jest.fn((html) => { sheet.html += html; }), close: jest.fn() } };
  jest.spyOn(window, "open").mockImplementation(() => sheet);
});
afterEach(() => jest.restoreAllMocks());

const printButton = () => screen.getByRole("button", { name: "Print requirements" });
const choose = (name) => fireEvent.click(screen.getByRole("button", { name: new RegExp(name) }));
function printed() {
  fireEvent.click(printButton());
  return new DOMParser().parseFromString(sheet.html, "text/html");
}
const section = (page, heading) =>
  [...page.querySelectorAll("section")].find((node) => node.querySelector("h4")?.textContent === heading);
const items = (node) => [...node.querySelectorAll("ol > li")].map((li) => li.querySelector(".name").textContent);

test("the selected type's panel header has a named Print requirements button", () => {
  render(<TypesAndRequirements />);
  const title = screen.getByRole("heading", { level: 2, name: "Water Refilling Station" });
  expect(printButton()).toHaveAttribute("type", "button");
  expect(title.closest(".checklist-top")).toContainElement(printButton());
});

test("the sheet carries the office header, title, type and inspection frequency", () => {
  render(<TypesAndRequirements />);
  const page = printed();
  expect(window.open).toHaveBeenCalledTimes(1);
  expect(sheet.print).toHaveBeenCalledTimes(1);
  expect([...page.querySelector(".office").children].map((node) => node.textContent)).toEqual(
    ["Republic of the Philippines", "Province of Quezon", "Mauban Municipal Health Office", "Sanitary Section"]);
  expect(page.querySelector("h2").textContent).toBe("Sanitary Permit Requirements");
  expect(page.querySelector("h3").textContent).toBe("Water Refilling Station");
  expect(page.body.textContent).toContain("Inspection frequency: Monthly");
  expect(page.querySelector("footer").textContent).toMatch(/^Printed \w+ \d{2}, \d{4}$/);
  expect(page.title).toBe("Sanitary Permit Requirements - Water Refilling Station");
  expect(sheet.html).toContain("size: A4 portrait");
});

test("every standard and additional requirement is listed in the page's order, each with an empty box", () => {
  render(<TypesAndRequirements />);
  const page = printed();
  expect(items(section(page, "Standard Requirements"))).toEqual(STANDARD);
  expect(items(section(page, "Additional Requirements for Water Refilling Station"))).toEqual(
    ["Bacteriological Test of Product Water", "Water Source <Permit> & Receipt"]);
  const all = [...page.querySelectorAll("ol > li")];
  expect(all).toHaveLength(5);
  for (const li of all) expect(li.querySelector(".box").textContent).toBe("☐");
});

test("names are printed as text, never as markup", () => {
  render(<TypesAndRequirements />);
  printed();
  expect(sheet.html).toContain("Water Source &lt;Permit&gt; &amp; Receipt");
  expect(sheet.html).not.toContain("<Permit>");
});

test("the on-screen Auto-applied note is not printed", () => {
  render(<TypesAndRequirements />);
  printed();
  expect(sheet.html).not.toMatch(/auto-applied|automatically loaded/i);
});

test("a type without additional requirements prints no additional section", () => {
  render(<TypesAndRequirements />);
  choose("Boatman");
  const page = printed();
  expect(page.querySelector("h3").textContent).toBe("Boatman");
  expect(page.body.textContent).toContain("Inspection frequency: Annual");
  expect(page.querySelectorAll("section")).toHaveLength(1);
  expect(sheet.html).not.toContain("Additional Requirements");
  expect(items(section(page, "Standard Requirements"))).toEqual(STANDARD);
});

test("switching the type prints the newly chosen type only", () => {
  render(<TypesAndRequirements />);
  choose("Resort / Picnic Ground");
  const page = printed();
  expect(page.querySelector("h3").textContent).toBe("Resort / Picnic Ground");
  expect(page.body.textContent).toContain("Inspection frequency: Quarterly");
  expect(items(section(page, "Additional Requirements for Resort / Picnic Ground"))).toEqual(["Trained Lifeguard"]);
  expect(page.body.textContent).not.toContain("Water Refilling Station");
  expect(page.body.textContent).not.toContain("Bacteriological");
});

test("a blocked print window is explained, and the page is otherwise unchanged", () => {
  window.open.mockImplementation(() => null);
  render(<TypesAndRequirements />);
  fireEvent.click(printButton());
  expect(screen.getByRole("alert")).toHaveTextContent("The browser blocked the print window. Allow pop-ups and try again.");
  expect(screen.getByText(/these 5 requirements are automatically loaded/)).toBeInTheDocument();
  // The message belongs to that attempt: choosing another type clears it.
  choose("Boatman");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("without a business type there is nothing to print", () => {
  mockCtx.businessTypes = [];
  render(<TypesAndRequirements />);
  expect(screen.queryByRole("button", { name: "Print requirements" })).toBeNull();
});
