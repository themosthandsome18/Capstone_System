/**
 * Inspection checklist for business types with no configured requirements.
 *
 * These fixtures intentionally include an unconfigured type. Its new-inspection
 * checklist stays empty instead of receiving a generic list; configured types
 * load their own rows, while saved drafts retain their recorded observations.
 */
import React from "react";
import { fetchSanitationRequirementState } from "../services/sanitationApi";
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

jest.mock(
  "react-router-dom",
  () => ({ useNavigate: () => jest.fn() }),
  { virtual: true }
);
let mockAuthUser = { username: "tester", display_name: "Maria Santos" };
jest.mock("../../auth/AuthContext", () => ({
  useAuth: () => ({ user: mockAuthUser }),
}));
jest.mock("../../shared/csvExport", () => ({
  datedCsvFilename: (name) => `${name}.csv`,
  exportCsv: jest.fn(),
}));

import InspectionManagement from "./InspectionManagement";

// The generic list the page used to substitute when no requirements matched.
const OLD_GENERIC_FALLBACK = [
  "1x1 picture of owner and employees",
  "Barangay Clearance of owner",
  "CTC/Cedula of owner and employees",
  "Certificate of 40-hour Training Course (Owner)",
  "Certificate of Potability of Product Water",
  "Chest X-ray Results (Owner & employees)",
  "DOH Operational Permit Certificate",
  "Potability of Water Supply - Microbiological Examination",
  "Potability of Water Supply - Physical/Chemical Examination",
  "Xerox copy of DTI/SEC/CDA",
];

const AMBULANT = {
  id: 24,
  name: "Ambulant Food Vendor",
  inspection_frequency: "monthly",
  requirements: [],
};

const WATER_STATION = {
  id: 8,
  name: "Water Refilling Station",
  inspection_frequency: "monthly",
  requirements: [
    { id: 1, requirement_name: "Water Potability Certificate", permit_size: "sp", is_required: true },
    { id: 2, requirement_name: "Health Certificate of Staff", permit_size: "sp", is_required: true },
    { id: 3, requirement_name: "Large Coverage Only Item", permit_size: "large", is_required: true },
  ],
};

function establishment(id, name, type, overrides = {}) {
  return {
    id,
    business_name: name,
    owner_name: "Owner",
    business_type: type.id,
    business_type_name: type.name,
    permit_size: "sp",
    barangay: "Daungan",
    address: "Pier Rd",
    inspection_frequency: "monthly",
    compliance_status: "no_permit",
    ...overrides,
  };
}

const mockCtx = {
  establishments: [
    establishment(701, "Fishball Cart", AMBULANT),
    establishment(702, "Aqua Station", WATER_STATION),
  ],
  inspections: [],
  businessTypes: [AMBULANT, WATER_STATION],
  loading: false,
  error: "",
  createInspection: jest.fn(() => Promise.resolve({})),
  updateInspection: jest.fn(() => Promise.resolve({})),
};

jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => mockCtx,
}));

async function openInspection(businessName) {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText(`Conduct inspection for ${businessName}`));
  await waitFor(() => expect(screen.queryByText("Loading current requirements...")).toBeNull());
  return document.querySelector(".inspection-modal");
}

function checklistNames(modal) {
  return [...modal.querySelectorAll(".inspection-checklist-box .inspection-requirement-name")].map(
    (span) => span.textContent
  );
}

async function submittedPayload(modal) {
  fireEvent.click(within(modal).getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
  return mockCtx.createInspection.mock.calls[0][0];
}

beforeEach(() => {
  jest.clearAllMocks();
  fetchSanitationRequirementState.mockImplementation(async id => {
    const e = mockCtx.establishments.find(row => row.id === id);
    const requirements = (mockCtx.businessTypes.find(row => row.id === e.business_type)?.requirements || []).filter(row => row.permit_size === e.permit_size);
    return { establishment_id: id, base_inspection_id: null, zero_requirements: !requirements.length,
      requirements: requirements.map(row => ({ requirement_id: row.id, name: row.requirement_name, is_complied: false, from_base: false })) };
  });
  mockCtx.createInspection.mockImplementation(async payload => {
    const e = mockCtx.establishments.find(row => row.id === payload.establishment);
    const requirements = (mockCtx.businessTypes.find(row => row.id === e.business_type)?.requirements || []).filter(row => row.permit_size === e.permit_size);
    return { ...payload, id: 999, base_inspection_known_empty: true, checklist_items: payload.checklist_items.map((row,i) => ({ ...row, id: 9000+i })),
      expected_requirement_catalogue: { version: 1, business_type_id: e.business_type, permit_size: e.permit_size,
        requirements: requirements.map(row => [row.id, row.requirement_name, true]) } };
  });
  mockCtx.updateInspection.mockResolvedValue({ status_after_inspection: "for_completion" });
});
afterEach(cleanup);

describe("business type with no configured requirements", () => {
  test("shows an honest empty state instead of a generic checklist", async () => {
    const modal = await openInspection("Fishball Cart");

    expect(within(modal).getByText("No requirements configured yet.")).toBeTruthy();
    expect(checklistNames(modal)).toEqual([]);
    OLD_GENERIC_FALLBACK.forEach((name) =>
      expect(within(modal).queryByText(name)).toBeNull()
    );
  });

  test("submits no fabricated checklist items", async () => {
    const modal = await openInspection("Fishball Cart");
    // Unconfigured types can retain draft evidence, never fabricate requirements.

    const payload = await submittedPayload(modal);

    expect(payload.establishment).toBe(701);
    expect(payload.checklist_items).toEqual([]);
  });

  test("the same holds for Large coverage", async () => {
    mockCtx.establishments = [
      establishment(701, "Fishball Cart", AMBULANT, { permit_size: "large" }),
    ];
    try {
      const modal = await openInspection("Fishball Cart");
      expect(checklistNames(modal)).toEqual([]);

      const payload = await submittedPayload(modal);
      expect(payload.checklist_items).toEqual([]);
    } finally {
      mockCtx.establishments = [
        establishment(701, "Fishball Cart", AMBULANT),
        establishment(702, "Aqua Station", WATER_STATION),
      ];
    }
  });
});

describe("business type with configured requirements (unchanged)", () => {
  test("loads exactly the configured requirements for its permit coverage", async () => {
    const modal = await openInspection("Aqua Station");

    expect(checklistNames(modal)).toEqual([
      "Water Potability Certificate",
      "Health Certificate of Staff",
    ]);
    expect(within(modal).queryByText("No requirements configured yet.")).toBeNull();
    OLD_GENERIC_FALLBACK.forEach((name) =>
      expect(within(modal).queryByText(name)).toBeNull()
    );
  });

  test("submits the configured checklist items", async () => {
    const modal = await openInspection("Aqua Station");
    // No manual status is submitted; the server calculates it from saved rows.

    const payload = await submittedPayload(modal);

    expect(payload.checklist_items.map((item) => item.requirement_name)).toEqual([
      "Water Potability Certificate",
      "Health Certificate of Staff",
    ]);
  });
});

/* ------------------------------------------------------------------ */
/* Automatic result and unconfigured requirements                       */
/* ------------------------------------------------------------------ */

describe("automatic result and zero configured requirements", () => {
  test("manual overall status is unavailable", async () => {
    const modal = await openInspection("Aqua Station");
    expect(within(modal).queryByText("Status After Inspection")).toBeNull();
    expect(within(modal).getByText("Automatic inspection result")).toBeTruthy();
  });
  test("unconfigured type can save evidence but cannot finalize", async () => {
    const modal = await openInspection("Fishball Cart");
    expect(within(modal).getByText("Submit Inspection").disabled).toBe(true);
    const payload = await submittedPayload(modal);
    expect(payload.checklist_items).toEqual([]);
    expect(payload).not.toHaveProperty("status_after_inspection");
  });
});

/* ------------------------------------------------------------------ */
/* Reopening drafts vs creating new inspections                         */
/* ------------------------------------------------------------------ */

// The page builds "today" from the local date, not UTC, so match that here or
// the same-day case silently stops being a same-day case.
const TODAY = (() => {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
})();

// The page derives each row's latest inspection from the inspections list,
// so that is where a pre-existing inspection has to be injected.
function withLatestInspection(latestInspection) {
  const previous = mockCtx.inspections;
  mockCtx.inspections = [{ establishment: 701, ...latestInspection }];
  return () => {
    mockCtx.inspections = previous;
  };
}

describe("same-day inspections", () => {
  test("a finalized inspection dated today is never overwritten", async () => {
    const restore = withLatestInspection({
      id: 555,
      is_draft: false,
      inspection_date: TODAY,
      status_after_inspection: "violation",
      findings: "Earlier visit",
      checklist_items: [],
    });

    try {
      const modal = await openInspection("Fishball Cart");

      fireEvent.click(within(modal).getByText("Save Draft"));

      await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
      expect(mockCtx.updateInspection).not.toHaveBeenCalled();
      expect(mockCtx.createInspection.mock.calls[0][0].findings).toBe("");
    } finally {
      restore();
    }
  });

  test("an existing draft is reopened and updated in place", async () => {
    const restore = withLatestInspection({
      id: 556,
      is_draft: true,
      inspection_date: TODAY,
      status_after_inspection: "upcoming",
      findings: "Half-finished",
      checklist_items: [],
    });

    try {
      const modal = await openInspection("Fishball Cart");
      fireEvent.click(within(modal).getByText("Save Draft"));

      await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
      expect(mockCtx.updateInspection.mock.calls[0][0]).toBe(556);
      expect(mockCtx.createInspection).not.toHaveBeenCalled();
    } finally {
      restore();
    }
  });

  test("a draft from an earlier day is still reopened", async () => {
    const restore = withLatestInspection({
      id: 557,
      is_draft: true,
      inspection_date: "2026-01-05",
      status_after_inspection: "for_completion",
      checklist_items: [],
    });

    try {
      const modal = await openInspection("Fishball Cart");
      fireEvent.click(within(modal).getByText("Save Draft"));

      await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
      expect(mockCtx.updateInspection.mock.calls[0][0]).toBe(557);
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Inspector attribution                                                */
/* ------------------------------------------------------------------ */

function withUser(user) {
  const previous = mockAuthUser;
  mockAuthUser = user;
  return () => {
    mockAuthUser = previous;
  };
}

function inspectorField(modal) {
  return within(modal)
    .getByText("Sanitary Inspector (Auto-Assigned)")
    .closest("label");
}

describe("inspector attribution", () => {
  test("uses the logged-in user's real name", async () => {
    const restore = withUser({ username: "msantos", display_name: "Maria Santos" });

    try {
      const modal = await openInspection("Fishball Cart");
      expect(within(inspectorField(modal)).getByText("Maria Santos")).toBeTruthy();

      const payload = await submittedPayload(modal);
      expect(payload.inspector_name).toBe("Maria Santos");
    } finally {
      restore();
    }
  });

  test("falls back to the username when there is no display name", async () => {
    const restore = withUser({ username: "msantos" });

    try {
      const modal = await openInspection("Fishball Cart");
      expect(within(inspectorField(modal)).getByText("msantos")).toBeTruthy();

      const payload = await submittedPayload(modal);
      expect(payload.inspector_name).toBe("msantos");
    } finally {
      restore();
    }
  });

  test("builds a name from first and last name when that is all there is", async () => {
    const restore = withUser({
      username: "jsmith",
      first_name: "Jose",
      last_name: "Rizal",
    });

    try {
      const modal = await openInspection("Fishball Cart");
      expect(within(inspectorField(modal)).getByText("Jose Rizal")).toBeTruthy();
    } finally {
      restore();
    }
  });

  test("never invents a person when the account has no name at all", async () => {
    const restore = withUser({ username: "inspector_juan" });

    try {
      const modal = await openInspection("Fishball Cart");
      expect(within(modal).queryByText(/Juan Dela Cruz/)).toBeNull();
      expect(within(modal).queryByText(/Maria Santos/)).toBeNull();
      expect(within(inspectorField(modal)).getByText("inspector_juan")).toBeTruthy();
    } finally {
      restore();
    }
  });

  test("makes no unverifiable claim about the inspector", async () => {
    const modal = await openInspection("Fishball Cart");

    expect(within(modal).queryByText(/Verified Inspector/)).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/* Checklist starting state                                             */
/* ------------------------------------------------------------------ */

function checkboxes(modal) {
  return [...modal.querySelectorAll(".inspection-checklist-box input[type=checkbox]")];
}

describe("checklist starting state", () => {
  function withEstablishment(overrides) {
    const previous = mockCtx.establishments;
    mockCtx.establishments = [
      establishment(702, "Aqua Station", WATER_STATION, overrides),
    ];
    return () => {
      mockCtx.establishments = previous;
    };
  }

  test("a for_completion establishment starts with nothing ticked", async () => {
    const restore = withEstablishment({ compliance_status: "for_completion" });

    try {
      const modal = await openInspection("Aqua Station");
      const boxes = checkboxes(modal);

      expect(boxes).toHaveLength(2);
      expect(boxes.every((box) => box.checked)).toBe(false);
      expect(boxes.some((box) => box.checked)).toBe(false);
    } finally {
      restore();
    }
  });

  test("a good_standing establishment also starts with nothing ticked", async () => {
    const restore = withEstablishment({ compliance_status: "good_standing" });

    try {
      const modal = await openInspection("Aqua Station");
      expect(checkboxes(modal).some((box) => box.checked)).toBe(false);
    } finally {
      restore();
    }
  });

  test("a saved draft still restores its own ticks", async () => {
    const restoreEstablishment = withEstablishment({
      compliance_status: "for_completion",
    });
    const previousInspections = mockCtx.inspections;
    mockCtx.inspections = [
      {
        establishment: 702,
        id: 558,
        is_draft: true,
        inspection_date: "2026-01-05",
        status_after_inspection: "for_completion",
        checklist_items: [
          { requirement_name: "Water Potability Certificate", is_complied: true, notes: "" },
          { requirement_name: "Health Certificate of Staff", is_complied: false, notes: "" },
        ],
      },
    ];

    try {
      const modal = await openInspection("Aqua Station");
      expect(checkboxes(modal).map((box) => box.checked)).toEqual([true, false]);
    } finally {
      mockCtx.inspections = previousInspections;
      restoreEstablishment();
    }
  });

  test("the form's warning matches the rule it actually applies", async () => {
    const modal = await openInspection("Aqua Station");

    expect(within(modal).queryByText(/auto-set to/i)).toBeNull();
  });
});

/* ------------------------------------------------------------------ */
/* Next due date rule                                                   */
/* ------------------------------------------------------------------ */

import { getSuggestedNextDueDate } from "./InspectionManagement";

describe("getSuggestedNextDueDate", () => {
  test("annual adds one year", async () => {
    expect(getSuggestedNextDueDate("2026-03-15", "annual")).toBe("2027-03-15");
  });

  test("quarterly adds three months", async () => {
    expect(getSuggestedNextDueDate("2026-03-15", "quarterly")).toBe("2026-06-15");
  });

  test("monthly adds one month", async () => {
    expect(getSuggestedNextDueDate("2026-03-15", "monthly")).toBe("2026-04-15");
  });

  test("an unknown frequency suggests nothing", async () => {
    expect(getSuggestedNextDueDate("2026-03-15", "fortnightly")).toBe("");
    expect(getSuggestedNextDueDate("2026-03-15", "")).toBe("");
    expect(getSuggestedNextDueDate("2026-03-15", undefined)).toBe("");
  });

  test("a month end rolls back to a real date", async () => {
    expect(getSuggestedNextDueDate("2026-01-31", "monthly")).toBe("2026-02-28");
  });

  test("no inspection date suggests nothing", async () => {
    expect(getSuggestedNextDueDate("", "monthly")).toBe("");
  });
});

/* ------------------------------------------------------------------ */
/* Pagination                                                           */
/* ------------------------------------------------------------------ */

const { exportCsv } = require("../../shared/csvExport");

function manyEstablishments(count) {
  return Array.from({ length: count }, (_, index) =>
    establishment(1000 + index, `Stall ${String(index + 1).padStart(2, "0")}`, AMBULANT)
  );
}

function withManyRows(count) {
  const previous = mockCtx.establishments;
  mockCtx.establishments = manyEstablishments(count);
  return () => {
    mockCtx.establishments = previous;
  };
}

function rowNames() {
  return [...document.querySelectorAll(".inspection-table-card tbody tr td:first-child strong")].map(
    (cell) => cell.textContent
  );
}

function pageLabel() {
  return document.querySelector(".inspection-pagination p").textContent;
}

function pageButtons() {
  return [...document.querySelectorAll(".inspection-pagination button")];
}

describe("pagination", () => {
  test("shows 10 rows per page and counts the pages", async () => {
    const restore = withManyRows(25);

    try {
      render(<InspectionManagement />);

      expect(rowNames()).toHaveLength(10);
      expect(rowNames()[0]).toBe("Stall 01");
      expect(pageLabel()).toContain("Page 1 of 3");
    } finally {
      restore();
    }
  });

  test("next and previous move between pages", async () => {
    const restore = withManyRows(25);

    try {
      render(<InspectionManagement />);
      const [previous, next] = pageButtons();

      expect(previous.disabled).toBe(true);

      fireEvent.click(next);
      expect(rowNames()[0]).toBe("Stall 11");
      expect(pageLabel()).toContain("Page 2 of 3");

      fireEvent.click(next);
      expect(rowNames()).toHaveLength(5);
      expect(pageLabel()).toContain("Page 3 of 3");
      expect(pageButtons()[1].disabled).toBe(true);

      fireEvent.click(pageButtons()[0]);
      expect(pageLabel()).toContain("Page 2 of 3");
    } finally {
      restore();
    }
  });

  test("changing the search resets to the first page", async () => {
    const restore = withManyRows(25);

    try {
      render(<InspectionManagement />);
      fireEvent.click(pageButtons()[1]);
      expect(pageLabel()).toContain("Page 2 of 3");

      fireEvent.change(screen.getByPlaceholderText("Search records..."), {
        target: { value: "Stall" },
      });

      expect(pageLabel()).toContain("Page 1 of 3");
      expect(rowNames()[0]).toBe("Stall 01");
    } finally {
      restore();
    }
  });

  test("the CSV export covers every filtered row, not just the page", async () => {
    const restore = withManyRows(25);

    try {
      render(<InspectionManagement />);
      fireEvent.click(screen.getByText("Export CSV"));

      expect(exportCsv).toHaveBeenCalledTimes(1);
      expect(exportCsv.mock.calls[0][2]).toHaveLength(25);
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Inspection history and read-only detail                              */
/* ------------------------------------------------------------------ */

const HISTORY = [
  {
    id: 801,
    establishment: 701,
    inspection_date: "2026-01-10",
    next_due_date: "2026-02-10",
    inspector_name: "Ana Reyes",
    status_after_inspection: "good_standing",
    status_after_inspection_label: "Good Standing",
    is_draft: false,
    findings: "All clear in January",
    remarks: "",
    checklist_items: [],
  },
  {
    id: 802,
    establishment: 701,
    inspection_date: "2026-03-04",
    next_due_date: "2026-04-04",
    inspector_name: "Ben Cruz",
    status_after_inspection: "violation",
    status_after_inspection_label: "Violation",
    is_draft: false,
    findings: "Pests observed",
    remarks: "Notice issued",
    checklist_items: [
      { requirement_name: "Pest Control", is_complied: false, notes: "Rodents" },
      { requirement_name: "Waste Disposal", is_complied: true, notes: "" },
    ],
  },
  {
    id: 803,
    establishment: 701,
    inspection_date: "2026-02-02",
    next_due_date: null,
    inspector_name: "Ana Reyes",
    status_after_inspection: "for_completion",
    status_after_inspection_label: "For Completion",
    is_draft: true,
    findings: "Half done",
    remarks: "",
    checklist_items: [],
  },
  {
    id: 804,
    establishment: 702,
    inspection_date: "2026-03-09",
    next_due_date: "2026-04-09",
    inspector_name: "Someone Else",
    status_after_inspection: "good_standing",
    status_after_inspection_label: "Good Standing",
    is_draft: false,
    findings: "Different establishment",
    remarks: "",
    checklist_items: [],
  },
];

function withHistory() {
  const previous = mockCtx.inspections;
  mockCtx.inspections = HISTORY;
  return () => {
    mockCtx.inspections = previous;
  };
}

function openHistory(businessName) {
  render(<InspectionManagement />);
  fireEvent.click(
    screen.getByLabelText(`View inspection history for ${businessName}`)
  );
  return document.querySelector(".inspection-history-modal");
}

function historyRows(modal) {
  return [...modal.querySelectorAll(".inspection-history-row")];
}

describe("inspection history", () => {
  test("lists only that establishment's inspections, newest first", async () => {
    const restore = withHistory();

    try {
      const modal = openHistory("Fishball Cart");
      const dates = historyRows(modal).map(
        (row) => row.querySelector(".inspection-history-date").textContent
      );

      expect(historyRows(modal)).toHaveLength(3);
      expect(dates).toEqual(["2026-03-04", "2026-02-02", "2026-01-10"]);
      expect(within(modal).queryByText("Someone Else")).toBeNull();
    } finally {
      restore();
    }
  });

  test("labels drafts", async () => {
    const restore = withHistory();

    try {
      const modal = openHistory("Fishball Cart");

      expect(within(modal).getAllByText("Draft")).toHaveLength(1);
    } finally {
      restore();
    }
  });

  test("shows the inspector, status and next due of each", async () => {
    const restore = withHistory();

    try {
      const modal = openHistory("Fishball Cart");
      const latest = historyRows(modal)[0];

      expect(within(latest).getByText("Ben Cruz")).toBeTruthy();
      expect(within(latest).getByText("Non-Compliant")).toBeTruthy();
      expect(within(latest).getByText("2026-04-04")).toBeTruthy();
    } finally {
      restore();
    }
  });

  test("says so when there are no inspections yet", async () => {
    const modal = openHistory("Fishball Cart");

    expect(within(modal).getByText("No inspections recorded yet.")).toBeTruthy();
  });
});

describe("read-only inspection detail", () => {
  function openDetail() {
    const modal = openHistory("Fishball Cart");
    fireEvent.click(historyRows(modal)[0]);
    return document.querySelector(".inspection-detail-modal");
  }

  test("shows the inspection's fields and checklist", async () => {
    const restore = withHistory();

    try {
      const detail = openDetail();

      expect(within(detail).getByText("Pests observed")).toBeTruthy();
      expect(within(detail).getByText("Notice issued")).toBeTruthy();
      expect(within(detail).getByText("Pest Control")).toBeTruthy();
      expect(within(detail).getByText("Waste Disposal")).toBeTruthy();
      expect(within(detail).getByText("Rodents")).toBeTruthy();
    } finally {
      restore();
    }
  });

  test("marks each checklist item complied or not", async () => {
    const restore = withHistory();

    try {
      const detail = openDetail();
      const states = [...detail.querySelectorAll(".inspection-detail-check")].map(
        (item) => item.textContent
      );

      expect(states.join(" ")).toContain("Not complied");
      expect(states.join(" ")).toContain("Complied");
    } finally {
      restore();
    }
  });

  test("offers no way to edit or save from the detail view", async () => {
    const restore = withHistory();

    try {
      const detail = openDetail();

      expect(within(detail).queryByText("Submit Inspection")).toBeNull();
      expect(within(detail).queryByText("Save Draft")).toBeNull();
      expect(detail.querySelectorAll("input, textarea, select")).toHaveLength(0);
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Calendar                                                             */
/* ------------------------------------------------------------------ */

function openCalendar() {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByText("Calendar View"));
  return document.querySelector(".inspection-calendar-card");
}

function goToMonth(calendar, isoMonth) {
  // Step back from the current month until the target month is showing.
  for (let step = 0; step < 48; step += 1) {
    const title = calendar.querySelector(
      ".inspection-calendar-header strong"
    ).textContent;
    if (title === isoMonth) return;
    fireEvent.click(within(calendar).getByLabelText("Previous month"));
  }
  throw new Error(`Could not reach ${isoMonth}`);
}

function calendarEventLabels(calendar) {
  return [...calendar.querySelectorAll(".calendar-event")].map(
    (event) => event.textContent
  );
}

describe("calendar events", () => {
  test("plots a finalized inspection on the date it happened", async () => {
    const restore = withHistory();

    try {
      const calendar = openCalendar();
      goToMonth(calendar, "March 2026");

      expect(calendarEventLabels(calendar).join(" ")).toContain("Inspected");
    } finally {
      restore();
    }
  });

  test("does not plot a draft as a completed inspection", async () => {
    const restore = withHistory();

    try {
      const calendar = openCalendar();
      goToMonth(calendar, "February 2026");
      const inspected = [...calendar.querySelectorAll(".calendar-event")].filter(
        (event) => event.textContent.includes("Inspected")
      );

      expect(inspected).toHaveLength(0);
    } finally {
      restore();
    }
  });

  test("still plots due and overdue events", async () => {
    const restore = withHistory();

    try {
      const calendar = openCalendar();
      goToMonth(calendar, "April 2026");
      const labels = calendarEventLabels(calendar).join(" ");

      expect(labels).toMatch(/Overdue|Upcoming Due/);
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Historical observation evidence                                     */
/* ------------------------------------------------------------------ */

function checkboxesIn(modal) {
  return [...modal.querySelectorAll(".inspection-checklist-box input[type=checkbox]")];
}

describe("historical draft checklist preservation", () => {
  const historicalItems = [
    {
      id: 901,
      requirement_name: "  Historical permit copy  ",
      is_complied: true,
      notes: "  Signed copy\n  reviewed  ",
    },
    {
      id: 902,
      requirement_name: "Duplicate historical requirement",
      is_complied: false,
      notes: "First recorded observation",
    },
    {
      id: 903,
      requirement_name: "Duplicate historical requirement",
      is_complied: true,
      notes: "Second recorded observation",
    },
    {
      id: 904,
      requirement_name: "Water Potability Certificate",
      is_complied: true,
      notes: "Original item still in catalogue",
    },
  ];

  function savedDraft(items = historicalItems, overrides = {}) {
    return {
      id: 790,
      establishment: 702,
      is_draft: true,
      inspection_date: "2026-01-05",
      status_after_inspection: "upcoming",
      findings: "Recorded draft findings",
      remarks: "Recorded draft remarks",
      checklist_items: items.map((item) => ({ ...item })),
      ...overrides,
    };
  }

  async function saveDraftPayload(modal, expectedCalls = 1) {
    fireEvent.click(within(modal).getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(expectedCalls));
    return mockCtx.updateInspection.mock.calls[expectedCalls - 1][1];
  }

  test("reopens exactly the recorded items instead of replacing them with the current catalogue", async () => {
    const restore = withLatestInspection(savedDraft());
    try {
      const modal = await openInspection("Aqua Station");
      expect(checklistNames(modal)).toEqual(historicalItems.map((item) => item.requirement_name));
      expect(checkboxesIn(modal).map((box) => box.checked)).toEqual([true, false, true, true]);
      expect(within(modal).queryByText("Health Certificate of Staff")).toBeNull();
      expect(within(modal).getByText(/This draft retains its saved checklist/)).toBeTruthy();
      expect(within(modal).queryByText("Status After Inspection")).toBeNull();
    } finally {
      restore();
    }
  });

  test("saving an older draft retains row IDs, exact names, compliance and per-item notes", async () => {
    const restore = withLatestInspection(savedDraft());
    try {
      const payload = await saveDraftPayload(await openInspection("Aqua Station"));
      expect(mockCtx.updateInspection.mock.calls[0][0]).toBe(790);
      expect(payload.checklist_items).toEqual(historicalItems);
      expect(payload).not.toHaveProperty("status_after_inspection");
      expect(payload.is_draft).toBe(true);
      expect(mockCtx.createInspection).not.toHaveBeenCalled();
    } finally {
      restore();
    }
  });

  test("duplicate historical names remain distinct when one observation is changed", async () => {
    const restore = withLatestInspection(savedDraft());
    try {
      const modal = await openInspection("Aqua Station");
      const boxes = checkboxesIn(modal);
      expect(boxes).toHaveLength(historicalItems.length);
      fireEvent.click(boxes[1]);
      const payload = await saveDraftPayload(modal);
      expect(payload.checklist_items).toEqual(historicalItems.map((item, index) => (
        index === 1 ? { ...item, is_complied: true } : item
      )));
      expect(within(modal).queryByText("Status After Inspection")).toBeNull();
    } finally {
      restore();
    }
  });

  test("an intentionally empty saved draft stays empty even if requirements now exist", async () => {
    const restore = withLatestInspection(savedDraft([]));
    try {
      const modal = await openInspection("Aqua Station");
      expect(checklistNames(modal)).toEqual([]);
      expect(within(modal).getByText("No checklist items were recorded in this saved draft.")).toBeTruthy();
      expect((await saveDraftPayload(modal)).checklist_items).toEqual([]);
    } finally {
      restore();
    }
  });

  test("save, reload and resave do not append, deduplicate or discard historical observations", async () => {
    const restore = withLatestInspection(savedDraft());
    try {
      const first = await saveDraftPayload(await openInspection("Aqua Station"));
      expect(first.checklist_items).toEqual(historicalItems);
      cleanup();
      mockCtx.inspections = [savedDraft(first.checklist_items)];
      const second = await saveDraftPayload(await openInspection("Aqua Station"), 2);
      expect(second.checklist_items).toEqual(first.checklist_items);
      expect(second.checklist_items).toHaveLength(historicalItems.length);
      expect(second).not.toHaveProperty("status_after_inspection");
    } finally {
      restore();
    }
  });

  test("a new visit after a finalized inspection still starts from the current catalogue", async () => {
    const restore = withLatestInspection(savedDraft(historicalItems, { is_draft: false }));
    try {
      const modal = await openInspection("Aqua Station");
      expect(checklistNames(modal)).toEqual(["Water Potability Certificate", "Health Certificate of Staff"]);
      expect(checkboxesIn(modal).every((box) => !box.checked)).toBe(true);
      expect(within(modal).queryByText("Status After Inspection")).toBeNull();

      const payload = await submittedPayload(modal);
      expect(payload.checklist_items.every((item) => !Object.hasOwn(item, "id"))).toBe(true);
      expect(payload.checklist_items.every((item) => item.notes === "")).toBe(true);
      expect(mockCtx.updateInspection).not.toHaveBeenCalled();
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Inspection notes are visible wherever inspections are viewed         */
/* ------------------------------------------------------------------ */

describe("inspection notes visibility", () => {
  const FINDINGS = "  Line one\n\tline two  ";
  const FOLLOW_UP = "Return in 7 days\nBring the permit";
  const NOTED = {
    ...HISTORY[1],
    findings: FINDINGS,
    remarks: FOLLOW_UP,
    checklist_items: [
      { requirement_name: "Pest Control", is_complied: false, notes: "  Rodents near\nthe back door " },
      { requirement_name: "Waste Disposal", is_complied: true, notes: "" },
    ],
  };
  const SILENT = { ...HISTORY[0], findings: "", remarks: "", checklist_items: [
    { requirement_name: "Pest Control", is_complied: true, notes: "" }] };

  function withInspections(rows) {
    const previous = mockCtx.inspections;
    mockCtx.inspections = rows;
    return () => { mockCtx.inspections = previous; };
  }

  test("history rows show a Notes indicator only when the inspection has a note", () => {
    const restore = withInspections([NOTED, SILENT]);
    try {
      const modal = openHistory("Fishball Cart");
      const [noted, silent] = historyRows(modal);
      expect(within(noted).getByText("Has notes")).toBeTruthy();
      expect(within(silent).queryByText("Has notes")).toBeNull();
    } finally {
      restore();
    }
  });

  test("a requirement note alone also counts as a note", () => {
    const restore = withInspections([{ ...SILENT, checklist_items: [
      { requirement_name: "Pest Control", is_complied: true, notes: "Only an item note" }] }]);
    try {
      expect(within(historyRows(openHistory("Fishball Cart"))[0]).getByText("Has notes")).toBeTruthy();
    } finally {
      restore();
    }
  });

  test("the detail labels every note type and keeps its exact text", () => {
    const restore = withInspections([NOTED]);
    try {
      const modal = openHistory("Fishball Cart");
      fireEvent.click(historyRows(modal)[0]);
      const detail = document.querySelector(".inspection-detail-modal");
      expect(within(detail).getByText("General Findings")).toBeTruthy();
      expect(within(detail).getByText("Follow-up Instructions")).toBeTruthy();
      const texts = [...detail.querySelectorAll(".inspection-note-text")].map((node) => node.textContent);
      expect(texts).toEqual([FINDINGS, FOLLOW_UP, "  Rodents near\nthe back door "]);
      const itemNote = detail.querySelector(".inspection-detail-check .inspection-detail-note");
      expect(itemNote.textContent).toContain("Note");
      // An item without a note shows no empty note.
      expect(detail.querySelectorAll(".inspection-detail-note")).toHaveLength(1);
    } finally {
      restore();
    }
  });
});

/* ------------------------------------------------------------------ */
/* Finding #3: one quiet refresh after submitting a new inspection      */
/* ------------------------------------------------------------------ */

describe("submit refreshes quietly, once", () => {
  async function submitNew() {
    const modal = await openInspection("Aqua Station");
    fireEvent.click(within(modal).getByText("Submit Inspection"));
    await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
    return modal;
  }

  test("the draft created on the way to finalizing does not start its own reload", async () => {
    mockCtx.refreshAfterInspectionSave = jest.fn();
    await submitNew();
    expect(mockCtx.createInspection).toHaveBeenCalledTimes(1);
    expect(mockCtx.createInspection.mock.calls[0][1]).toEqual({ refresh: false });
    // The finalize request refreshes by itself; no extra reload from the form.
    await waitFor(() => expect(screen.queryByText(/Inspection finalized/)).toBeTruthy());
    expect(mockCtx.refreshAfterInspectionSave).not.toHaveBeenCalled();
  });

  test("Save Draft keeps its own refresh", async () => {
    mockCtx.refreshAfterInspectionSave = jest.fn();
    const modal = await openInspection("Aqua Station");
    fireEvent.click(within(modal).getByText("Save Draft"));
    await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
    expect(mockCtx.createInspection.mock.calls[0][1]).toEqual({ refresh: true });
  });

  test("if finalizing fails after the draft was created, the lists are still refreshed and the form keeps its values", async () => {
    mockCtx.refreshAfterInspectionSave = jest.fn();
    mockCtx.updateInspection.mockRejectedValueOnce({ status: 409, details: { code: "inspection_state_changed" } });
    const modal = await submitNew();
    await waitFor(() => expect(within(modal).getByRole("alert").textContent).toContain("Another inspection was finalized"));
    expect(mockCtx.refreshAfterInspectionSave).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".inspection-modal")).not.toBe(null);
  });
});
