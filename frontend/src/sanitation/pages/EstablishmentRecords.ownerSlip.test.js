/**
 * Owner's Slip: since SAN-25b the tracking code is printed as part of the
 * establishment's single Print (see EstablishmentRecords.trackingPrint.test.js).
 * The separate "Print Owner's Slip" action is gone.
 */
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true }
);
jest.mock("../../shared/LocationPicker", () => () => null);
jest.mock("qrcode.react", () => ({ QRCodeSVG: () => null }));
// The detail view now loads the private front photo; keep this suite offline.
// Plain functions: these stay in place when Jest resets mocks between tests.
jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: () => Promise.resolve(null),
  uploadFrontPhoto: () => Promise.resolve(false),
  validatePhotoFile: () => {},
}));
jest.mock("../../shared/csvExport", () => ({
  datedCsvFilename: (name) => `${name}.csv`,
  exportCsv: jest.fn(),
}));

const mockAuth = { role: "sanitation" };
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => mockAuth }));

jest.mock("../services/sanitationApi", () => ({
  fetchOwnerTrackingCode: jest.fn(),
  resetOwnerTrackingCode: jest.fn(),
}));

import EstablishmentRecords from "./EstablishmentRecords";
import { fetchOwnerTrackingCode, resetOwnerTrackingCode } from "../services/sanitationApi";
import { ownerSlipStatusText, trackingCodeSectionHtml } from "../utils/ownerSlip";

const BASE = {
  id: 701,
  business_name: "Aling Nena Carinderia",
  owner_name: "Nena Santos",
  business_type: 11,
  business_type_name: "Restaurant / Food Establishment",
  permit_size: "sp",
  permit_size_label: "SP",
  barangay: "Daungan",
  address: "Purok 1",
  contact_number: "09171234567",
  has_permit: true,
  permit_number: "SP-2026-0101",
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
  tracking_code_issued_at: null,
  tracking_code_issued_by_name: "",
};

const ISSUED = {
  ...BASE,
  id: 702,
  business_name: "Mang Ben Bakery",
  permit_number: "SP-2026-0202",
  tracking_code_issued_at: "2026-09-20T01:30:00+00:00",
  tracking_code_issued_by_name: "Maria Santos",
};

const SLIP = {
  tracking_code: "MBN-7KQ4-XP2M",
  issued_at: "2026-09-27T17:11:43+08:00",
  issued_by: "Maria Santos",
  establishment: {
    id: 701,
    business_name: "Aling Nena Carinderia",
    permit_number: "SP-2026-0101",
    business_type_name: "Restaurant / Food Establishment",
    barangay: "Daungan",
  },
};

const mockCtx = {
  establishments: [BASE, ISSUED],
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

let written;
let printWindow;

function fakeWindow() {
  written = [];
  printWindow = {
    closed: false,
    document: {
      open: jest.fn(() => {
        written = [];
      }),
      write: jest.fn((html) => written.push(html)),
      close: jest.fn(),
    },
    close: jest.fn(function close() {
      this.closed = true;
    }),
    focus: jest.fn(),
    print: jest.fn(),
  };
  return printWindow;
}

function rowFor(id) {
  return [...document.querySelectorAll(".establishment-table-wrap tbody tr")].find(
    (row) => row.querySelector("td").textContent === String(id)
  );
}

function openView(id) {
  render(<EstablishmentRecords />);
  fireEvent.click(within(rowFor(id)).getByTitle("View establishment"));
  return document.querySelector(".establishment-detail-modal");
}

beforeEach(() => {
  mockAuth.role = "sanitation";
  fetchOwnerTrackingCode.mockReset();
  resetOwnerTrackingCode.mockReset();
  mockCtx.refreshEstablishments.mockReset();
  mockCtx.refreshEstablishments.mockResolvedValue([
    { ...BASE, tracking_code_issued_at: SLIP.issued_at, tracking_code_issued_by_name: "Maria Santos" },
    ISSUED,
  ]);
  jest.spyOn(window, "open").mockImplementation(() => fakeWindow());
});

afterEach(() => {
  cleanup();
  jest.restoreAllMocks();
});

describe("Print Owner's Slip is merged into Print", () => {
  test("neither the record nor the table row has a separate Owner's Slip action", () => {
    for (const role of ["sanitation", "admin"]) {
      mockAuth.role = role;
      const modal = openView(701);
      expect(within(modal).queryByRole("button", { name: /Owner's Slip/ })).toBeNull();
      expect(within(rowFor(701)).queryByTitle("Print Owner's Slip")).toBeNull();
      expect(within(modal).getAllByRole("button", { name: /^Print$/ })).toHaveLength(1);
      cleanup();
    }
    expect(window.open).not.toHaveBeenCalled();
    expect(fetchOwnerTrackingCode).not.toHaveBeenCalled();
    expect(resetOwnerTrackingCode).not.toHaveBeenCalled();
  });
});

describe("Owner's Slip text", () => {
  test("every field of the tracking-code section is escaped", () => {
    const html = trackingCodeSectionHtml(
      { tracking_code: "MBN-<b>-&", issued_at: SLIP.issued_at, issued_by: "<script>alert(1)</script>" },
      { businessName: `Nena's "Best" <img src=x onerror=alert(1)>`, permitNumberText: "<i>SP</i>" }
    );

    expect(html).not.toContain("<script>alert(1)</script>");
    expect(html).not.toContain("<img src=x");
    expect(html).not.toContain("<i>SP</i>");
    expect(html).toContain("Nena&#39;s &quot;Best&quot; &lt;img src=x onerror=alert(1)&gt;");
    expect(html).toContain("MBN-&lt;b&gt;-&amp;");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).toContain("This code is PRIVATE. Do not post it. It is different from the permit number.");
  });

  test("without a code the section says so and prints no code", () => {
    const html = trackingCodeSectionHtml(null, { businessName: "Aling Nena Carinderia", permitNumberText: "SP-2026-0101" });
    expect(html).toContain("Tracking code not included");
    expect(html).not.toContain("print-tracking-code");
    expect(html).not.toContain("print-qr-code");
  });

  test("the date issued is the Manila date", () => {
    // 2026-09-27 17:00 UTC is already September 28 in Manila.
    const html = trackingCodeSectionHtml(
      { ...SLIP, issued_at: "2026-09-27T17:00:00Z" },
      { businessName: "Aling Nena Carinderia", permitNumberText: "SP-2026-0101" }
    );
    expect(html).toContain("September 28, 2026");
  });

  test("the record's slip status in both states", () => {
    expect(ownerSlipStatusText(BASE)).toBe("No Owner's Slip yet");
    expect(ownerSlipStatusText(ISSUED)).toBe(
      "Owner's Slip issued on September 20, 2026 by Maria Santos"
    );
  });

  test("nothing tells owners to create or use an account any more", () => {
    // A record still linked to an old establishment account (the link stays in the database).
    mockCtx.establishments = [{ ...ISSUED, account_username: "old_owner" }, BASE];
    try {
      render(<EstablishmentRecords />);
      expect(within(rowFor(702)).queryByText(/old_owner/)).toBeNull();
      fireEvent.click(within(rowFor(702)).getByTitle("View establishment"));
      const modal = document.querySelector(".establishment-detail-modal");
      for (const text of [
        /Mobile Establishment Portal/,
        /register an account/i,
        /Account Linked/,
        /Mobile Portal Ready/,
        /Owner account active/,
        /old_owner/,
      ]) {
        expect(within(modal).queryByText(text)).toBeNull();
      }
    } finally {
      mockCtx.establishments = [BASE, ISSUED];
    }
  });

  test("the tile on the record shows the slip status instead of the old account link", () => {
    const modal = openView(702);
    expect(
      within(modal).getByText("Owner's Slip issued on September 20, 2026 by Maria Santos")
    ).toBeTruthy();
    expect(within(modal).queryByText(/Mobile Portal Account/)).toBeNull();
    expect(within(modal).queryByText(/Not Linked/)).toBeNull();
  });
});
