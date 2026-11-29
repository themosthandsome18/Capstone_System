/**
 * Establishment Records, Phase 1 redesign.
 *
 * Specifies the intended behaviour: the establishment is the primary subject,
 * the client's 9 business type categories are shown over the real business
 * types, registration records no permit, Edit only saves what staff changed,
 * and View keeps the internal Establishment ID apart from the Permit Number.
 *
 * Fixtures include two production-shaped records that the redesigned form
 * cannot represent cleanly: id 448 (holds a permit, no dates recorded) and
 * id 449 (holds a permit, compliance "No Permit", out-of-range coordinates).
 * Both must survive unrelated edits unchanged.
 *
 * Same harness notes as EstablishmentRecords.characterization.test.js.
 */
import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";

// Detail views now load private photos; keep this record-form suite offline.
jest.mock("../services/frontPhotoApi", () => ({
  fetchFrontPhoto: jest.fn().mockResolvedValue(null),
  uploadFrontPhoto: jest.fn(),
  validatePhotoFile: jest.fn(),
}));


jest.mock(
  "react-router-dom",
  () => ({ useLocation: () => ({ search: "" }), useNavigate: () => jest.fn() }),
  { virtual: true }
);
jest.mock("../../shared/LocationPicker", () => ({ onChange }) => (
  <button
    type="button"
    onClick={() => {
      onChange("latitude", "14.188000");
      onChange("longitude", "121.732000");
    }}
  >
    Mock Apply Pin
  </button>
));
jest.mock("qrcode.react", () => ({
  QRCodeSVG: ({ value }) => {
    const mockReact = require("react");
    return mockReact.createElement("svg", { "data-testid": "verify-qr", "data-value": value });
  },
}));
// The page reads the signed-in role (Owner's Slip is staff-only).
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ role: "sanitation" }) }));
jest.mock("../../shared/csvExport", () => ({
  datedCsvFilename: (name) => `${name}.csv`,
  exportCsv: jest.fn(),
}));

import EstablishmentRecords, {
  addOneYear,
  generatePermitNumber,
  permitVerifyPath,
} from "./EstablishmentRecords";
import { exportCsv } from "../../shared/csvExport";
import {
  BUSINESS_TYPE_DISPLAY_LABELS,
  CLIENT_BUSINESS_TYPE_CATEGORIES,
  businessTypeDisplayLabel,
} from "../utils/businessTypeLabels";

const REAL_BUSINESS_TYPES = [
  [8, "Water Refilling Station"],
  [9, "Agro-industrial Establishment (Poultry / Piggery Farm)"],
  [10, "Sub-contractor"],
  [11, "Restaurant / Food Establishment"],
  [12, "Massage / Physical Therapy"],
  [13, "Public Market Stall"],
  [15, "Food Establishment"],
  [16, "Commercial Non Food"],
  [17, "Drug Store"],
  [18, "Resort / Picnic Ground"],
  [19, "Boatman"],
  [20, "Funeral Parlor"],
  [21, "Burial Ground"],
  [22, "Private Laboratory & Clinic"],
  [23, "Karaoke / Video Bar / CSW"],
].map(([id, name]) => ({ id, name, inspection_frequency: "monthly", requirements: [] }));

const PERMITTED = {
  id: 501,
  business_name: "Existing Bakery",
  owner_name: "Juan Dela Cruz",
  business_type: 13,
  business_type_name: "Public Market Stall",
  permit_size: "large",
  permit_size_label: "Large",
  barangay: "Daungan",
  address: "12 Rizal St",
  contact_number: "09171234567",
  has_permit: true,
  permit_number: "LG-2026-007",
  permit_issued_date: "2026-02-01",
  permit_expiry_date: "2026-12-31",
  compliance_status: "for_completion",
  compliance_status_label: "For Completion",
  permit_status: "conditional",
  permit_status_label: "Conditional",
  location_source: "device_reported",
  location_accuracy_m: 4.25,
  location_captured_at: "2026-11-12T12:00:00Z",
  sitio: "Exact legacy Sitio",
  latitude: 14.191234,
  longitude: 121.735678,
  remarks: "Existing remarks",
  open_complaints: 0,
  account_username: null,
};

const NO_PERMIT = {
  ...PERMITTED,
  id: 502,
  business_name: "Night Owl Videoke",
  owner_name: "Ben Cruz",
  business_type: 23,
  business_type_name: "Karaoke / Video Bar / CSW",
  permit_size: "sp",
  permit_size_label: "SP",
  address: "3 Quezon St",
  has_permit: false,
  permit_number: "",
  permit_issued_date: null,
  permit_expiry_date: null,
  compliance_status: "no_permit",
  compliance_status_label: "No Permit",
  permit_status: "no_permit",
  permit_status_label: "No Permit",
  latitude: null,
  longitude: null,
  remarks: "",
};

// Production id=448 shape: holds a permit but no dates were ever recorded.
const PERMIT_WITHOUT_DATES = {
  ...PERMITTED,
  id: 448,
  business_name: "Cagbalete Beach Resort",
  business_type: 18,
  business_type_name: "Resort / Picnic Ground",
  permit_size: "sp",
  permit_size_label: "SP",
  permit_number: "SP-2025-448",
  permit_issued_date: null,
  permit_expiry_date: null,
  compliance_status: "good_standing",
  compliance_status_label: "Good Standing",
  permit_status: "active",
  permit_status_label: "Active",
};

// Production id=449 shape: has_permit and compliance disagree; bad coordinates.
const INCONSISTENT = {
  ...PERMITTED,
  id: 449,
  business_name: "Perly's Drug Store",
  owner_name: "Perly Santos",
  business_type: 17,
  business_type_name: "Drug Store",
  permit_size: "sp",
  permit_size_label: "SP",
  permit_number: "SP-2026-449",
  compliance_status: "no_permit",
  compliance_status_label: "No Permit",
  permit_status: "active",
  permit_status_label: "Active",
  latitude: 99,
  longitude: -400,
};

const ALL = [PERMITTED, NO_PERMIT, PERMIT_WITHOUT_DATES, INCONSISTENT];

const IMPORTER_AND_LEGACY_TYPE_MAPPINGS = [
  ["Pool / Resort", "Public Places"],
  ["Industrial Establishment", "Industrial Establishment"],
  ["Agricultural / Industrial Establishment", "Agro-Industrial Establishment"],
  ["Ambulant Food Vendor", "Ambulant Food Vendor"],
  ["Public Transport", "Public Transport"],
  ["Food / Commercial", "Food Establishment"],
  ["Fishing Vessel / Boat", "Public Transport"],
  ["Commercial Service Worker", "Commercial / NF"],
  ["Tiange", "Commercial / NF"],
  ["Poultry Farm", "Agro-Industrial Establishment"],
  ["Restaurant / Food Service", "Food Establishment"],
  ["Barbershop / Salon", "Commercial / NF"],
  ["Gasoline Station", "Industrial Establishment"],
  ["Motorshop", "Industrial Establishment"],
];

const mockCtx = {
  establishments: ALL,
  businessTypes: REAL_BUSINESS_TYPES,
  inspections: [],
  complaintData: { rows: [] },
  renewalData: { rows: [] },
  loading: false,
  error: "",
  createEstablishment: jest.fn(),
  updateEstablishment: jest.fn(),
  deleteEstablishment: jest.fn(),
};

jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => mockCtx,
}));

const TODAY = new Date().toISOString().slice(0, 10);
const END_OF_YEAR = new Date().getFullYear() + "-12-31";

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

function renderPage() {
  return render(<EstablishmentRecords />);
}

function tableRows() {
  return [...document.querySelectorAll(".establishment-table-wrap tbody tr")];
}

function visibleIds() {
  return tableRows()
    .map((row) => row.querySelector("td").textContent)
    .filter((text) => /^\d+$/.test(text))
    .map(Number);
}

function rowFor(id) {
  return tableRows().find((row) => row.querySelector("td").textContent === String(id));
}

function businessTypeFilter() {
  return [...document.querySelectorAll(".establishment-tools select")].find(
    (select) => select.options[0].textContent === "All Business Types"
  );
}

function openCreateForm() {
  renderPage();
  fireEvent.click(screen.getByText(/Add Establishment/));
  return document.querySelector("form.establishment-modal");
}

function openEditForm(id) {
  renderPage();
  fireEvent.click(within(rowFor(id)).getByTitle("Edit establishment"));
  return document.querySelector("form.establishment-modal");
}

function openView(id) {
  renderPage();
  fireEvent.click(within(rowFor(id)).getByTitle("View establishment"));
  return document.querySelector(".establishment-detail-modal");
}

function field(form, labelText) {
  return within(form).getByText(labelText).closest("label").querySelector("input, select");
}

function setField(form, labelText, value) {
  fireEvent.change(field(form, labelText), { target: { value } });
}

const submit = (form) =>
  fireEvent.click(within(form).getByText(/Save & Register|Save Changes/));

async function submittedEdit(form) {
  submit(form);
  await waitFor(() => expect(mockCtx.updateEstablishment).toHaveBeenCalledTimes(1));
  return mockCtx.updateEstablishment.mock.calls[0];
}

/** The value shown in a View info tile, looked up by its label. */
function tileValue(modal, label) {
  const tile = [...modal.querySelectorAll(".establishment-info-tile")].find(
    (element) => element.querySelector("span").textContent === label
  );
  return tile ? tile.querySelector("strong").textContent : null;
}

beforeEach(() => {
  jest.clearAllMocks();
  require("../services/frontPhotoApi").fetchFrontPhoto.mockResolvedValue(null);
  mockCtx.establishments = ALL;
  mockCtx.businessTypes = REAL_BUSINESS_TYPES;
});

/* ================================================================== */
/* Client business type categories                                     */
/* ================================================================== */

describe("client business type categories", () => {
  test("exactly the 9 confirmed categories, in the client's order", () => {
    expect(CLIENT_BUSINESS_TYPE_CATEGORIES).toEqual([
      "Commercial / NF",
      "Food Establishment",
      "Industrial Establishment",
      "Agro-Industrial Establishment",
      "Institutional Establishment",
      "Water Refilling Station",
      "Public Transport",
      "Ambulant Food Vendor",
      "Public Places",
    ]);
  });

  test("every real business type maps onto one of the 9 categories", () => {
    Object.values(BUSINESS_TYPE_DISPLAY_LABELS).forEach((label) =>
      expect(CLIENT_BUSINESS_TYPE_CATEGORIES).toContain(label)
    );
  });

  // Stated by the client in person; see PROGRESS.md "client meeting".
  test.each([
    ["Drug Store", "Commercial / NF"],
    ["Private Laboratory & Clinic", "Public Places"],
    ["Massage / Physical Therapy", "Public Places"],
    ["Funeral Parlor", "Public Places"],
    ["Burial Ground", "Public Places"],
    ["Resort / Picnic Ground", "Public Places"],
    ["Karaoke / Video Bar / CSW", "Public Places"],
    ["Sub-contractor", "Industrial Establishment"],
    ["Boatman", "Public Transport"],
  ])("client classification: %s is %s", (realName, category) => {
    expect(businessTypeDisplayLabel(realName)).toBe(category);
  });

  test("Institutional Establishment (schools) has no real type mapped to it yet", () => {
    expect(Object.values(BUSINESS_TYPE_DISPLAY_LABELS)).not.toContain(
      "Institutional Establishment"
    );
    expect(CLIENT_BUSINESS_TYPE_CATEGORIES).toContain("Institutional Establishment");
  });

  test.each(IMPORTER_AND_LEGACY_TYPE_MAPPINGS)(
    "%s maps legacy/importer data to %s without changing the stored type name",
    (storedName, category) => {
      expect(businessTypeDisplayLabel(storedName)).toBe(category);
    }
  );

  test("known importer and legacy names do not add raw filter categories", () => {
    mockCtx.businessTypes = [
      ...REAL_BUSINESS_TYPES,
      ...IMPORTER_AND_LEGACY_TYPE_MAPPINGS.map(([name], index) => ({
        id: 1000 + index,
        name,
        inspection_frequency: "monthly",
        requirements: [],
      })),
    ];

    renderPage();
    expect([...businessTypeFilter().options].map((option) => option.textContent)).toEqual([
      "All Business Types",
      ...CLIENT_BUSINESS_TYPE_CATEGORIES,
    ]);
  });

  test("an unknown underlying type does not create a tenth filter category", () => {
    mockCtx.businessTypes = [
      ...REAL_BUSINESS_TYPES,
      {
        id: 1999,
        name: "Future Unmapped Type",
        inspection_frequency: "monthly",
        requirements: [],
      },
    ];

    renderPage();
    expect([...businessTypeFilter().options].map((option) => option.textContent)).toEqual([
      "All Business Types",
      ...CLIENT_BUSINESS_TYPE_CATEGORIES,
    ]);
  });
});

/* ================================================================== */
/* Records table                                                        */
/* ================================================================== */

describe("Establishment Records table", () => {
  test("shows ID, Business Name, Owner / Proprietor, Business Type, Address, Status, Action", () => {
    renderPage();
    const headers = [...document.querySelectorAll(".establishment-table-wrap th")].map(
      (th) => th.textContent
    );
    expect(headers).toEqual([
      "ID",
      "Business Name",
      "Owner / Proprietor",
      "Business Type",
      "Address",
      "Status",
      "Action",
    ]);
  });

  test("Business Type shows the client category and SP/Large appears nowhere in the row", () => {
    renderPage();
    const cells = [...rowFor(501).querySelectorAll("td")].map((td) => td.textContent);
    expect(cells.slice(0, 6)).toEqual([
      "501",
      "Existing Bakery",
      "Juan Dela Cruz",
      "Food Establishment",
      "12 Rizal St",
      "For Completion",
    ]);
    expect(cells.join(" ")).not.toMatch(/\bLarge\b|\bSP\b/);
  });

  test("the Business Type filter lists all 9 categories after All Business Types", () => {
    renderPage();
    const options = [...businessTypeFilter().options].map((o) => o.textContent);
    expect(options).toEqual(["All Business Types", ...CLIENT_BUSINESS_TYPE_CATEGORIES]);
  });

  test("filtering by a category matches every real type under it", () => {
    renderPage();
    fireEvent.change(businessTypeFilter(), { target: { value: "Public Places" } });
    // Karaoke (502) and Resort (448) are both Public Places.
    expect(visibleIds().sort()).toEqual([448, 502]);

    // Drug Store (449) is Commercial / NF per the client's classification.
    fireEvent.change(businessTypeFilter(), { target: { value: "Commercial / NF" } });
    expect(visibleIds()).toEqual([449]);

    // Institutional Establishment (schools) has no real type yet.
    fireEvent.change(businessTypeFilter(), { target: { value: "Institutional Establishment" } });
    expect(visibleIds()).toEqual([]);
  });

  test("Ambulant Food Vendor can be filtered but has no records yet", () => {
    renderPage();
    fireEvent.change(businessTypeFilter(), { target: { value: "Ambulant Food Vendor" } });
    expect(visibleIds()).toEqual([]);
    expect(screen.getByText("No establishment records found.")).toBeTruthy();
  });

  test("search matches the category, the real type name and the permit number", () => {
    renderPage();
    const search = screen.getByPlaceholderText(/Search by name/);

    fireEvent.change(search, { target: { value: "commercial / nf" } });
    expect(visibleIds()).toEqual([449]);

    fireEvent.change(search, { target: { value: "drug store" } });
    expect(visibleIds()).toEqual([449]);

    fireEvent.change(search, { target: { value: "LG-2026-007" } });
    expect(visibleIds()).toEqual([501]);
  });

  test("CSV export leads with the Establishment ID and labels SP/Large as permit coverage", () => {
    renderPage();
    fireEvent.change(businessTypeFilter(), { target: { value: "Food Establishment" } });
    fireEvent.click(screen.getByText(/Export CSV/));

    expect(exportCsv).toHaveBeenCalledTimes(1);
    const [, headers, rows] = exportCsv.mock.calls[0];
    expect(headers[0]).toBe("Establishment ID");
    expect(headers).toContain("Permit Coverage (SP/Large)");
    expect(headers).not.toContain("Permit Size");

    // Only the filtered record is exported.
    expect(rows).toHaveLength(1);
    const row = Object.fromEntries(headers.map((header, index) => [header, rows[0][index]]));
    expect(row["Establishment ID"]).toBe(501);
    expect(row["Permit Number"]).toBe("LG-2026-007");
    expect(row["Business Type"]).toBe("Food Establishment");
    expect(row["Underlying Business Type"]).toBe("Public Market Stall");
    expect(row["Permit Coverage (SP/Large)"]).toBe("Large");
  });
});

/* ================================================================== */
/* Register New Establishment                                          */
/* ================================================================== */

describe("Register New Establishment", () => {
  test("presents establishment details, additional information and review in order", () => {
    const form = openCreateForm();
    const headings = [...form.querySelectorAll(".establishment-form-section h3")].map(
      (h) => h.textContent
    );
    expect(headings).toEqual([
      "1 Establishment Details",
      "2 Additional Information",
      "Sanitary Permit (optional)",
      "3 Review & Save",
    ]);
    expect(within(form).getByText(/Leave it blank if it has none yet/)).toBeTruthy();
  });

  test("Business Type groups the real types under the 9 client categories", () => {
    const form = openCreateForm();
    const select = field(form, "Business Type");
    const groups = [...select.querySelectorAll("optgroup")];

    expect(groups.map((g) => g.label)).toEqual(CLIENT_BUSINESS_TYPE_CATEGORIES);

    const namesIn = (label) =>
      [...groups.find((g) => g.label === label).querySelectorAll("option")].map(
        (o) => o.textContent
      );
    expect(namesIn("Food Establishment")).toEqual([
      "Restaurant / Food Establishment",
      "Public Market Stall",
      "Food Establishment",
    ]);
    expect(namesIn("Public Places")).toEqual([
      "Massage / Physical Therapy",
      "Resort / Picnic Ground",
      "Funeral Parlor",
      "Burial Ground",
      "Private Laboratory & Clinic",
      "Karaoke / Video Bar / CSW",
    ]);
    expect(namesIn("Commercial / NF")).toEqual(["Commercial Non Food", "Drug Store"]);

    // Institutional Establishment (schools) has no real type yet, so it shows
    // the same disabled placeholder as any empty category.
    const institutional = namesIn("Institutional Establishment");
    expect(institutional).toEqual(["No business type configured yet"]);

    // This fixture has no real Ambulant Food Vendor type, so the empty category
    // shows a disabled placeholder. See "Ambulant Food Vendor business type" below.
    const ambulant = groups.find((g) => g.label === "Ambulant Food Vendor");
    const ambulantOptions = [...ambulant.querySelectorAll("option")];
    expect(ambulantOptions).toHaveLength(1);
    expect(ambulantOptions[0].disabled).toBe(true);
  });

  test("a new registration submits the real type id and never touches another record", async () => {
    const form = openCreateForm();
    setField(form, "Business Name", "Mauban Water Station");
    setField(form, "Owner / Proprietor", "Lito Reyes");
    setField(form, "Business Type", "8");
    setField(form, "Barangay", "Daungan");
    setField(form, "Complete Address", "5 Pier Rd");
    setField(form, "Contact Number", "09170001111");
    fireEvent.click(within(form).getByText("Mock Apply Pin"));
    submit(form);

    await waitFor(() => expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1));
    expect(mockCtx.createEstablishment.mock.calls[0][0]).toEqual({
      business_name: "Mauban Water Station",
      owner_name: "Lito Reyes",
      business_type: 8,
      barangay: "Daungan",
      address: "5 Pier Rd",
      contact_number: "09170001111",
      latitude: 14.188,
      longitude: 121.732,
      has_permit: false,
      permit_number: "",
      permit_issued_date: null,
      permit_expiry_date: null,
      compliance_status: "not_yet_inspected",
      permit_status: "no_permit",
      sitio: "", sitio_reference: null, location_capture: { method: "manual" },
    });
    expect(mockCtx.updateEstablishment).not.toHaveBeenCalled();
  });
});

/* ================================================================== */
/* Ambulant Food Vendor business type (migration 0034)                  */
/* ================================================================== */

describe("Ambulant Food Vendor business type", () => {
  const AMBULANT = {
    id: 24,
    name: "Ambulant Food Vendor",
    inspection_frequency: "monthly",
    requirements: [],
  };

  beforeEach(() => {
    mockCtx.businessTypes = [...REAL_BUSINESS_TYPES, AMBULANT];
  });

  function ambulantGroup(form) {
    return [...field(form, "Business Type").querySelectorAll("optgroup")].find(
      (group) => group.label === "Ambulant Food Vendor"
    );
  }

  test("the real type maps to the Ambulant Food Vendor category", () => {
    expect(businessTypeDisplayLabel("Ambulant Food Vendor")).toBe("Ambulant Food Vendor");
  });

  test("is selectable in Register instead of the empty placeholder", () => {
    const form = openCreateForm();
    const options = [...ambulantGroup(form).querySelectorAll("option")];

    expect(options).toHaveLength(1);
    expect(options[0].textContent).toBe("Ambulant Food Vendor");
    expect(options[0].value).toBe("24");
    expect(options[0].disabled).toBe(false);
    expect(
      within(ambulantGroup(form)).queryByText("No business type configured yet")
    ).toBeNull();
  });

  test("the 9 categories are unchanged and no extra option is added", () => {
    const form = openCreateForm();
    const select = field(form, "Business Type");
    expect([...select.querySelectorAll("optgroup")].map((g) => g.label)).toEqual(
      CLIENT_BUSINESS_TYPE_CATEGORIES
    );
    // Every real type sits inside a category group; none is listed loose.
    expect(
      [...select.children].filter((child) => child.tagName === "OPTION").map((o) => o.value)
    ).toEqual([""]);
  });

  test("registering with it submits the real type id and no permit data", async () => {
    const form = openCreateForm();
    setField(form, "Business Name", "Mang Tomas Fishball Cart");
    setField(form, "Owner / Proprietor", "Tomas Reyes");
    setField(form, "Business Type", "24");
    setField(form, "Barangay", "Daungan");
    setField(form, "Complete Address", "Pier Rd");
    setField(form, "Contact Number", "09170002222");
    fireEvent.click(within(form).getByText("Mock Apply Pin"));
    submit(form);

    await waitFor(() => expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1));
    expect(mockCtx.createEstablishment.mock.calls[0][0]).toMatchObject({
      business_type: 24,
      has_permit: false,
      permit_number: "",
      permit_issued_date: null,
      permit_expiry_date: null,
      compliance_status: "not_yet_inspected",
      permit_status: "no_permit",
    });
  });

  test("is selectable in Edit and changing to it sends only the type id", async () => {
    const form = openEditForm(501);
    expect(ambulantGroup(form).querySelector("option").disabled).toBe(false);

    setField(form, "Business Type", "24");
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ business_type: 24 });
  });
});

/* ================================================================== */
/* Edit preserves production data                                      */
/* ================================================================== */

describe("Edit Establishment preserves existing data", () => {
  test("changing only the contact number sends only the contact number", async () => {
    const form = openEditForm(501);
    setField(form, "Contact Number", "09990000000");
    const [id, payload] = await submittedEdit(form);

    expect(id).toBe(501);
    expect(payload).toEqual({ contact_number: "09990000000" });
  });

  test("profile edits save correctly without resending permit or location data", async () => {
    const form = openEditForm(501);
    setField(form, "Business Name", "existing bakery and cafe");
    setField(form, "Owner / Proprietor", "maria dela cruz");
    setField(form, "Complete Address", "14 rizal st");
    setField(form, "Barangay", "Polo");
    const [, payload] = await submittedEdit(form);

    expect(payload).toEqual({
      business_name: "Existing Bakery And Cafe",
      owner_name: "Maria Dela Cruz",
      address: "14 Rizal St",
      barangay: "Polo",
      sitio: "", sitio_reference: null,
    });
  });

  test("a permit held with no recorded dates (id 448) is not given invented dates", async () => {
    const form = openEditForm(448);
    expect(field(form, "Permit Issued Date").value).toBe("");
    expect(field(form, "Permit Expiry Date").value).toBe("");
    expect(field(form, "Permit Number").value).toBe("SP-2025-448");

    setField(form, "Complete Address", "Brgy. Cagbalete I");
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ address: "Brgy. Cagbalete I" });
  });

  test("an inconsistent production record (id 449) loads as stored and survives an unrelated save", async () => {
    const form = openEditForm(449);
    const compliance = field(form, "Compliance Status");
    expect(compliance.value).toBe("no_permit");
    expect(compliance.options[compliance.selectedIndex].textContent).toBe("No Permit");
    expect(field(form, "Has Permit?").value).toBe("yes");

    setField(form, "Owner / Proprietor", "perly santos jr.");
    const [id, payload] = await submittedEdit(form);

    expect(id).toBe(449);
    // Status, permit and the out-of-range coordinates are left exactly as stored.
    expect(payload).toEqual({ owner_name: "Perly Santos Jr." });
  });

  test("applying a new map pin sends the exact coordinate pair with manual provenance", async () => {
    const form = openEditForm(449);
    fireEvent.click(within(form).getByText("Mock Apply Pin"));
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ latitude: 14.188, longitude: 121.732, location_capture: { method: "manual" } });
  });

  test("Permit Coverage is labelled as internal grouping and changing it sends only permit_size", async () => {
    const form = openEditForm(501);
    expect(within(form).queryByText("Permit Size")).toBeNull();
    expect(
      within(form).getByText(/not the physical size of the establishment/)
    ).toBeTruthy();

    setField(form, "Permit Coverage (SP / Large)", "sp");
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ permit_size: "sp" });
  });

  test("changing Business Type sends only the real numeric type id", async () => {
    const form = openEditForm(501);
    setField(form, "Business Type", "18");
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ business_type: 18 });
  });

  test("deliberately clearing remarks is saved", async () => {
    const form = openEditForm(501);
    setField(form, "Remarks", "");
    const [, payload] = await submittedEdit(form);
    expect(payload).toEqual({ remarks: "" });
  });

  test("required profile fields are still enforced on edit", async () => {
    const form = openEditForm(501);
    setField(form, "Business Name", "   ");
    submit(form);
    await waitFor(() =>
      expect(document.querySelector(".sanitation-error-text").textContent).toBe(
        "Business name is required."
      )
    );
    expect(mockCtx.updateEstablishment).not.toHaveBeenCalled();
  });
});

/* ================================================================== */
/* View Establishment                                                  */
/* ================================================================== */

describe("View Establishment", () => {
  test("sections follow the establishment-first hierarchy", () => {
    const modal = openView(501);
    expect(modal.querySelector(".establishment-detail-header span").textContent).toBe(
      "Establishment Profile"
    );
    const sections = [...modal.querySelectorAll(".establishment-detail-section-title")].map(
      (h) => h.textContent
    );
    expect(sections).toEqual([
      "Establishment Details",
      "Location / Reference",
      "Sanitary Permit",
      "Compliance Overview",
    ]);
    // Existing related information is still shown.
    expect(within(modal).getByText("Record Timeline")).toBeTruthy();
  });

  test("the establishment timeline retains updated_at precedence over created_at", () => {
    mockCtx.establishments = [
      {
        ...PERMITTED,
        id: 504,
        created_at: "2026-01-01T12:00:00Z",
        updated_at: "2026-12-31T12:00:00Z",
      },
    ];

    const modal = openView(504);
    const establishmentRow = [...modal.querySelectorAll(".establishment-timeline-row")].find(
      (row) => row.querySelector("strong").textContent === "Establishment record encoded"
    );
    expect(establishmentRow.querySelector("small").textContent).toBe("Dec 31, 2026");
  });

  test("the Establishment ID and the Permit Number are shown as different things", () => {
    const modal = openView(501);
    expect(
      within(modal).getByText(
        "Establishment ID: 501 (internal record number, not a permit number)"
      )
    ).toBeTruthy();
    expect(tileValue(modal, "Establishment ID")).toBe("501");
    expect(tileValue(modal, "Permit Number")).toBe("LG-2026-007");
    // The QR is keyed by the permit number, never the internal record id.
    expect(within(modal).queryByText(/links to Establishment ID/)).toBeNull();
  });

  test("details, location and compliance come from the stored record", () => {
    const modal = openView(501);
    expect(tileValue(modal, "Owner / Proprietor")).toBe("Juan Dela Cruz");
    expect(tileValue(modal, "Business Type")).toBe("Food Establishment");
    expect(within(modal).getByText("Public Market Stall")).toBeTruthy(); // real type
    expect(tileValue(modal, "Contact Number")).toBe("09171234567");
    expect(tileValue(modal, "Complete Address")).toBe("12 Rizal St");
    expect(tileValue(modal, "Location Coordinates")).toBe("14.191234, 121.735678");
    expect(within(modal).queryByText("Recorded Coordinates")).toBeNull();
    expect(within(modal).queryByText(/GPS Coordinates|Verified Coordinates/)).toBeNull();
    expect(tileValue(modal, "Map Reference")).toBe("Open in Google Maps");
    expect(within(modal).getByText("Open in Google Maps").getAttribute("href")).toBe(
      "https://www.google.com/maps/search/?api=1&query=14.191234,121.735678"
    );
    expect(tileValue(modal, "Permit Status")).toBe("Conditional");
    expect(tileValue(modal, "Permit Coverage (internal SP / Large)")).toBe("Large");
    expect(tileValue(modal, "Compliance Status")).toBe("For Completion");
    expect(tileValue(modal, "Open Complaints")).toBe("0");
    expect(within(modal).queryByText("Permit Size")).toBeNull();
  });

  test("a record with no permit says so instead of showing invented permit values", () => {
    const modal = openView(502);
    expect(
      within(modal).getByText("No sanitary permit is on record for this establishment.")
    ).toBeTruthy();
    expect(tileValue(modal, "Permit Number")).toBe("No permit number recorded");
    expect(tileValue(modal, "Permit Issued Date")).toBe("No date recorded");
    expect(tileValue(modal, "Permit Expiry Date")).toBe("No date recorded");
    expect(within(modal).getByText("No permit on record")).toBeTruthy();
    expect(tileValue(modal, "Location Coordinates")).toBe("No location coordinates recorded");
    expect(tileValue(modal, "Map Reference")).toBe("No map reference recorded");
  });

  test("backend-generated coordinates use non-verified location wording", () => {
    mockCtx.establishments = [
      {
        ...NO_PERMIT,
        id: 503,
        business_name: "Unpinned New Establishment",
        // This mirrors the current server result after an unpinned create.
        latitude: 14.189341,
        longitude: 121.733219,
      },
    ];

    const modal = openView(503);
    expect(tileValue(modal, "Location Coordinates")).toBe("14.189341, 121.733219");
    expect(tileValue(modal, "Map Reference")).toBe("Open in Google Maps");
    expect(within(modal).queryByText(/Recorded Coordinates|GPS Coordinates|Verified Coordinates/)).toBeNull();
  });

  test("out-of-bounds stored coordinates are preserved but are not map-linked", () => {
    const modal = openView(449);
    expect(tileValue(modal, "Location Coordinates")).toBe("99, -400");
    expect(tileValue(modal, "Map Reference")).toBe("No valid map reference available");
    expect(within(modal).queryByText("Open in Google Maps")).toBeNull();
  });

  test("a permit with no recorded dates (id 448) shows the dates as not recorded", () => {
    const modal = openView(448);
    expect(tileValue(modal, "Permit Number")).toBe("SP-2025-448");
    expect(tileValue(modal, "Permit Issued Date")).toBe("No date recorded");
    expect(tileValue(modal, "Permit Expiry Date")).toBe("No date recorded");
    expect(within(modal).getByText("Permit: SP-2025-448")).toBeTruthy();
    expect(
      within(modal).queryByText("No sanitary permit is on record for this establishment.")
    ).toBeNull();
  });

  test("Edit from View opens the edit form with the stored values", () => {
    const modal = openView(501);
    fireEvent.click(within(modal).getByText("Edit"));

    const form = document.querySelector("form.establishment-modal");
    expect(within(form).getByText("Edit Establishment")).toBeTruthy();
    expect(field(form, "Business Name").value).toBe("Existing Bakery");
    expect(field(form, "Permit Number").value).toBe("LG-2026-007");
  });

  test("only the explicit Issue & Generate Permit Now action pre-fills a new permit", async () => {
    const modal = openView(502);
    fireEvent.click(within(modal).getByText("+ Issue & Generate Permit Now"));

    const form = document.querySelector("form.establishment-modal");
    const expectedNumber = generatePermitNumber(ALL, "sp");
    expect(field(form, "Has Permit?").value).toBe("yes");
    expect(field(form, "Permit Number").value).toBe(expectedNumber);

    const [id, payload] = await submittedEdit(form);
    expect(id).toBe(502);
    expect(payload).toEqual({
      has_permit: true,
      permit_number: expectedNumber,
      permit_issued_date: TODAY,
      permit_expiry_date: END_OF_YEAR,
      permit_status: "active",
    });
    // Issuing a permit is not an inspection finding, so it must not decide the
    // compliance status.
    expect(payload).not.toHaveProperty("compliance_status");
  });

  test("plain Edit of a no-permit record pre-fills nothing", () => {
    renderPage();
    fireEvent.click(within(rowFor(502)).getByTitle("Edit establishment"));
    const form = document.querySelector("form.establishment-modal");
    expect(field(form, "Has Permit?").value).toBe("no");
    expect(field(form, "Permit Number").value).toBe("");
    cleanup();
  });
});

/* ------------------------------------------------------------------ */
/* Not Yet Inspected                                                    */
/* ------------------------------------------------------------------ */

const NOT_YET_INSPECTED = {
  ...NO_PERMIT,
  id: 505,
  business_name: "Brand New Carinderia",
  compliance_status: "not_yet_inspected",
  compliance_status_label: "Not Yet Inspected",
};

describe("never-inspected establishments", () => {
  function withNotYetInspected() {
    const previous = mockCtx.establishments;
    mockCtx.establishments = [...previous, NOT_YET_INSPECTED];
    return () => {
      mockCtx.establishments = previous;
    };
  }

  test("the table shows the Not Yet Inspected label, not Good Standing", () => {
    const restore = withNotYetInspected();

    try {
      renderPage();
      const row = rowFor(505);

      expect(within(row).getByText("Not Yet Inspected")).toBeTruthy();
      expect(within(row).queryByText("Good Standing")).toBeNull();
    } finally {
      restore();
    }
  });

  test("its status cell carries the neutral style, not the good one", () => {
    const restore = withNotYetInspected();

    try {
      renderPage();
      const pill = rowFor(505).querySelector(".status-pill, .establishment-status");

      expect(pill.className).toContain("not-yet-inspected");
      expect(pill.className).not.toContain("good-standing");
    } finally {
      restore();
    }
  });

  test("Not Yet Inspected is offered as a filter", () => {
    renderPage();
    const options = [...document.querySelectorAll("select option")].map(
      (option) => option.value
    );

    expect(options).toContain("not_yet_inspected");
  });

  test("editing it offers Not Yet Inspected as the stored status", () => {
    const restore = withNotYetInspected();

    try {
      renderPage();
      fireEvent.click(within(rowFor(505)).getByTitle("Edit establishment"));
      const form = document.querySelector("form.establishment-modal");

      expect(field(form, "Compliance Status").value).toBe("not_yet_inspected");
    } finally {
      restore();
    }
  });
});

/* ================================================================== */
/* Existing sanitary permit number at registration                     */
/* ================================================================== */

describe("Register records an existing sanitary permit", () => {
  function fillProfile(form) {
    setField(form, "Business Name", "Mauban Water Station");
    setField(form, "Owner / Proprietor", "Lito Reyes");
    setField(form, "Business Type", "8");
    setField(form, "Barangay", "Daungan");
    setField(form, "Complete Address", "5 Pier Rd");
  }

  async function submittedCreate(form) {
    submit(form);
    await waitFor(() => expect(mockCtx.createEstablishment).toHaveBeenCalledTimes(1));
    return mockCtx.createEstablishment.mock.calls[0][0];
  }

  test("addOneYear adds one calendar year, clamping 29 February", () => {
    expect(addOneYear("2026-03-01")).toBe("2027-03-01");
    expect(addOneYear("2028-02-29")).toBe("2029-02-28");
    expect(addOneYear("")).toBe("");
  });

  test("the register form offers optional permit number, date issued and expiry", () => {
    const form = openCreateForm();
    expect(field(form, "Sanitary Permit Number").value).toBe("");
    expect(field(form, "Date Issued").value).toBe("");
    expect(field(form, "Expiry Date").value).toBe("");
  });

  test("expiry defaults to one year after the date issued and stays editable", () => {
    const form = openCreateForm();
    setField(form, "Date Issued", "2026-03-01");
    expect(field(form, "Expiry Date").value).toBe("2027-03-01");

    // Changing the issue date moves an untouched default along with it.
    setField(form, "Date Issued", "2026-04-15");
    expect(field(form, "Expiry Date").value).toBe("2027-04-15");

    // A date staff typed themselves is never overwritten.
    setField(form, "Expiry Date", "2026-12-31");
    setField(form, "Date Issued", "2026-05-01");
    expect(field(form, "Expiry Date").value).toBe("2026-12-31");
  });

  test("with a permit number and a future expiry the permit is active, not inspected", async () => {
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Sanitary Permit Number", "  SP-2026-777 ");
    setField(form, "Date Issued", "2098-03-01");

    const payload = await submittedCreate(form);

    expect(payload).toEqual(
      expect.objectContaining({
        has_permit: true,
        permit_number: "SP-2026-777",
        permit_issued_date: "2098-03-01",
        permit_expiry_date: "2099-03-01",
        permit_status: "active",
        compliance_status: "not_yet_inspected",
      })
    );
  });

  test("an already-expired permit is recorded as renewal due, never active", async () => {
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Sanitary Permit Number", "SP-2020-001");
    setField(form, "Date Issued", "2020-01-10");

    const payload = await submittedCreate(form);

    expect(payload.permit_status).toBe("renewal_due");
    expect(payload.permit_expiry_date).toBe("2021-01-10");
    expect(payload.compliance_status).toBe("not_yet_inspected");
  });

  test("without a permit number nothing is fabricated", async () => {
    const form = openCreateForm();
    fillProfile(form);

    const payload = await submittedCreate(form);

    expect(payload).toEqual(
      expect.objectContaining({
        has_permit: false,
        permit_number: "",
        permit_issued_date: null,
        permit_expiry_date: null,
        permit_status: "no_permit",
        compliance_status: "not_yet_inspected",
      })
    );
  });

  test("a permit number needs its date issued", () => {
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Sanitary Permit Number", "SP-2026-777");
    submit(form);

    expect(screen.getByText("Enter the date the sanitary permit was issued.")).toBeTruthy();
    expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
  });

  test("permit dates without a permit number are not saved silently", () => {
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Date Issued", "2026-03-01");
    submit(form);

    expect(
      screen.getByText("Enter the sanitary permit number, or clear the permit dates.")
    ).toBeTruthy();
    expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
  });

  test("an expiry on or before the date issued is rejected", () => {
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Sanitary Permit Number", "SP-2026-777");
    setField(form, "Date Issued", "2026-03-01");
    setField(form, "Expiry Date", "2026-03-01");
    submit(form);

    expect(screen.getByText("The expiry date must be after the date issued.")).toBeTruthy();
    expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
  });

  test("a duplicate permit number from the server is shown to staff", async () => {
    mockCtx.createEstablishment.mockRejectedValueOnce({
      details: {
        permit_number: [
          'Sanitary permit number "LG-2026-007" is already recorded for another establishment.',
        ],
      },
    });
    const form = openCreateForm();
    fillProfile(form);
    setField(form, "Sanitary Permit Number", "LG-2026-007");
    setField(form, "Date Issued", "2098-03-01");
    submit(form);

    expect(await screen.findByText(/is already recorded for another establishment/)).toBeTruthy();
  });
});

/* ================================================================== */
/* Verification QR is keyed by permit number                           */
/* ================================================================== */

describe("verification QR", () => {
  test("permitVerifyPath uses the URL-encoded permit number", () => {
    expect(permitVerifyPath({ id: 7, permit_number: "SP 2026/9" })).toBe(
      "/verify-permit/SP%202026%2F9"
    );
    expect(permitVerifyPath({ id: 7, permit_number: "  " })).toBe("");
  });

  test("a permitted record's QR and link point at its permit number, not its id", () => {
    const modal = openView(501);
    const qr = within(modal).getByTestId("verify-qr");

    expect(qr.getAttribute("data-value")).toBe(
      `${window.location.origin}/verify-permit/LG-2026-007`
    );
    expect(within(modal).getByText(/Open Verification Page/).getAttribute("href")).toBe(
      "/verify-permit/LG-2026-007"
    );
    expect(qr.getAttribute("data-value")).not.toMatch(/verify-permit\/501$/);
  });

  test("a record without a permit number has no verification QR", () => {
    const modal = openView(502);

    expect(within(modal).queryByTestId("verify-qr")).toBeNull();
    expect(within(modal).queryByText(/Open Verification Page/)).toBeNull();
    expect(
      within(modal).getByText(/No permit number is recorded, so there is no verification QR yet/)
    ).toBeTruthy();
  });
});

describe("registration presentation and local feedback", () => {
  test("presents three sections and preserves required address without example placeholders", () => {
    const form = openCreateForm();
    expect(within(form).getByRole("heading", { name: /1 Establishment Details/ })).toBeTruthy();
    expect(within(form).getByRole("heading", { name: /2 Additional Information/ })).toBeTruthy();
    expect(within(form).getByRole("heading", { name: /3 Review & Save/ })).toBeTruthy();
    expect(form.querySelector('[placeholder^="e.g."]')).toBeNull();
    expect(field(form, "Complete Address")).toBeTruthy();
    submit(form);
    expect(within(form).getByRole("alert").textContent).toBe("Business name is required.");
    expect(mockCtx.createEstablishment).not.toHaveBeenCalled();
  });

  test("keeps pending edits and failed input, then reports a successful retry", async () => {
    let rejectSave;
    mockCtx.updateEstablishment.mockImplementationOnce(() => new Promise((resolve, reject) => { rejectSave = reject; }));
    const form = openEditForm(501);
    setField(form, "Contact Number", "09170000000");
    submit(form);
    expect(within(form).getByRole("status").textContent).toMatch(/Saving establishment/);
    expect(within(form).getByRole("button", { name: "Close establishment form" }).disabled).toBe(true);
    expect(field(form, "Contact Number").matches(":disabled")).toBe(true);
    rejectSave(new Error("Cannot connect to server. Please retry."));
    await waitFor(() => expect(within(form).getByRole("alert").textContent).toMatch(/Cannot connect/));
    expect(field(form, "Contact Number").value).toBe("09170000000");
    mockCtx.updateEstablishment.mockResolvedValueOnce({});
    submit(form);
    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/Existing Bakery updated successfully/));
    expect(document.querySelector("form.establishment-modal")).toBeNull();
  });
});

test("Sitio-only establishment edit preserves saved coordinates and device metadata", async () => {
  const form = openEditForm(501);
  expect(within(form).getByRole("option", { name: /Saved Sitio: Exact legacy Sitio/ })).toBeTruthy();
  fireEvent.change(within(form).getByLabelText("Sitio"), { target: { value: "manual" } });
  fireEvent.change(within(form).getByLabelText("Manual Sitio"), { target: { value: "Synthetic manual" } });
  const [id, payload] = await submittedEdit(form);
  expect(id).toBe(501);
  expect(payload).toEqual({ sitio: "Synthetic manual", sitio_reference: null });
});

/* ================================================================== */
/* Inspection notes in the Record Timeline                             */
/* ================================================================== */

describe("Record Timeline inspection notes", () => {
  test("shows general findings, follow-up instructions and requirement notes, each labelled", () => {
    const previous = mockCtx.inspections;
    mockCtx.inspections = [{
      id: 9001, establishment: 501, inspection_date: "2026-03-04", updated_at: "2026-03-04T08:00:00Z",
      inspector_name: "Ben Cruz", status_after_inspection: "for_completion",
      status_after_inspection_label: "For Completion", is_draft: false,
      findings: "Pests observed", remarks: "Return in 7 days",
      checklist_items: [
        { requirement_name: "Pest Control", is_complied: false, notes: "Rodents near the door" },
        { requirement_name: "Water", is_complied: true, notes: "" },
      ],
    }];
    try {
      const modal = openView(501);
      const notes = modal.querySelector(".timeline-inspection-notes");
      expect(notes).not.toBeNull();
      expect(notes.textContent).toContain("General Findings");
      expect(notes.textContent).toContain("Pests observed");
      expect(notes.textContent).toContain("Follow-up Instructions");
      expect(notes.textContent).toContain("Return in 7 days");
      expect(notes.textContent).toContain("Pest Control");
      expect(notes.textContent).toContain("Rodents near the door");
      expect(notes.textContent).not.toContain("Water");
    } finally {
      mockCtx.inspections = previous;
    }
  });
});
