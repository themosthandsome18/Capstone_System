/**
 * Staff / Inspector Accounts: clickable rows, detail panel, edit, set new
 * password and Add Inspector with an account type. The page shows actions only
 * where the backend says this actor may act. Synthetic data; API mocked.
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
const ALL_TYPES = [{ value: "", label: "Unclassified" }, { value: "office", label: "Sanitation Office" }, ...FIELD_TYPES];
const FIELD = {
  id: 7, username: "synthetic_field", first_name: "Field", last_name: "Person", full_name: "Field Person",
  email: "field@example.invalid", is_active: true, date_joined: "2026-11-01T02:00:00Z", last_login: null,
  role: "sanitation", sanitation_account_type: "establishment_inspector",
  sanitation_account_type_label: "Establishment Inspector", can_edit: true,
};
const OFFICE = { ...FIELD, id: 8, username: "synthetic_office", first_name: "Office", full_name: "Office Person",
  email: "office@example.invalid", sanitation_account_type: "office", sanitation_account_type_label: "Sanitation Office",
  can_edit: false, last_login: "2026-11-28T03:00:00Z" };

function access(kind) {
  if (kind === "admin") return { access: "admin", can_create: true, account_types: ALL_TYPES };
  if (kind === "manager") return { access: "manager", can_create: true, account_types: FIELD_TYPES };
  return { access: "read_only", can_create: false, account_types: [] };
}

async function mount(kind = "manager", rows = [FIELD]) {
  api.fetchSanitaryStaff.mockResolvedValue(rows);
  api.fetchSanitaryStaffAccess.mockResolvedValue(access(kind));
  render(<StaffManagement />);
  await waitFor(() => expect(screen.queryByText("Loading staff records...")).toBeNull());
  await act(async () => {});
}
const openRow = (name) => fireEvent.click(screen.getByRole("button", { name: `Open account ${name}` }));

beforeEach(() => {
  jest.resetAllMocks();
  mockUser = { id: 1, username: "synthetic_manager", profile: { role: "sanitation" } };
  api.updateSanitaryStaff.mockImplementation(async (id, payload) => ({ ...FIELD, ...payload }));
  api.setSanitaryStaffPassword.mockResolvedValue({ detail: "Password updated." });
  api.createSanitaryStaff.mockResolvedValue({ ...FIELD, id: 9 });
});

test("clicking a row opens its read-only details", async () => {
  await mount("manager", [FIELD, OFFICE]);
  openRow("Office Person");
  const panel = screen.getByRole("dialog", { name: "Account details: Office Person" });
  for (const text of ["Office Person", "@synthetic_office", "office@example.invalid", "Sanitation Office", "Active"]) {
    expect(panel).toHaveTextContent(text);
  }
  expect(panel).toHaveTextContent(/Date joined\s*Nov 1, 2026/);
  expect(panel).toHaveTextContent(/Last login\s*Nov 28, 2026/);
  expect(within(panel).queryByRole("button", { name: /Edit|Set new password|Deactivate|Activate/ })).toBeNull();
});

test("a row is keyboard-openable and a never-signed-in account says so", async () => {
  await mount();
  const row = screen.getByRole("button", { name: "Open account Field Person" });
  row.focus();
  fireEvent.keyDown(row, { key: "Enter" });
  expect(screen.getByRole("dialog", { name: "Account details: Field Person" })).toHaveTextContent(/Last login\s*Never/);
});

test("an editable account offers Edit, Set new password and Deactivate in its details", async () => {
  await mount();
  openRow("Field Person");
  const panel = screen.getByRole("dialog", { name: "Account details: Field Person" });
  expect(within(panel).getByRole("button", { name: "Edit details" })).toBeInTheDocument();
  expect(within(panel).getByRole("button", { name: "Set new password" })).toBeInTheDocument();
  expect(within(panel).getByRole("button", { name: /Deactivate/ })).toBeInTheDocument();
});

test("rows the backend does not mark editable show no row action", async () => {
  await mount("manager", [OFFICE]);
  expect(screen.queryByRole("button", { name: /Deactivate|Activate/ })).toBeNull();
});

test("Edit sends only the changed fields, never username or role, and offers only allowed types", async () => {
  await mount();
  openRow("Field Person");
  fireEvent.click(screen.getByRole("button", { name: "Edit details" }));
  const form = screen.getByRole("dialog", { name: "Edit account: Field Person" });
  expect(within(form).queryByLabelText(/Username/)).toBeNull();
  const type = within(form).getByLabelText("Account type");
  expect([...type.options].map((option) => option.value)).toEqual(FIELD_TYPES.map((row) => row.value));
  fireEvent.change(within(form).getByLabelText("First name"), { target: { value: "Edited" } });
  fireEvent.change(type, { target: { value: "household_surveyor" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(api.updateSanitaryStaff).toHaveBeenCalledWith(7, { first_name: "Edited", sanitation_account_type: "household_surveyor" });
  expect(api.fetchSanitaryStaff).toHaveBeenCalledTimes(2);
});

test("Edit shows the server's refusal and keeps the typed values", async () => {
  await mount();
  api.updateSanitaryStaff.mockRejectedValue({ details: { detail: "Email address 'x@example.invalid' is already in use." } });
  openRow("Field Person");
  fireEvent.click(screen.getByRole("button", { name: "Edit details" }));
  const form = screen.getByRole("dialog", { name: "Edit account: Field Person" });
  fireEvent.change(within(form).getByLabelText("Email"), { target: { value: "x@example.invalid" } });
  await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Save changes" })); });
  expect(within(form).getByRole("alert")).toHaveTextContent("already in use");
  expect(within(form).getByLabelText("Email")).toHaveValue("x@example.invalid");
});

describe("Set new password", () => {
  async function openPasswordDialog() {
    await mount();
    openRow("Field Person");
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
    return screen.getByRole("dialog", { name: "Set new password: Field Person" });
  }

  test("has new, confirm and your-password fields, each hidden by default with its own eye toggle", async () => {
    const form = await openPasswordDialog();
    for (const label of ["New password", "Confirm new password", "Your password"]) {
      const input = within(form).getByLabelText(label);
      expect(input).toHaveAttribute("type", "password");
      const toggle = within(form).getByRole("button", { name: `Show ${label.toLowerCase()}` });
      fireEvent.click(toggle);
      expect(input).toHaveAttribute("type", "text");
      expect(within(form).getByRole("button", { name: `Hide ${label.toLowerCase()}` })).toBeInTheDocument();
    }
  });

  test("sends the three values and reports that the account must sign in again", async () => {
    const form = await openPasswordDialog();
    fireEvent.change(within(form).getByLabelText("New password"), { target: { value: "Synthetic-New-123" } });
    fireEvent.change(within(form).getByLabelText("Confirm new password"), { target: { value: "Synthetic-New-123" } });
    fireEvent.change(within(form).getByLabelText("Your password"), { target: { value: "Synthetic-Mine-123" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Set password" })); });
    expect(api.setSanitaryStaffPassword).toHaveBeenCalledWith(7, {
      newPassword: "Synthetic-New-123", confirmPassword: "Synthetic-New-123", currentPassword: "Synthetic-Mine-123",
    });
    expect(screen.queryByRole("dialog", { name: /Set new password/ })).toBeNull();
    expect(screen.getByText(/must sign in again/)).toBeInTheDocument();
    // Reopening starts empty: no password is kept after the dialog closes.
    openRow("Field Person");
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
    const again = screen.getByRole("dialog", { name: "Set new password: Field Person" });
    for (const label of ["New password", "Confirm new password", "Your password"]) {
      expect(within(again).getByLabelText(label)).toHaveValue("");
    }
  });

  test("a mismatch is caught before any request", async () => {
    const form = await openPasswordDialog();
    fireEvent.change(within(form).getByLabelText("New password"), { target: { value: "Synthetic-New-123" } });
    fireEvent.change(within(form).getByLabelText("Confirm new password"), { target: { value: "Synthetic-New-124" } });
    fireEvent.change(within(form).getByLabelText("Your password"), { target: { value: "Synthetic-Mine-123" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Set password" })); });
    expect(api.setSanitaryStaffPassword).not.toHaveBeenCalled();
    expect(within(form).getByRole("alert")).toHaveTextContent("do not match");
  });

  test("shows the server's validator message and keeps the dialog open", async () => {
    api.setSanitaryStaffPassword.mockRejectedValue({ details: { detail: "This password is too common.", field: "new_password" } });
    const form = await openPasswordDialog();
    for (const label of ["New password", "Confirm new password"]) {
      fireEvent.change(within(form).getByLabelText(label), { target: { value: "password123" } });
    }
    fireEvent.change(within(form).getByLabelText("Your password"), { target: { value: "Synthetic-Mine-123" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Set password" })); });
    expect(within(form).getByRole("alert")).toHaveTextContent("This password is too common.");
    expect(screen.getByRole("dialog", { name: "Set new password: Field Person" })).toBeInTheDocument();
  });
});

describe("Set new password rate limit", () => {
  test("a 429 shows the server's message and pauses Set password until Retry-After passes", async () => {
    jest.useFakeTimers();
    try {
      api.setSanitaryStaffPassword.mockRejectedValueOnce({
        status: 429, message: "Sanitation API request failed.",
        details: { detail: "Too many incorrect password attempts. For your security, setting passwords is paused for this account. Try again in 2 minutes.",
          code: "reauthentication_throttled", retry_after: 90 },
      });
      await mount();
      openRow("Field Person");
      fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
      const form = screen.getByRole("dialog", { name: "Set new password: Field Person" });
      for (const label of ["New password", "Confirm new password"]) {
        fireEvent.change(within(form).getByLabelText(label), { target: { value: "Synthetic-New-123" } });
      }
      fireEvent.change(within(form).getByLabelText("Your password"), { target: { value: "Synthetic-Mine-123" } });
      await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Set password" })); });
      expect(within(form).getByRole("alert")).toHaveTextContent("Too many incorrect password attempts");
      expect(within(form).getByRole("button", { name: "Set password" })).toBeDisabled();
      // The typed password for "Your password" is cleared so it is not resent blindly.
      expect(within(form).getByLabelText("Your password")).toHaveValue("");
      await act(async () => { jest.advanceTimersByTime(89 * 1000); });
      expect(within(form).getByRole("button", { name: "Set password" })).toBeDisabled();
      await act(async () => { jest.advanceTimersByTime(2 * 1000); });
      expect(within(form).getByRole("button", { name: "Set password" })).toBeEnabled();
      expect(api.setSanitaryStaffPassword).toHaveBeenCalledTimes(1);
    } finally {
      jest.useRealTimers();
    }
  });
});
describe("Add Inspector", () => {
  test("a manager must choose a field type; the type is sent with the account", async () => {
    await mount();
    fireEvent.click(screen.getByRole("button", { name: /Add New Inspector/ }));
    const form = screen.getByRole("dialog", { name: "Create Sanitary Inspector Account" });
    const type = within(form).getByLabelText(/Account type/);
    expect([...type.options].map((option) => option.value)).toEqual(["", ...FIELD_TYPES.map((row) => row.value)]);
    fireEvent.change(within(form).getByLabelText(/First Name/), { target: { value: "New" } });
    fireEvent.change(within(form).getByLabelText(/Last Name/), { target: { value: "Inspector" } });
    fireEvent.change(within(form).getByLabelText(/^Username/), { target: { value: "synthetic_new" } });
    fireEvent.change(within(form).getByLabelText(/Initial Password/), { target: { value: "Synthetic-New-123" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Create Inspector" })); });
    expect(api.createSanitaryStaff).not.toHaveBeenCalled();
    expect(within(form).getByText(/Choose the account type/)).toBeInTheDocument();
    fireEvent.change(type, { target: { value: "barangay_sanidad" } });
    await act(async () => { fireEvent.click(within(form).getByRole("button", { name: "Create Inspector" })); });
    expect(api.createSanitaryStaff).toHaveBeenCalledWith(expect.objectContaining({
      username: "synthetic_new", password: "Synthetic-New-123", sanitation_account_type: "barangay_sanidad",
    }));
  });

  test("an admin may also create office or unclassified accounts", async () => {
    mockUser = { id: 2, username: "synthetic_admin", profile: { role: "admin" } };
    await mount("admin");
    fireEvent.click(screen.getByRole("button", { name: /Add New Inspector/ }));
    const type = within(screen.getByRole("dialog", { name: "Create Sanitary Inspector Account" })).getByLabelText(/Account type/);
    expect([...type.options].map((option) => option.value)).toEqual(["", "office", ...FIELD_TYPES.map((row) => row.value)]);
  });

  test("a read-only (unclassified) account sees the list but no Add or row actions", async () => {
    await mount("read_only", [{ ...FIELD, can_edit: false }, OFFICE]);
    expect(screen.getByText("Field Person")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add New Inspector/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Deactivate|Activate/ })).toBeNull();
  });
});

test("a field account sees the refusal and no actions", async () => {
  // apiRequest puts the generic sanitation message in `message`; the server's reason is in details.
  api.fetchSanitaryStaff.mockRejectedValue({ status: 403, message: "Sanitation API request failed.", details: { detail: "You do not have access to this module." } });
  api.fetchSanitaryStaffAccess.mockRejectedValue({ status: 403, message: "You do not have access to this module." });
  render(<StaffManagement />);
  await waitFor(() => expect(screen.getByText("You do not have access to this module.")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: /Add New Inspector/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /Open account/ })).toBeNull();
});
