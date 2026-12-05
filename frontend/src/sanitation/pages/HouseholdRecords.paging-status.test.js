/**
 * Household fixes before the defense (owner-approved design):
 * 1. Real paging of the household list (10 / 25 / 50 rows, "x–y of N", ‹ › and page numbers with
 *    ellipsis; filter and search changes go back to page 1; a refresh keeps the page if it still
 *    exists) and a "House No." column ("—" when empty) that search also reads.
 * 2. High Risk Households: the per-barangay chart for All barangays; for ONE barangay a status
 *    breakdown and risk indicators instead (empty state when it has no households).
 * 3. The status is AUTOMATIC (owner decision before the defense; replaces the manual status of
 *    0042bf8): no status control; a read-only pill next to Survey Date shows the status the server
 *    will compute, live, with the same rule (shared table householdStatusRule.fixture.json).
 */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const mockCreate = jest.fn();
const mockUpdate = jest.fn();
const mockReload = jest.fn();
let mockRecords = [];
jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({
  householdStatus: "success", householdReady: true, householdHasData: true, householdError: "",
  reloadHouseholds: mockReload, barangays: [], householdRecords: mockRecords,
  householdDashboardData: mockRecords.length ? {
    riskByBarangay: [{ barangay: "Daungan", atRisk: 3 }, { barangay: "Lual", atRisk: 1 }],
  } : null,
  loading: false, error: null, createHousehold: mockCreate, updateHousehold: mockUpdate,
}) }));

/* eslint-disable import/first */
import HouseholdRecords, { computeHouseholdStatus } from "./HouseholdRecords";
import ruleTable from "./householdStatusRule.fixture.json";
/* eslint-enable import/first */

function household(n, overrides = {}) {
  return {
    id: n, household_code: `HH-20261205-${String(n).padStart(4, "0")}`, household_head: `Head ${String(n).padStart(3, "0")}`,
    barangay: "Daungan", address: "", house_number: n % 3 === 0 ? "" : `No. ${n}`, sitio: "", male_count: 1,
    female_count: 1, total_members: 2, toilet_type: "water_sealed", toilet_type_label: "Water-Sealed",
    septic_tank_type: "vault_sealed", water_level: "level_3", water_level_label: "Level III", water_source: "Deep well",
    waste_disposal: "collected", waste_disposal_label: "Collected by LGU", status: "good_standing",
    status_label: "Good Standing", remarks: "", latitude: null, longitude: null, last_survey_date: "2026-12-01",
    // newest first: a higher n was updated later
    updated_at: new Date(Date.UTC(2026, 11, 1, 0, 0, n)).toISOString(), ...overrides,
  };
}

const rows = () => [...document.querySelectorAll(".household-table-wrap tbody tr")];
const codes = () => rows().map((row) => row.querySelector("td").textContent);
const pager = () => screen.getByRole("navigation", { name: "Household pages" });
const range = () => pager().querySelector(".activity-pager-range").textContent;
// Page buttons show the first, the current ±1 and the last page: walk there with "Next page".
const goToPage = (target) => {
  while (!range().startsWith(`${(target - 1) * 10 + 1}–`)) {
    fireEvent.click(within(pager()).getByRole("button", { name: "Next page" }));
  }
};

beforeEach(() => {
  mockCreate.mockReset().mockResolvedValue({});
  mockUpdate.mockReset().mockResolvedValue({});
  mockReload.mockReset();
  mockRecords = Array.from({ length: 57 }, (_, i) => household(i + 1));
});

describe("paging and House No.", () => {
  test("10 rows a page by default, x–y of N, next / previous / numbers with an ellipsis", () => {
    render(<HouseholdRecords />);
    expect(rows()).toHaveLength(10);
    expect(range()).toBe("1–10 of 57");
    expect(codes()[0]).toBe("HH-20261205-0057");
    const nav = within(pager());
    expect(nav.getByRole("button", { name: "Page 1" })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("button", { name: "Page 6" })).toBeInTheDocument();
    expect(pager()).toHaveTextContent("…");
    fireEvent.click(nav.getByRole("button", { name: "Next page" }));
    expect(range()).toBe("11–20 of 57");
    expect(codes()[0]).toBe("HH-20261205-0047");
    fireEvent.click(nav.getByRole("button", { name: "Page 6" }));
    expect(range()).toBe("51–57 of 57");
    expect(rows()).toHaveLength(7);
    expect(nav.getByRole("button", { name: "Next page" })).toBeDisabled();
    fireEvent.click(nav.getByRole("button", { name: "Previous page" }));
    expect(range()).toBe("41–50 of 57");
  });

  test("25 and 50 rows per page", () => {
    render(<HouseholdRecords />);
    fireEvent.change(within(pager()).getByRole("combobox"), { target: { value: "25" } });
    expect(rows()).toHaveLength(25);
    expect(range()).toBe("1–25 of 57");
    fireEvent.change(within(pager()).getByRole("combobox"), { target: { value: "50" } });
    expect(rows()).toHaveLength(50);
    fireEvent.click(within(pager()).getByRole("button", { name: "Next page" }));
    expect(range()).toBe("51–57 of 57");
  });

  test("barangay, status and search changes go back to page 1", () => {
    mockRecords = [...mockRecords, ...Array.from({ length: 30 }, (_, i) => household(100 + i, { barangay: "Lual" }))];
    render(<HouseholdRecords />);
    const toPage3 = () => goToPage(3);
    toPage3();
    fireEvent.change(screen.getByRole("combobox", { name: "Barangay filter" }), { target: { value: "Daungan" } });
    expect(range()).toBe("1–10 of 57");
    toPage3();
    fireEvent.change(screen.getByRole("combobox", { name: "Status filter" }), { target: { value: "good_standing" } });
    expect(range()).toMatch(/^1–10 of /);
    toPage3();
    fireEvent.change(screen.getByPlaceholderText("Search households..."), { target: { value: "Head" } });
    expect(range()).toMatch(/^1–10 of /);
  });

  test("a refresh keeps the page while it still exists", () => {
    const { rerender } = render(<HouseholdRecords />);
    goToPage(3);
    mockRecords = [...mockRecords, household(200)];
    rerender(<HouseholdRecords />);
    expect(range()).toBe("21–30 of 58");
    mockRecords = mockRecords.slice(0, 15);
    rerender(<HouseholdRecords />);
    expect(range()).toBe("11–15 of 15");
  });

  test("House No. column, a dash when empty, and search reads it", () => {
    render(<HouseholdRecords />);
    const headers = [...document.querySelectorAll(".household-table-wrap thead th")].map((th) => th.textContent);
    expect(headers).toContain("House No.");
    const column = headers.indexOf("House No.");
    const cell = (code) => rows().find((row) => row.textContent.includes(code)).querySelectorAll("td")[column].textContent;
    expect(cell("HH-20261205-0057")).toBe("—"); // 57 % 3 === 0
    expect(cell("HH-20261205-0056")).toBe("No. 56");
    fireEvent.change(screen.getByPlaceholderText("Search households..."), { target: { value: "No. 41" } });
    expect(codes()).toEqual(["HH-20261205-0041"]);
  });
});

describe("High Risk Households chart", () => {
  beforeEach(() => {
    mockRecords = [
      household(1, { status: "good_standing" }),
      household(2, { status: "for_completion", water_level: "level_1" }),
      household(3, { status: "violation", toilet_type: "none" }),
      household(4, { status: "violation", waste_disposal: "dumped" }),
      household(5, { status: "for_completion", waste_disposal: "burned", water_level: "level_1" }),
      household(6, { barangay: "Lual", status: "violation", toilet_type: "none" }),
    ];
  });
  const card = () => screen.getByRole("heading", { name: /High Risk Households/ }).closest("section");

  test("All barangays keeps the per-barangay bars", () => {
    render(<HouseholdRecords />);
    expect(within(card()).getByText("Daungan")).toBeInTheDocument();
    expect(within(card()).getByText("Lual")).toBeInTheDocument();
    expect(within(card()).queryByText("Status breakdown")).toBeNull();
  });

  test("one barangay shows the status breakdown and risk indicators with its counts", () => {
    render(<HouseholdRecords />);
    fireEvent.change(screen.getByRole("combobox", { name: "Barangay filter" }), { target: { value: "Daungan" } });
    const box = within(card());
    expect(box.getByText("Status breakdown")).toBeInTheDocument();
    const count = (key) => card().querySelector(`[data-count="${key}"]`).textContent;
    expect([count("good_standing"), count("for_completion"), count("violation")]).toEqual(["1", "2", "2"]);
    expect(card().querySelector('[data-count="good_standing"]').closest(".hh-breakdown-row")).toHaveClass("green");
    expect(card().querySelector('[data-count="for_completion"]').closest(".hh-breakdown-row")).toHaveClass("amber");
    expect(card().querySelector('[data-count="violation"]').closest(".hh-breakdown-row")).toHaveClass("red");
    expect(box.getByText("Risk indicators")).toBeInTheDocument();
    expect([count("no_toilet"), count("dumped_or_burned"), count("level_1")]).toEqual(["1", "2", "2"]);
    expect(box.queryByText("Lual")).toBeNull();
  });

  test("one barangay with no households shows an empty state", () => {
    render(<HouseholdRecords />);
    fireEvent.change(screen.getByRole("combobox", { name: "Barangay filter" }), { target: { value: "Abo-abo" } });
    expect(within(card()).getByText("No households recorded in Brgy. Abo-abo yet.")).toBeInTheDocument();
    expect(within(card()).queryByText("Status breakdown")).toBeNull();
  });
});

describe("automatic status", () => {
  test("the web preview and the server never disagree (shared table, all 48 combinations)", () => {
    expect(ruleTable).toHaveLength(48);
    for (const row of ruleTable) {
      expect([row, computeHouseholdStatus(row)]).toEqual([row, row.status]);
    }
    // Not enough answers yet: no status (the form shows a dash).
    expect(computeHouseholdStatus({ toilet_type: "water_sealed", water_level: "", waste_disposal: "collected" })).toBeNull();
    // None toilet or Dumped waste decide on their own.
    expect(computeHouseholdStatus({ toilet_type: "none", water_level: "", waste_disposal: "collected" })).toBe("violation");
    expect(computeHouseholdStatus({ toilet_type: "water_sealed", water_level: "", waste_disposal: "dumped" })).toBe("violation");
  });

  const preview = () => screen.getByTestId("household-status-preview");
  function openAdd() {
    mockRecords = [household(1)];
    render(<HouseholdRecords />);
    fireEvent.click(screen.getByRole("button", { name: "Add Household" }));
    fireEvent.change(screen.getByPlaceholderText("Last name"), { target: { value: "Synthetic" } });
    fireEvent.change(screen.getByLabelText("Barangay *"), { target: { value: "Daungan" } });
    fireEvent.click(screen.getByRole("radio", { name: "Other", exact: true }));
  }

  test("Add: no status control, a read-only pill next to Survey Date that follows the answers live", async () => {
    openAdd();
    expect(screen.queryByRole("radiogroup", { name: "Status *" })).toBeNull();
    expect(screen.queryByText(/Suggested from answers/)).toBeNull();
    // Survey Date and Status share a row: the status field comes right after the date field.
    const dateGroup = screen.getByLabelText("Survey Date").closest(".hh-form-group");
    expect(dateGroup.nextElementSibling).toBe(preview().closest(".hh-form-group"));
    // Toilet starts at None: Needs Assistance without a water level.
    expect(within(preview()).getByText("Needs Assistance")).toHaveClass("status-pill", "needs-assistance");
    fireEvent.click(screen.getByRole("radio", { name: "Water-Sealed", exact: true }));
    expect(preview()).toHaveTextContent("—");
    fireEvent.click(screen.getByRole("radio", { name: "Vault-sealed", exact: true }));
    fireEvent.click(screen.getByRole("radio", { name: "Level 3", exact: true }));
    expect(within(preview()).getByText("Good Standing")).toHaveClass("good-standing");
    fireEvent.click(screen.getByRole("radio", { name: "Pit Latrine", exact: true }));
    expect(within(preview()).getByText("For Compliance")).toHaveClass("for-compliance");
    fireEvent.click(screen.getByRole("radio", { name: "Dumped", exact: true }));
    expect(within(preview()).getByText("Needs Assistance")).toBeInTheDocument();
    expect(preview()).not.toHaveTextContent(/score|reason/i);
    fireEvent.click(screen.getByRole("button", { name: "Save Household" }));
    await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
    expect(mockCreate.mock.calls[0][0]).not.toHaveProperty("status");
  });

  test("Edit: the preview shows the status computed from the stored answers and nothing sends a status", async () => {
    mockRecords = [household(1, { status: "violation", status_label: "Violation" })];
    render(<HouseholdRecords />);
    fireEvent.click(screen.getByTitle("Edit Household Record"));
    expect(screen.queryByRole("radiogroup", { name: "Status *" })).toBeNull();
    expect(within(preview()).getByText("Good Standing")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Remarks"), { target: { value: "Checked again" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() => expect(mockUpdate).toHaveBeenCalledTimes(1));
    expect(mockUpdate.mock.calls[0][1]).toEqual({ remarks: "Checked again", expected_remarks: "" });
  });
});
