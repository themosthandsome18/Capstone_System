/**
 * A released renewal is history: no countdown, no actions, a read-only checklist, and the dates
 * named for what they are. "Clear Overdue & Extend +1 Yr" is offered nowhere. Open renewals stay
 * as they were.
 */
import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import PermitRenewal from "./PermitRenewal";

const WATER = {
  id: 8, name: "Water Refilling Station",
  requirements: [
    { id: 1, requirement_name: "Water Potability Certificate", permit_size: "sp" },
    { id: 2, requirement_name: "Health Certificate of Staff", permit_size: "sp" },
  ],
};
const SHOP = {
  id: 702, business_name: "Synthetic Trading", business_type: WATER.id, business_type_name: WATER.name,
  permit_size: "sp", permit_number: "SP-2099-1", permit_expiry_date: "2099-06-15",
};
const row = (extra = {}) => ({
  id: 1, renewal_id: "RNW-SYN-1", establishment: SHOP.id, establishment_name: SHOP.business_name,
  owner_name: "Synthetic Owner", business_type_id: WATER.id, business_type_name: WATER.name,
  permit_size: "sp", permit_type: "Sanitary Permit", permit_number: "SP-2099-1", barangay: "Daungan",
  expiration_date: "2020-03-04", stage: "application_filed", stage_label: "Application Filed",
  progress: 33, submitted_requirements: ["Water Potability Certificate"], remarks: "", released_at: null,
  ...extra,
});
const released = (extra = {}) => row({
  stage: "released", stage_label: "Released", progress: 100, released_at: "2020-03-06", ...extra,
});

const mockCtx = {
  businessTypes: [WATER], establishments: [SHOP], loading: false, error: "", renewalData: null,
  refreshRenewalData: jest.fn(), createRenewal: jest.fn(), updateRenewal: jest.fn(),
};
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

beforeEach(() => {
  mockCtx.establishments = [SHOP];
  mockCtx.refreshRenewalData.mockReset().mockResolvedValue(undefined);
  mockCtx.updateRenewal.mockReset().mockResolvedValue({});
});

function show(record) {
  mockCtx.renewalData = { rows: [record], summary: {}, stageCounts: [], barangays: [] };
  render(<PermitRenewal />);
  if (record.stage === "released") fireEvent.click(screen.getByRole("button", { name: /^History/ }));
  return within(screen.getByRole("table")).getAllByRole("row")[1];
}
function openDetail(record) {
  show(record);
  fireEvent.click(screen.getByTitle("View Full Details"));
  return document.querySelector(".renewal-detail-modal");
}
const info = (detail, label) =>
  within(detail.querySelector(".renewal-detail-info")).getByText(label).closest("div");

describe("a released renewal", () => {
  test.each(["2020-03-04", "2099-01-02"])("has no countdown in the table (old expiry %s)", (expiry) => {
    const tableRow = show(released({ expiration_date: expiry }));
    // Cell by cell: joined row text would hide "123d" against its neighbour.
    for (const cell of within(tableRow).getAllByRole("cell")) expect(cell.textContent).not.toMatch(/overdue|\d+d$/);
    expect(tableRow.querySelector(".days-late")).toBeNull();
  });

  test("names its dates in the table: released on, previous expiry, current permit", () => {
    const tableRow = show(released());
    expect(tableRow.textContent).toContain("Previous expiry Mar 04, 2020");
    expect(tableRow.textContent).toContain("Released on Mar 06, 2020");
    expect(tableRow.textContent).toContain("Current permit valid until Jun 15, 2099");
  });

  test("offers only the details view in the table", () => {
    const tableRow = show(released());
    expect(within(tableRow).getAllByRole("button").map((button) => button.title)).toEqual(["View Full Details"]);
  });

  test("shows no overdue banner, countdown or action in the details", () => {
    const detail = openDetail(released());
    expect(within(detail).queryByText("Overdue Application Warning")).toBeNull();
    expect(within(detail).queryByText("Days until expiry")).toBeNull();
    expect(detail.textContent).not.toMatch(/days? overdue|\d+d (left|overdue)/);
    expect(within(detail).queryByRole("button", { name: /Clear Overdue|Mark as Released|Proceed to|Advance/ })).toBeNull();
    expect(within(detail).getByRole("button", { name: "Close" })).toBeTruthy();
  });

  test("names its dates in the details", () => {
    const detail = openDetail(released());
    expect(info(detail, "Previous expiry").textContent).toBe("Previous expiryMar 04, 2020");
    expect(info(detail, "Released on").textContent).toBe("Released onMar 06, 2020");
    expect(info(detail, "Current permit valid until").textContent).toBe("Current permit valid untilJun 15, 2099");
    expect(within(detail.querySelector(".renewal-detail-info")).queryByText("Permit expiry")).toBeNull();
  });

  test("has a read-only checklist", () => {
    const detail = openDetail(released());
    const boxes = within(detail).getAllByRole("checkbox");
    expect(boxes.map((box) => [box.checked, box.disabled])).toEqual([[true, true], [false, true]]);
    fireEvent.click(within(detail).getByText("Health Certificate of Staff"));
    fireEvent.click(boxes[0]);
    expect(mockCtx.updateRenewal).not.toHaveBeenCalled();
    expect(within(detail).queryByTitle("Click to toggle requirement status")).toBeNull();
    expect(within(detail).getByText("Released renewals are read-only.")).toBeTruthy();
  });

  test("does not invent a missing release date or permit expiry", () => {
    mockCtx.establishments = [{ ...SHOP, permit_expiry_date: null }];
    const detail = openDetail(released({ released_at: null }));
    expect(info(detail, "Released on").textContent).toBe("Released onNot recorded");
    expect(info(detail, "Current permit valid until").textContent).toBe("Current permit valid untilNot recorded");
  });

  test("never presents the sanitary permit's expiry as a Health Permit's", () => {
    const detail = openDetail(released({ permit_type: "Health Permit" }));
    expect(detail.textContent).not.toContain("Jun 15, 2099");
    expect(info(detail, "Current permit valid until").textContent)
      .toBe("Current permit valid untilNot recorded for Health Permits");
    expect(within(screen.getByRole("table")).getAllByRole("row")[1].textContent).not.toContain("Jun 15, 2099");
  });
});

describe("Clear Overdue & Extend +1 Yr", () => {
  test.each([
    ["an overdue open renewal", row()],
    ["a lapsed renewal", row({ stage: "lapsed", stage_label: "Lapsed" })],
    ["a released renewal", released()],
  ])("is not offered on %s", (_, record) => {
    openDetail(record);
    expect(screen.queryByText(/Clear Overdue/)).toBeNull();
  });
});

describe("an open renewal is as before", () => {
  test("keeps the countdown, the overdue warning and its actions", () => {
    const detail = openDetail(row());
    const tableRow = within(screen.getByRole("table")).getAllByRole("row")[1];
    expect(tableRow.querySelector(".days-late").textContent).toMatch(/^\d+d overdue$/);
    expect(tableRow.textContent).not.toMatch(/Previous expiry|Released on|Current permit/);
    expect(within(tableRow).getByTitle("Mark as Released")).toBeTruthy();
    expect(within(detail).getByText("Overdue Application Warning")).toBeTruthy();
    expect(info(detail, "Permit expiry").textContent).toBe("Permit expiryMar 04, 2020");
    expect(info(detail, "Days until expiry").textContent).toMatch(/\d+d overdue$/);
    expect(within(detail).getByRole("button", { name: "Mark as Released" })).toBeTruthy();
    expect(within(detail).getByRole("button", { name: /Proceed to/ })).toBeTruthy();
  });

  test("keeps a working checklist", async () => {
    const detail = openDetail(row());
    expect(within(detail).getAllByRole("checkbox").every((box) => !box.disabled)).toBe(true);
    fireEvent.click(within(detail).getByText("Health Certificate of Staff"));
    await waitFor(() => expect(mockCtx.updateRenewal).toHaveBeenCalledWith(1, {
      submitted_requirements: ["Water Potability Certificate", "Health Certificate of Staff"],
    }));
    expect(within(detail).queryByText("Released renewals are read-only.")).toBeNull();
  });
});
