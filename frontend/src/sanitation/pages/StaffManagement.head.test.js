/**
 * Staff / Inspector Accounts: the "Sanitation head". A head is an office account
 * the admin marked as head (is_sanitation_head). Heads may edit office and field
 * accounts (never other heads); only admins see "Sanitation head" in the type
 * dropdown. Badges show Head / Office / field types. Synthetic data; API mocked.
 */
import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import StaffManagement from "./StaffManagement";
import * as api from "../services/sanitationApi";

jest.mock("../services/sanitationApi");
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: mockUser, role: mockUser.profile.role }) }));

let mockUser;
const FIELD_TYPES = [
  { value: "barangay_sanidad", label: "Barangay Sanidad" },
  { value: "establishment_inspector", label: "Establishment Inspector" },
  { value: "household_surveyor", label: "Household Surveyor" },
];
const OFFICE_TYPE = { value: "office", label: "Sanitation Office" };
const ACCESS = {
  admin: { access: "admin", can_create: true, is_head: false, can_assign_head: true,
    account_types: [{ value: "", label: "Unclassified" }, OFFICE_TYPE, ...FIELD_TYPES] },
  head: { access: "head", can_create: true, is_head: true, can_assign_head: false, account_types: [OFFICE_TYPE, ...FIELD_TYPES] },
  manager: { access: "manager", can_create: true, is_head: false, can_assign_head: false, account_types: FIELD_TYPES },
};
const base = { email: "", is_active: true, date_joined: "2026-11-01T02:00:00Z", last_login: null, role: "sanitation" };
const FIELD = { ...base, id: 7, username: "syn_field", first_name: "Fe", last_name: "Field", full_name: "Fe Field",
  sanitation_account_type: "establishment_inspector", sanitation_account_type_label: "Establishment Inspector",
  is_sanitation_head: false, can_edit: true };
const OFFICE = { ...base, id: 8, username: "syn_office", first_name: "Olga", last_name: "Office", full_name: "Olga Office",
  sanitation_account_type: "office", sanitation_account_type_label: "Sanitation Office", is_sanitation_head: false, can_edit: true };
const HEAD = { ...base, id: 9, username: "syn_head_two", first_name: "Hugo", last_name: "Head", full_name: "Hugo Head",
  sanitation_account_type: "office", sanitation_account_type_label: "Sanitation Office", is_sanitation_head: true, can_edit: false };

async function mount(kind, rows) {
  api.fetchSanitaryStaff.mockResolvedValue(rows);
  api.fetchSanitaryStaffAccess.mockResolvedValue(ACCESS[kind]);
  render(<StaffManagement />);
  await waitFor(() => expect(screen.queryByText("Loading staff records...")).toBeNull());
  await act(async () => {});
}
const openRow = (name) => fireEvent.click(screen.getByRole("button", { name: `Open account ${name}` }));
const optionValues = (select) => [...select.options].map((option) => option.value);

async function openEditFor(name) {
  openRow(name);
  fireEvent.click(screen.getByRole("button", { name: "Edit details" }));
  return screen.getByRole("dialog", { name: `Edit account: ${name}` });
}

beforeEach(() => {
  jest.resetAllMocks();
  mockUser = { id: 1, username: "syn_head", profile: { role: "sanitation" } };
  api.updateSanitaryStaff.mockImplementation(async (id, payload) => ({ ...OFFICE, ...payload }));
  api.createSanitaryStaff.mockResolvedValue({ ...OFFICE, id: 20 });
});

test("rows carry a badge for Head, Office and field types", async () => {
  await mount("head", [FIELD, OFFICE, HEAD]);
  expect(screen.getByTestId("account-badge-9")).toHaveTextContent("Sanitation head");
  expect(screen.getByTestId("account-badge-8")).toHaveTextContent("Sanitation Office");
  expect(screen.getByTestId("account-badge-7")).toHaveTextContent("Establishment Inspector");
  const kinds = [7, 8, 9].map((id) => screen.getByTestId(`account-badge-${id}`).getAttribute("data-kind"));
  expect(kinds).toEqual(["field", "office", "head"]);
  // One line, never wrapped; the full label is in the tooltip if it is cut.
  for (const id of [7, 8, 9]) {
    const badge = screen.getByTestId(`account-badge-${id}`);
    expect(badge).toHaveStyle({ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" });
    expect(badge).toHaveAttribute("title", badge.textContent);
  }
});

test("a head can edit an office account; the dropdown has office and field types but no head", async () => {
  await mount("head", [FIELD, OFFICE, HEAD]);
  const form = await openEditFor("Olga Office");
  const type = within(form).getByLabelText("Account type");
  expect(optionValues(type)).toEqual(["office", ...FIELD_TYPES.map((row) => row.value)]);
  fireEvent.change(type, { target: { value: "barangay_sanidad" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(api.updateSanitaryStaff).toHaveBeenCalledWith(8, { sanitation_account_type: "barangay_sanidad" });
});

test("a head sees another head's details without any edit action", async () => {
  await mount("head", [OFFICE, HEAD]);
  openRow("Hugo Head");
  const panel = screen.getByRole("dialog", { name: "Account details: Hugo Head" });
  expect(panel).toHaveTextContent(/Account type\s*Sanitation head/);
  expect(within(panel).queryByRole("button", { name: /Edit|Set new password|Deactivate|Activate/ })).toBeNull();
});

test("a head creates an office account and must choose a type", async () => {
  await mount("head", [FIELD]);
  fireEvent.click(screen.getByRole("button", { name: /Add New Inspector/ }));
  const form = screen.getByRole("dialog", { name: "Create Sanitary Inspector Account" });
  const type = within(form).getByLabelText(/Account type/);
  expect(optionValues(type)).toEqual(["", "office", ...FIELD_TYPES.map((row) => row.value)]);
  fireEvent.change(within(form).getByLabelText(/First Name/), { target: { value: "New" } });
  fireEvent.change(within(form).getByLabelText(/Last Name/), { target: { value: "Office" } });
  fireEvent.change(within(form).getByLabelText(/^Username/), { target: { value: "syn_new" } });
  fireEvent.change(within(form).getByLabelText(/Initial Password/), { target: { value: "Synthetic-New-123" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Create Inspector" })); });
  expect(api.createSanitaryStaff).not.toHaveBeenCalled();
  fireEvent.change(type, { target: { value: "office" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Create Inspector" })); });
  const sent = api.createSanitaryStaff.mock.calls[0][0];
  expect(sent).toMatchObject({ username: "syn_new", sanitation_account_type: "office" });
  expect(sent).not.toHaveProperty("is_sanitation_head");
});

test("an admin sees Sanitation head in the dropdown and promotes an office account", async () => {
  mockUser = { id: 2, username: "syn_admin", profile: { role: "admin" } };
  await mount("admin", [FIELD, OFFICE, { ...HEAD, can_edit: true }]);
  const form = await openEditFor("Olga Office");
  const type = within(form).getByLabelText("Account type");
  expect(optionValues(type)).toEqual(["", "office", "head", ...FIELD_TYPES.map((row) => row.value)]);
  expect(within(type).getByRole("option", { name: "Sanitation head" })).toBeInTheDocument();
  fireEvent.change(type, { target: { value: "head" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(api.updateSanitaryStaff).toHaveBeenCalledWith(8, { is_sanitation_head: true });
});

test("an admin promoting a field account sends office and head together; demoting sends head false", async () => {
  mockUser = { id: 2, username: "syn_admin", profile: { role: "admin" } };
  await mount("admin", [FIELD, { ...HEAD, can_edit: true }]);
  let form = await openEditFor("Fe Field");
  fireEvent.change(within(form).getByLabelText("Account type"), { target: { value: "head" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(api.updateSanitaryStaff).toHaveBeenLastCalledWith(7, { sanitation_account_type: "office", is_sanitation_head: true });

  form = await openEditFor("Hugo Head");
  const type = within(form).getByLabelText("Account type");
  expect(type).toHaveValue("head");
  fireEvent.change(type, { target: { value: "office" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(api.updateSanitaryStaff).toHaveBeenLastCalledWith(9, { is_sanitation_head: false });
});

test("an admin can create a head directly", async () => {
  mockUser = { id: 2, username: "syn_admin", profile: { role: "admin" } };
  await mount("admin", [FIELD]);
  fireEvent.click(screen.getByRole("button", { name: /Add New Inspector/ }));
  const form = screen.getByRole("dialog", { name: "Create Sanitary Inspector Account" });
  fireEvent.change(within(form).getByLabelText(/First Name/), { target: { value: "New" } });
  fireEvent.change(within(form).getByLabelText(/Last Name/), { target: { value: "Head" } });
  fireEvent.change(within(form).getByLabelText(/^Username/), { target: { value: "syn_new_head" } });
  fireEvent.change(within(form).getByLabelText(/Initial Password/), { target: { value: "Synthetic-New-123" } });
  fireEvent.change(within(form).getByLabelText(/Account type/), { target: { value: "head" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Create Inspector" })); });
  expect(api.createSanitaryStaff.mock.calls[0][0]).toMatchObject({ sanitation_account_type: "office", is_sanitation_head: true });
});

test("an office (non-head) account cannot edit office accounts and never sees head", async () => {
  mockUser = { id: 3, username: "syn_office_two", profile: { role: "sanitation" } };
  await mount("manager", [FIELD, { ...OFFICE, can_edit: false }]);
  openRow("Olga Office");
  const panel = screen.getByRole("dialog", { name: "Account details: Olga Office" });
  expect(within(panel).queryByRole("button", { name: /Edit|Set new password|Deactivate|Activate/ })).toBeNull();
  fireEvent.click(within(panel).getByRole("button", { name: "Close account details" }));
  const form = await openEditFor("Fe Field");
  expect(optionValues(within(form).getByLabelText("Account type"))).toEqual(FIELD_TYPES.map((row) => row.value));
});
