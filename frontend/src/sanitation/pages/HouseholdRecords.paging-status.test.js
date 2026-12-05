/**
 * Household fixes before the defense (owner-approved design):
 * 1. Real paging of the household list (10 / 25 / 50 rows, "x–y of N", ‹ › and page numbers with
 *    ellipsis; filter and search changes go back to page 1; a refresh keeps the page if it still
 *    exists) and a "House No." column ("—" when empty) that search also reads.
 * 2. High Risk Households: the per-barangay chart for All barangays; for ONE barangay a status
 *    breakdown and risk indicators instead (empty state when it has no households).
 * 3. Staff choose the status: a required "Status *" radio group with a suggestion from the answers
 *    (the rule the server uses for older clients: hint only, never auto-selected).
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
import HouseholdRecords, { suggestHouseholdStatus } from "./HouseholdRecords";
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

describe("status chosen by staff", () => {
  test("the suggestion follows the server's rule for older clients, branch by branch", () => {
    const s = (toilet_type, water_level, waste_disposal) => suggestHouseholdStatus({ toilet_type, water_level, waste_disposal });
    expect(s("none", "level_3", "collected")).toEqual({ status: "violation", reason: "no toilet" });
    expect(s("water_sealed", "level_3", "dumped")).toEqual({ status: "violation", reason: "waste is dumped" });
    expect(s("pit_latrine", "level_3", "collected")).toEqual({ status: "for_completion", reason: "pit latrine, score 7 of 9" });
    expect(s("water_sealed", "level_3", "burned")).toEqual({ status: "good_standing", reason: "score 7 of 9" });
    expect(s("pour_flush", "level_2", "burned")).toEqual({ status: "for_completion", reason: "score 5 of 9" });
    expect(s("pit_latrine", "level_1", "burned")).toEqual({ status: "violation", reason: "score 3 of 9" });
    expect(s("water_sealed", "", "collected")).toBeNull();
  });

  function openAdd() {
    mockRecords = [household(1)];
    render(<HouseholdRecords />);
    fireEvent.click(screen.getByRole("button", { name: "Add Household" }));
    fireEvent.change(screen.getByPlaceholderText("Last name"), { target: { value: "Synthetic" } });
    fireEvent.change(screen.getByLabelText("Barangay *"), { target: { value: "Daungan" } });
    fireEvent.click(screen.getByRole("radio", { name: "Other", exact: true }));
  }
  const statusGroup = () => screen.getByRole("radiogroup", { name: "Status *" });
  const save = () => fireEvent.click(screen.getByRole("button", { name: "Save Household" }));

  test("Add: the status is required, nothing is preselected, and the chosen one is sent", async () => {
    openAdd();
    fireEvent.click(screen.getByRole("radio", { name: "Level 1", exact: true }));
    const radios = within(statusGroup()).getAllByRole("radio");
    expect(radios.map((radio) => radio.closest("label").textContent)).toEqual(["Good Standing", "For Compliance", "Needs Assistance"]);
    expect(radios.some((radio) => radio.checked)).toBe(false);
    // The old status dropdown is gone.
    expect(screen.queryByRole("combobox", { name: "Status" })).toBeNull();
    save();
    expect(mockCreate).not.toHaveBeenCalled();
    expect(screen.getByText("Choose the household status.")).toBeInTheDocument();
    // Default answers: toilet None -> the suggestion says Needs Assistance; staff choose otherwise.
    expect(screen.getByText("Suggested from answers: Needs Assistance (no toilet)")).toBeInTheDocument();
    fireEvent.click(within(statusGroup()).getByRole("radio", { name: "For Compliance" }));
    expect(within(statusGroup()).getByRole("radio", { name: "For Compliance" }).closest("label")).toHaveClass("is-selected", "amber");
    save();
    await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
    expect(mockCreate.mock.calls[0][0]).toMatchObject({ status: "for_completion", toilet_type: "none" });
  });

  test("the hint follows the answers but never changes the chosen status", () => {
    openAdd();
    fireEvent.click(within(statusGroup()).getByRole("radio", { name: "Good Standing" }));
    expect(screen.getByText(/Choose a water level to see a suggestion|Suggested from answers: Needs Assistance \(no toilet\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Water-Sealed", exact: true }));
    fireEvent.click(screen.getByRole("radio", { name: "Level 3", exact: true }));
    expect(screen.getByText("Suggested from answers: Good Standing (score 9 of 9)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Dumped", exact: true }));
    expect(screen.getByText("Suggested from answers: Needs Assistance (waste is dumped)")).toBeInTheDocument();
    expect(within(statusGroup()).getByRole("radio", { name: "Good Standing" })).toBeChecked();
  });

  test("Edit pre-selects the stored status and sends it only when changed", async () => {
    mockRecords = [household(1, { status: "violation", status_label: "Violation" })];
    render(<HouseholdRecords />);
    fireEvent.click(screen.getByTitle("Edit Household Record"));
    expect(within(statusGroup()).getByRole("radio", { name: "Needs Assistance" })).toBeChecked();
    expect(within(statusGroup()).getByRole("radio", { name: "Needs Assistance" }).closest("label")).toHaveClass("red");
    // The answers say Good Standing; the stored (chosen) status stays selected.
    expect(screen.getByText("Suggested from answers: Good Standing (score 9 of 9)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Remarks"), { target: { value: "Checked again" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() => expect(mockUpdate).toHaveBeenCalledTimes(1));
    expect(mockUpdate.mock.calls[0][1]).not.toHaveProperty("status");
    fireEvent.click(screen.getByTitle("Edit Household Record"));
    fireEvent.click(within(statusGroup()).getByRole("radio", { name: "Good Standing" }));
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() => expect(mockUpdate).toHaveBeenCalledTimes(2));
    expect(mockUpdate.mock.calls[1][1]).toEqual({ status: "good_standing" });
  });
});
