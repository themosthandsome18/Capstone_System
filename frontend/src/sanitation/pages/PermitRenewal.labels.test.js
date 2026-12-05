/** Renewal wording: documents submitted for a renewal are not inspection compliance. */
import React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";

import PermitRenewal from "./PermitRenewal";

const WATER = { id: 8, name: "Water Refilling Station", requirements: [
  { id: 1, requirement_name: "Water Test", permit_size: "sp" },
  { id: 2, requirement_name: "Health Certificate", permit_size: "sp" },
] };
const SHOP = { id: 702, business_name: "Synthetic Trading", business_type: WATER.id, permit_size: "sp",
  permit_number: "SP-2099-1", permit_expiry_date: "2099-06-15" };
const ROW = { id: 1, renewal_id: "RNW-SYN-1", establishment: SHOP.id, establishment_name: SHOP.business_name,
  business_type_id: WATER.id, business_type_name: WATER.name, permit_size: "sp", permit_type: "Sanitary Permit",
  permit_number: "SP-2099-1", barangay: "Daungan", expiration_date: "2099-06-15", stage: "application_filed",
  stage_label: "Application Filed", progress: 33, submitted_requirements: ["Water Test"], remarks: "" };
const mockCtx = { businessTypes: [WATER], establishments: [SHOP], loading: false, error: "",
  renewalData: { rows: [ROW], summary: {}, stageCounts: [], barangays: [] },
  refreshRenewalData: jest.fn(), createRenewal: jest.fn(), updateRenewal: jest.fn() };
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

function openDetail() {
  render(<PermitRenewal />);
  fireEvent.click(screen.getByTitle("View Full Details"));
  return document.querySelector(".renewal-detail-modal");
}

test("the table names the permit's expiry and the days until it", () => {
  render(<PermitRenewal />);
  const headers = screen.getAllByRole("columnheader").map((header) => header.textContent);
  expect(headers).toContain("Permit expiry");
  expect(headers).toContain("Days until expiry");
  expect(headers).not.toContain("Expiration");
  expect(headers).not.toContain("Days Left");
});

test("the details use the same two names", () => {
  const info = within(openDetail().querySelector(".renewal-detail-info"));
  expect(info.getByText("Permit expiry")).toBeTruthy();
  expect(info.getByText("Days until expiry")).toBeTruthy();
  expect(info.queryByText(/^(Expiration|Days Remaining)$/)).toBeNull();
});

test("the checklist is the renewal's documents, with a line saying where compliance lives", () => {
  const detail = openDetail();
  expect(within(detail).getByRole("heading", { name: /Renewal Documents$/ })).toBeTruthy();
  expect(within(detail).getByText("Documents submitted for this renewal. Inspection compliance is recorded in Inspection Management.")).toBeTruthy();
  expect(detail.textContent).not.toMatch(/Documentary Requirements|Complied|Pending|Completed/);
  expect(detail.querySelector(".renewal-req-progress-badge").textContent).toBe("1 of 2 submitted");
});

test("each document reads Submitted or Not submitted", () => {
  const detail = openDetail();
  const pill = (name) => within(detail).getByText(name).closest(".renewal-req-item")
    .querySelector(".renewal-req-status-pill").textContent.replace(/^[^A-Za-z]+/, "");
  expect([pill("Water Test"), pill("Health Certificate")]).toEqual(["Submitted", "Not submitted"]);
});

test("the new renewal form heads its checklist the same way", () => {
  render(<PermitRenewal />);
  fireEvent.click(screen.getByRole("button", { name: /New Renewal/ }));
  const heading = document.querySelector(".renewal-form-modal .renewal-checklist > span").textContent;
  expect(heading).toBe("Renewal Documents");
  expect(document.querySelector(".renewal-form-modal").textContent).not.toContain("Requirements Checklist");
});
