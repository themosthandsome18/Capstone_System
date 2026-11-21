import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true }
);
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({
  QRCodeSVG: ({ id, value, role, "aria-label": label }) => <svg id={id} data-value={value} role={role} aria-label={label} />,
}));
jest.mock("../../auth/AuthContext", () => ({
  useAuth: () => ({ role: "sanitation" }),
}));
jest.mock("../../shared/csvExport", () => ({
  datedCsvFilename: (name) => `${name}.csv`,
  exportCsv: jest.fn(),
}));
jest.mock("../services/sanitationApi", () => ({
  fetchOwnerTrackingCode: jest.fn(),
  resetOwnerTrackingCode: jest.fn(),
}));

import EstablishmentRecords from "./EstablishmentRecords";
import { fetchOwnerTrackingCode, resetOwnerTrackingCode } from "../services/sanitationApi";

// Synthetic code; the printout's QR must encode exactly this text.
const SLIP = {
  tracking_code: "MBN-7KQ4-XP2M",
  issued_at: "2026-11-22T09:00:00+08:00",
  issued_by: "Maria Santos",
  establishment: { id: 901 },
};

const BASE = {
  id: 901,
  business_name: "Print Proof Store",
  owner_name: "Print Owner",
  business_type: 17,
  business_type_name: "Drug Store",
  permit_size: "sp",
  permit_size_label: "SP",
  barangay: "Daungan",
  address: "Print Proof Address",
  contact_number: "09171234567",
  has_permit: true,
  permit_number: "SP-2026-0901",
  permit_issued_date: "2026-01-10",
  permit_expiry_date: "2026-12-31",
  compliance_status: "good_standing",
  compliance_status_label: "Good Standing",
  permit_status: "active",
  permit_status_label: "Active",
  latitude: null,
  longitude: null,
  remarks: "",
  open_complaints: 0,
  account_username: null,
};

const mockCtx = {
  establishments: [BASE],
  businessTypes: [],
  inspections: [],
  complaintData: { rows: [] },
  renewalData: { rows: [] },
  loading: false,
  error: "",
  createEstablishment: jest.fn(),
  updateEstablishment: jest.fn(),
  deleteEstablishment: jest.fn(),
  refreshEstablishments: jest.fn(),
};

jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => mockCtx,
}));

let printWindow;
let writtenHtml;

function fakePrintWindow() {
  printWindow = {
    document: {
      write: jest.fn((html) => {
        writtenHtml = html;
      }),
      close: jest.fn(),
    },
    focus: jest.fn(),
    print: jest.fn(),
  };
  return printWindow;
}

async function printRecord(overrides = {}, beforePrint) {
  mockCtx.establishments = [{ ...BASE, ...overrides }];
  render(<EstablishmentRecords />);

  const row = document.querySelector(".establishment-table-wrap tbody tr");
  fireEvent.click(within(row).getByTitle("View establishment"));
  const modal = screen.getByRole("dialog");
  beforePrint?.(modal);
  fireEvent.click(within(modal).getByRole("button", { name: /^Print$/ }));

  await waitFor(() => expect(printWindow.print).toHaveBeenCalledTimes(1));
  return new DOMParser().parseFromString(writtenHtml, "text/html");
}

function printedField(documentNode, label) {
  const box = [...documentNode.querySelectorAll(".grid .box")].find(
    (item) => item.querySelector("span")?.textContent === label
  );
  return box?.querySelector("strong")?.textContent;
}

function expectPermitNumberInBothLocations(documentNode, expected) {
  expect(documentNode.querySelector(".print-qr-permit strong")?.textContent).toBe(expected);
  expect(printedField(documentNode, "Permit Number")).toBe(expected);
}

beforeEach(() => {
  writtenHtml = "";
  fetchOwnerTrackingCode.mockResolvedValue(SLIP);
  jest.spyOn(window, "open").mockImplementation(() => fakePrintWindow());
});

afterEach(() => {
  cleanup();
  jest.restoreAllMocks();
});

test.each([
  ["margin-top", "24px"],
  ["break-inside", "avoid"],
  ["page-break-inside", "avoid"],
])("printed signatures use %s: %s in print media", async (property, expected) => {
  const documentNode = await printRecord();
  const style = document.createElement("style");
  style.textContent = documentNode.querySelector("style").textContent;
  document.head.appendChild(style);

  try {
    const printRules = [...style.sheet.cssRules].filter(
      (rule) => rule.media?.mediaText === "print"
    );
    const signatureRule = printRules
      .flatMap((rule) => [...rule.cssRules])
      .find((rule) => rule.selectorText === ".signatures");

    expect(signatureRule?.style.getPropertyValue(property)).toBe(expected);
    expect([...documentNode.querySelectorAll(".signatures .line")].map(
      (line) => line.textContent
    )).toEqual(["Prepared by", "Municipal Health Officer / Sanitary Inspector"]);
  } finally {
    style.remove();
  }
});

test("prints the exact stored permit number in both locations and the tracking-code QR", async () => {
  const documentNode = await printRecord({ permit_number: "SP-2026-0901" });

  expectPermitNumberInBothLocations(documentNode, "SP-2026-0901");
  expect(documentNode.querySelector(".print-qr-code svg")?.getAttribute("data-value")).toBe("MBN-7KQ4-XP2M");
  expect(documentNode.querySelector(".print-qr-url")).toBeNull();
  expect(printedField(documentNode, "Permit Status")).toBe("Active");
});

test.each([
  ["null", null],
  ["undefined", undefined],
  ["empty", ""],
  ["whitespace-only", "   "],
])("prints the missing-number text for a %s permit number even when the permit is active", async (_, value) => {
  const documentNode = await printRecord({
    has_permit: true,
    permit_number: value,
    permit_status: "active",
    permit_status_label: "Active",
  });

  expectPermitNumberInBothLocations(documentNode, "No permit number recorded");
  expect(printedField(documentNode, "Permit Status")).toBe("Active");
  // The tracking code does not depend on a permit number.
  expect(documentNode.querySelector(".print-qr-code svg")?.getAttribute("data-value")).toBe("MBN-7KQ4-XP2M");
  expect(documentNode.querySelector(".print-qr-url")).toBeNull();
});

test("uses the same missing-number text when has_permit is false", async () => {
  const documentNode = await printRecord({
    has_permit: false,
    permit_number: "",
    permit_status: "no_permit",
    permit_status_label: "No Permit",
  });

  expectPermitNumberInBothLocations(documentNode, "No permit number recorded");
  expect(printedField(documentNode, "Permit Status")).toBe("No Permit");
  expect(documentNode.querySelector(".print-qr-code svg")?.getAttribute("data-value")).toBe("MBN-7KQ4-XP2M");
});

test("preserves an HTML-sensitive nonblank permit number as text and escapes the output", async () => {
  const permitNumber = `SP-<&"'-2026`;
  const documentNode = await printRecord({ permit_number: permitNumber });

  expectPermitNumberInBothLocations(documentNode, permitNumber);
  expect(writtenHtml).toContain("SP-&lt;&amp;&quot;&#039;-2026");
  expect(writtenHtml).not.toContain(`<strong>${permitNumber}</strong>`);
  expect(documentNode.querySelector(".print-qr-code svg")).not.toBeNull();
  expect(writtenHtml).not.toContain("/verify-permit/");
});

test("print never copies a QR from the page; its QR is built from this record's tracking code", async () => {
  const decoy = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  decoy.id = "establishment-detail-qr-svg";
  decoy.setAttribute("data-value", "unrelated-record-value");
  try {
    const printed = await printRecord({}, () => document.body.prepend(decoy));
    expect(printed.querySelector(".print-qr-code svg")?.getAttribute("data-value")).toBe("MBN-7KQ4-XP2M");
    expect(fetchOwnerTrackingCode).toHaveBeenCalledWith(901);
  } finally { decoy.remove(); }
});

test("missing permit data still prints honestly, with no verification QR or public-page instructions", async () => {
  const printed = await printRecord({ permit_number: "", tracking_code_issued_at: "2026-10-01T00:00:00Z" });
  expect(printed.querySelector(".print-qr-details")?.textContent).not.toMatch(/Scan with a phone camera/);
  expect(printed.querySelector(".print-qr-url")).toBeNull();
  expect(fetchOwnerTrackingCode).toHaveBeenCalledTimes(1);
  expect(resetOwnerTrackingCode).not.toHaveBeenCalled();
});

test("print no longer describes the public verification page", async () => {
  const printed = await printRecord();
  expect(printed.querySelector(".print-qr-details")?.textContent).not.toMatch(/public verification page/);
  expect(printed.querySelector(".print-qr-details")?.textContent).not.toMatch(/compliance records/);
});

test("removing the on-screen verification QR does not affect the printed tracking-code QR", async () => {
  const printed = await printRecord({}, modal => modal.querySelector("svg#establishment-detail-qr-svg").remove());
  expect(printed.querySelector(".print-qr-code svg")?.getAttribute("data-value")).toBe("MBN-7KQ4-XP2M");
  expect(printed.querySelector(".print-qr-url")).toBeNull();
});

test("a stored permit number remains authoritative even with a legacy no-permit flag", async () => {
  const printed = await printRecord({ has_permit: false, permit_status: "no_permit", permit_status_label: "No Permit" });
  expectPermitNumberInBothLocations(printed, "SP-2026-0901");
  expect(printedField(printed, "Permit Status")).toBe("No Permit");
});


test("View exposes a labelled QR with the exact approved verification destination", async () => {
  await printRecord({}, modal => {
    const qr = within(modal).getByRole("img", { name: "Permit verification QR for SP-2026-0901" });
    expect(qr.getAttribute("data-value")).toBe(`${window.location.origin}/verify-permit/SP-2026-0901`);
    expect(within(modal).getByRole("link", { name: /Open Verification Page/ }).getAttribute("href")).toBe("/verify-permit/SP-2026-0901");
  });
});
