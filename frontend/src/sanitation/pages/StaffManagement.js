import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  FiAlertCircle,
  FiCheckCircle,
  FiEdit2,
  FiEye,
  FiEyeOff,
  FiKey,
  FiMail,
  FiPlus,
  FiRefreshCw,
  FiSearch,
  FiShield,
  FiUserCheck,
  FiUserX,
  FiUsers,
  FiX,
} from "react-icons/fi";
import { useAuth } from "../../auth/AuthContext";
import {
  createSanitaryStaff,
  fetchSanitaryStaff,
  fetchSanitaryStaffAccess,
  setSanitaryStaffPassword,
  updateSanitaryStaff,
} from "../services/sanitationApi";

const backdropStyle = {
  position: "fixed",
  inset: 0,
  background: "rgba(15, 23, 42, 0.6)",
  backdropFilter: "blur(4px)",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  zIndex: 1000,
  padding: "20px",
};
const panelStyle = {
  background: "#ffffff",
  borderRadius: "16px",
  width: "100%",
  maxWidth: "520px",
  padding: "24px",
  boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1)",
  maxHeight: "90vh",
  overflowY: "auto",
};
const labelStyle = { display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" };
const inputStyle = {
  width: "100%",
  boxSizing: "border-box",
  padding: "9px 12px",
  borderRadius: "8px",
  border: "1px solid #cbd5e1",
  fontSize: "13.5px",
};
const secondaryButton = {
  padding: "10px 16px",
  borderRadius: "8px",
  border: "1px solid #cbd5e1",
  background: "#ffffff",
  color: "#475569",
  fontWeight: "600",
  fontSize: "13.5px",
  cursor: "pointer",
  display: "inline-flex",
  alignItems: "center",
  gap: "6px",
};
const primaryButton = {
  ...secondaryButton,
  border: "none",
  background: "#15803d",
  color: "#ffffff",
  fontWeight: "700",
};

function accountName(staff) {
  return staff.full_name || staff.username;
}

function requestMessage(err, fallback) {
  return err?.details?.detail || err?.message || fallback;
}

// A password input whose eye button names what it shows or hides.
function PasswordField({ id, label, value, onChange, shown, onToggle, autoComplete }) {
  const name = label.toLowerCase();
  return (
    <div style={{ marginBottom: "14px" }}>
      <label htmlFor={id} style={labelStyle}>{label}</label>
      <div style={{ position: "relative" }}>
        <input
          id={id}
          type={shown ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          style={{ ...inputStyle, paddingRight: "40px" }}
        />
        <button
          type="button"
          onClick={onToggle}
          aria-label={`${shown ? "Hide" : "Show"} ${name}`}
          aria-pressed={shown}
          style={{ position: "absolute", right: "10px", top: "9px", background: "none", border: "none", cursor: "pointer", color: "#64748b" }}
        >
          {shown ? <FiEyeOff size={16} /> : <FiEye size={16} />}
        </button>
      </div>
    </div>
  );
}

const emptyPasswordForm = { newPassword: "", confirmPassword: "", currentPassword: "" };
const hiddenPasswords = { newPassword: false, confirmPassword: false, currentPassword: false };

function formatDisplayDate(dateString) {
  if (!dateString) return "—";
  try {
    const d = new Date(dateString);
    if (isNaN(d.getTime())) return dateString;
    return d.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return dateString;
  }
}

// "Sanitation head" is not a stored type: it is an office account the admin marked
// as head. Only admins get it in the dropdown; it is sent as office + is_sanitation_head.
const HEAD_CHOICE = "head";
const HEAD_OPTION = { value: HEAD_CHOICE, label: "Sanitation head" };

function typeChoice(staff) {
  return staff.is_sanitation_head ? HEAD_CHOICE : staff.sanitation_account_type || "";
}

function choiceValues(choice) {
  return choice === HEAD_CHOICE ? { type: "office", head: true } : { type: choice, head: false };
}

function accountBadge(staff) {
  if (staff.is_sanitation_head) return { kind: "head", label: "Sanitation head", background: "#ede9fe", color: "#6d28d9" };
  if (staff.sanitation_account_type === "office") return { kind: "office", label: staff.sanitation_account_type_label || "Sanitation Office", background: "#dbeafe", color: "#1d4ed8" };
  if (staff.sanitation_account_type) return { kind: "field", label: staff.sanitation_account_type_label || staff.sanitation_account_type, background: "#ccfbf1", color: "#0f766e" };
  return { kind: "unclassified", label: "Unclassified", background: "#f1f5f9", color: "#475569" };
}

function AccountBadge({ staff }) {
  const badge = accountBadge(staff);
  return (
    <span
      data-testid={`account-badge-${staff.id}`}
      data-kind={badge.kind}
      title={badge.label}
      // One line: a label that still does not fit is cut with an ellipsis; the title shows it in full.
      style={{ display: "inline-block", maxWidth: "180px", boxSizing: "border-box", marginTop: "3px", padding: "2px 8px",
        borderRadius: "10px", fontSize: "11px", fontWeight: "700", whiteSpace: "nowrap", overflow: "hidden",
        textOverflow: "ellipsis", verticalAlign: "top", background: badge.background, color: badge.color }}
    >
      {badge.label}
    </span>
  );
}

const initialForm = {
  first_name: "",
  last_name: "",
  username: "",
  email: "",
  password: "",
  sanitation_account_type: "",
};

export default function StaffManagement() {
  const { user: currentUser } = useAuth();

  const [staffList, setStaffList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [successNotice, setSuccessNotice] = useState("");

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  // Modal States
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [form, setForm] = useState(initialForm);
  const [showPassword, setShowPassword] = useState(false);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  // Status Toggle Confirmation
  const [toggleTarget, setToggleTarget] = useState(null);
  const [toggling, setToggling] = useState(false);

  // What the server lets this account do here (null until known or refused).
  const [access, setAccess] = useState(null);
  // Details / edit / set-password panels, each for one account.
  const [detailTarget, setDetailTarget] = useState(null);
  const [editTarget, setEditTarget] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [editError, setEditError] = useState("");
  const [editSaving, setEditSaving] = useState(false);
  const [passwordTarget, setPasswordTarget] = useState(null);
  const [passwordForm, setPasswordForm] = useState(emptyPasswordForm);
  const [passwordShown, setPasswordShown] = useState(hiddenPasswords);
  const [passwordError, setPasswordError] = useState("");
  const [passwordSaving, setPasswordSaving] = useState(false);
  // After a 429, Set password stays paused until the server's Retry-After passes.
  const [passwordPaused, setPasswordPaused] = useState(false);
  const passwordPauseTimer = useRef(null);
  useEffect(() => () => clearTimeout(passwordPauseTimer.current), []);

  const canCreate = Boolean(access?.can_create);
  const canAssignHead = Boolean(access?.can_assign_head);
  // Admins also get "Sanitation head", right after Sanitation Office.
  const accountTypes = useMemo(() => {
    const types = access?.account_types || [];
    if (!access?.can_assign_head) return types;
    const officeAt = types.findIndex((type) => type.value === "office");
    return officeAt < 0 ? [...types, HEAD_OPTION] : [...types.slice(0, officeAt + 1), HEAD_OPTION, ...types.slice(officeAt + 1)];
  }, [access]);
  const isManager = access?.access === "manager";
  const isHead = access?.access === "head";
  // Heads and office managers must choose a type when creating an account.
  const mustChooseType = isManager || isHead;

  async function loadStaff() {
    setLoading(true);
    setError("");
    const [list, allowed] = await Promise.allSettled([fetchSanitaryStaff(), fetchSanitaryStaffAccess()]);
    if (list.status === "fulfilled") {
      setStaffList(Array.isArray(list.value) ? list.value : []);
    } else {
      setStaffList([]);
      setError(requestMessage(list.reason, "Failed to load sanitary staff accounts."));
    }
    setAccess(allowed.status === "fulfilled" ? allowed.value : null);
    setLoading(false);
  }

  function showNotice(message) {
    setSuccessNotice(message);
    setTimeout(() => setSuccessNotice(""), 5000);
  }

  function openDetails(staffMember) {
    setDetailTarget(staffMember);
  }

  function openEdit(staffMember) {
    setDetailTarget(null);
    setEditTarget(staffMember);
    setEditForm({
      first_name: staffMember.first_name || "",
      last_name: staffMember.last_name || "",
      email: staffMember.email || "",
      sanitation_account_type: typeChoice(staffMember),
    });
    setEditError("");
  }

  function closeEdit() {
    if (editSaving) return;
    setEditTarget(null);
    setEditForm(null);
    setEditError("");
  }

  async function saveEdit(e) {
    e.preventDefault();
    if (!editTarget || !editForm) return;
    // Send only what changed; username and role are never editable here.
    const changes = {};
    for (const field of ["first_name", "last_name", "email"]) {
      if (editForm[field].trim() !== (editTarget[field] || "")) changes[field] = editForm[field].trim();
    }
    const chosen = choiceValues(editForm.sanitation_account_type);
    if (chosen.type !== (editTarget.sanitation_account_type || "")) {
      changes.sanitation_account_type = chosen.type;
    }
    // Only an admin may make or remove a head; nobody else ever sends the flag.
    if (canAssignHead && chosen.head !== Boolean(editTarget.is_sanitation_head)) {
      changes.is_sanitation_head = chosen.head;
    }
    if (Object.keys(changes).length === 0) {
      closeEdit();
      return;
    }
    setEditSaving(true);
    setEditError("");
    try {
      await updateSanitaryStaff(editTarget.id, changes);
      const username = editTarget.username;
      setEditSaving(false);
      setEditTarget(null);
      setEditForm(null);
      showNotice(`Account @${username} updated.`);
      await loadStaff();
    } catch (err) {
      setEditError(requestMessage(err, "Failed to update the account."));
      setEditSaving(false);
    }
  }

  function openPassword(staffMember) {
    setDetailTarget(null);
    setPasswordTarget(staffMember);
    setPasswordForm(emptyPasswordForm);
    setPasswordShown(hiddenPasswords);
    setPasswordError("");
  }

  function closePassword() {
    if (passwordSaving) return;
    clearTimeout(passwordPauseTimer.current);
    setPasswordPaused(false);
    // Never keep a typed password after the dialog closes.
    setPasswordTarget(null);
    setPasswordForm(emptyPasswordForm);
    setPasswordShown(hiddenPasswords);
    setPasswordError("");
  }

  async function savePassword(e) {
    e.preventDefault();
    if (!passwordTarget || passwordPaused) return;
    const { newPassword, confirmPassword, currentPassword } = passwordForm;
    if (!newPassword || !confirmPassword || !currentPassword) {
      setPasswordError("Fill in all three password fields.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("The two new passwords do not match.");
      return;
    }
    setPasswordSaving(true);
    setPasswordError("");
    try {
      await setSanitaryStaffPassword(passwordTarget.id, { newPassword, confirmPassword, currentPassword });
      const username = passwordTarget.username;
      setPasswordSaving(false);
      setPasswordTarget(null);
      setPasswordForm(emptyPasswordForm);
      setPasswordShown(hiddenPasswords);
      showNotice(`Password updated for @${username}. They must sign in again on every device.`);
      await loadStaff();
    } catch (err) {
      setPasswordError(requestMessage(err, "Failed to set the new password."));
      setPasswordSaving(false);
      if (err?.status === 429) {
        // Do not keep (or blindly resend) the manager's own password.
        setPasswordForm((f) => ({ ...f, currentPassword: "" }));
        const seconds = Number(err?.details?.retry_after) > 0 ? Number(err.details.retry_after) : 60;
        setPasswordPaused(true);
        clearTimeout(passwordPauseTimer.current);
        passwordPauseTimer.current = setTimeout(() => setPasswordPaused(false), seconds * 1000);
      }
    }
  }

  useEffect(() => {
    loadStaff();
  }, []);

  const metrics = useMemo(() => {
    const total = staffList.length;
    const active = staffList.filter((s) => s.is_active).length;
    const inactive = total - active;
    return { total, active, inactive };
  }, [staffList]);

  const filteredStaff = useMemo(() => {
    const q = search.trim().toLowerCase();
    return staffList.filter((item) => {
      const matchesSearch =
        !q ||
        (item.full_name && item.full_name.toLowerCase().includes(q)) ||
        (item.username && item.username.toLowerCase().includes(q)) ||
        (item.email && item.email.toLowerCase().includes(q));

      const matchesStatus =
        statusFilter === "all" ||
        (statusFilter === "active" && item.is_active) ||
        (statusFilter === "inactive" && !item.is_active);

      return matchesSearch && matchesStatus;
    });
  }, [staffList, search, statusFilter]);

  function openAddModal() {
    setForm(initialForm);
    setFormError("");
    setShowPassword(false);
    setIsAddModalOpen(true);
  }

  function closeAddModal() {
    setIsAddModalOpen(false);
    setForm(initialForm);
    setFormError("");
  }

  function handleFormChange(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }));
    if (formError) setFormError("");
  }

  async function handleCreateStaff(e) {
    e.preventDefault();
    const firstName = form.first_name.trim();
    const lastName = form.last_name.trim();
    const username = form.username.trim().toLowerCase();
    const email = form.email.trim();
    const password = form.password;

    if (!firstName) {
      setFormError("First name is required.");
      return;
    }
    if (!lastName) {
      setFormError("Last name is required.");
      return;
    }
    if (!username) {
      setFormError("Username is required.");
      return;
    }
    if (!/^[a-zA-Z0-9_.-]+$/.test(username)) {
      setFormError(
        "Username may only contain letters, numbers, dots, dashes, and underscores."
      );
      return;
    }
    if (!password) {
      setFormError("Initial password is required.");
      return;
    }
    // Password strength is checked by the server's configured validators.
    if (mustChooseType && !form.sanitation_account_type) {
      setFormError("Choose the account type for this account.");
      return;
    }

    setSaving(true);
    setFormError("");

    try {
      const chosen = choiceValues(form.sanitation_account_type);
      await createSanitaryStaff({
        first_name: firstName,
        last_name: lastName,
        username,
        email,
        password,
        sanitation_account_type: chosen.type,
        ...(canAssignHead && chosen.head ? { is_sanitation_head: true } : {}),
      });

      setSuccessNotice(`Inspector account @${username} created successfully.`);
      closeAddModal();
      await loadStaff();
      setTimeout(() => setSuccessNotice(""), 5000);
    } catch (err) {
      setFormError(
        err?.details?.detail || err?.message || "Failed to create inspector account."
      );
    } finally {
      setSaving(false);
    }
  }

  function promptToggleStatus(staffMember) {
    setToggleTarget({
      ...staffMember,
      nextStatus: !staffMember.is_active,
    });
  }

  async function confirmToggleStatus() {
    if (!toggleTarget) return;
    setToggling(true);
    try {
      await updateSanitaryStaff(toggleTarget.id, {
        is_active: toggleTarget.nextStatus,
      });

      setSuccessNotice(
        `Inspector @${toggleTarget.username} has been ${
          toggleTarget.nextStatus ? "activated" : "deactivated"
        }.`
      );
      setToggleTarget(null);
      await loadStaff();
      setTimeout(() => setSuccessNotice(""), 5000);
    } catch (err) {
      alert(
        err?.details?.detail ||
          err?.message ||
          "Failed to update inspector status."
      );
    } finally {
      setToggling(false);
    }
  }

  return (
    <div className="sanitary-management-page" style={{ padding: "24px 32px" }}>
      {/* Header */}
      <div
        className="sanitary-page-header"
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          marginBottom: "24px",
        }}
      >
        <div>
          <h1 style={{ margin: "0 0 6px", fontSize: "24px", fontWeight: "800", color: "#0f172a" }}>
            Inspector & Staff Management
          </h1>
          <p style={{ margin: 0, color: "#64748b", fontSize: "14px" }}>
            Create and maintain authorized Sanitary Inspector accounts with official app credentials.
          </p>
        </div>

        {canCreate ? <button
          type="button"
          onClick={openAddModal}
          className="add-establishment-btn"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "8px",
            background: "#15803d",
            color: "#ffffff",
            border: "none",
            borderRadius: "8px",
            padding: "10px 18px",
            fontSize: "14px",
            fontWeight: "700",
            cursor: "pointer",
            boxShadow: "0 2px 4px rgba(21, 128, 61, 0.2)",
          }}
        >
          <FiPlus size={18} /> Add New Inspector
        </button> : null}
      </div>

      {/* Success Banner */}
      {successNotice && (
        <div
          style={{
            background: "#f0fdf4",
            border: "1px solid #bbf7d0",
            color: "#166534",
            padding: "12px 16px",
            borderRadius: "8px",
            marginBottom: "20px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            fontSize: "14px",
            fontWeight: "600",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
            <FiCheckCircle size={18} />
            <span>{successNotice}</span>
          </div>
          <button
            type="button"
            onClick={() => setSuccessNotice("")}
            style={{ background: "none", border: "none", cursor: "pointer", color: "#166534" }}
          >
            <FiX size={16} />
          </button>
        </div>
      )}

      {/* Error Banner */}
      {error && (
        <div
          style={{
            background: "#fef2f2",
            border: "1px solid #fecaca",
            color: "#b91c1c",
            padding: "12px 16px",
            borderRadius: "8px",
            marginBottom: "20px",
            display: "flex",
            alignItems: "center",
            gap: "10px",
            fontSize: "14px",
          }}
        >
          <FiAlertCircle size={18} />
          <span>{error}</span>
        </div>
      )}

      {/* Metric Cards */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
          gap: "16px",
          marginBottom: "24px",
        }}
      >
        <div
          style={{
            background: "#ffffff",
            padding: "18px 20px",
            borderRadius: "12px",
            border: "1px solid #e2e8f0",
            boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
            display: "flex",
            alignItems: "center",
            gap: "16px",
          }}
        >
          <div
            style={{
              width: "48px",
              height: "48px",
              borderRadius: "10px",
              background: "#e0f2fe",
              color: "#0369a1",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "22px",
            }}
          >
            <FiUsers />
          </div>
          <div>
            <div style={{ fontSize: "12px", fontWeight: "700", color: "#64748b", textTransform: "uppercase" }}>
              Total Registered
            </div>
            <div style={{ fontSize: "24px", fontWeight: "900", color: "#0f172a" }}>
              {metrics.total}
            </div>
          </div>
        </div>

        <div
          style={{
            background: "#ffffff",
            padding: "18px 20px",
            borderRadius: "12px",
            border: "1px solid #e2e8f0",
            boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
            display: "flex",
            alignItems: "center",
            gap: "16px",
          }}
        >
          <div
            style={{
              width: "48px",
              height: "48px",
              borderRadius: "10px",
              background: "#dcfce7",
              color: "#15803d",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "22px",
            }}
          >
            <FiUserCheck />
          </div>
          <div>
            <div style={{ fontSize: "12px", fontWeight: "700", color: "#64748b", textTransform: "uppercase" }}>
              Active Inspectors
            </div>
            <div style={{ fontSize: "24px", fontWeight: "900", color: "#15803d" }}>
              {metrics.active}
            </div>
          </div>
        </div>

        <div
          style={{
            background: "#ffffff",
            padding: "18px 20px",
            borderRadius: "12px",
            border: "1px solid #e2e8f0",
            boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
            display: "flex",
            alignItems: "center",
            gap: "16px",
          }}
        >
          <div
            style={{
              width: "48px",
              height: "48px",
              borderRadius: "10px",
              background: "#f1f5f9",
              color: "#64748b",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "22px",
            }}
          >
            <FiUserX />
          </div>
          <div>
            <div style={{ fontSize: "12px", fontWeight: "700", color: "#64748b", textTransform: "uppercase" }}>
              Inactive Accounts
            </div>
            <div style={{ fontSize: "24px", fontWeight: "900", color: "#64748b" }}>
              {metrics.inactive}
            </div>
          </div>
        </div>
      </div>

      {/* Directory Table Card */}
      <section
        className="establishment-table-card"
        style={{
          background: "#ffffff",
          borderRadius: "12px",
          border: "1px solid #e2e8f0",
          boxShadow: "0 1px 3px rgba(0,0,0,0.04)",
          overflow: "hidden",
        }}
      >
        {/* Filter / Search Tools */}
        <div
          className="establishment-tools"
          style={{
            padding: "16px 20px",
            display: "flex",
            flexWrap: "wrap",
            gap: "12px",
            alignItems: "center",
            borderBottom: "1px solid #e2e8f0",
          }}
        >
          <div
            className="establishment-search"
            style={{
              flex: "1 1 280px",
              display: "flex",
              alignItems: "center",
              gap: "8px",
              background: "#f8fafc",
              border: "1px solid #cbd5e1",
              borderRadius: "8px",
              padding: "8px 12px",
            }}
          >
            <FiSearch color="#64748b" size={16} />
            <input
              type="text"
              placeholder="Search inspector by name, username, or email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{
                border: "none",
                background: "transparent",
                outline: "none",
                width: "100%",
                fontSize: "13.5px",
              }}
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            style={{
              padding: "8px 14px",
              borderRadius: "8px",
              border: "1px solid #cbd5e1",
              background: "#ffffff",
              fontSize: "13.5px",
              fontWeight: "600",
              color: "#334155",
            }}
          >
            <option value="all">All Statuses ({staffList.length})</option>
            <option value="active">Active Only ({metrics.active})</option>
            <option value="inactive">Inactive Only ({metrics.inactive})</option>
          </select>

          <button
            type="button"
            onClick={loadStaff}
            disabled={loading}
            title="Refresh inspector directory"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
              padding: "8px 14px",
              borderRadius: "8px",
              border: "1px solid #cbd5e1",
              background: "#ffffff",
              color: "#475569",
              fontSize: "13.5px",
              fontWeight: "600",
              cursor: "pointer",
            }}
          >
            <FiRefreshCw className={loading ? "spin" : ""} size={14} /> Refresh
          </button>
        </div>

        {/* Table Wrap */}
        <div className="establishment-table-wrap" style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", textAlign: "left" }}>
            <thead>
              <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0" }}>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase" }}>
                  Sanitary Inspector
                </th>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase" }}>
                  Username
                </th>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase" }}>
                  Email Address
                </th>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase", textAlign: "center" }}>
                  Status
                </th>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase" }}>
                  Date Created
                </th>
                <th style={{ padding: "12px 18px", fontSize: "12px", fontWeight: "700", color: "#475569", textTransform: "uppercase", textAlign: "center" }}>
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {loading && staffList.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ padding: "36px", textAlign: "center", color: "#64748b" }}>
                    Loading staff records...
                  </td>
                </tr>
              ) : filteredStaff.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ padding: "36px", textAlign: "center", color: "#64748b" }}>
                    {search || statusFilter !== "all"
                      ? "No inspectors match the active search or filter criteria."
                      : "No sanitary inspector accounts found. Click '+ Add New Inspector' to register one."}
                  </td>
                </tr>
              ) : (
                filteredStaff.map((staff) => {
                  const isSelf = currentUser && String(currentUser.id) === String(staff.id);
                  const initials = `${(staff.first_name || "")[0] || ""}${(staff.last_name || "")[0] || ""}`.toUpperCase() || "SI";

                  return (
                    <tr
                      key={staff.id}
                      onClick={() => openDetails(staff)}
                      style={{
                        borderBottom: "1px solid #f1f5f9",
                        transition: "background 0.15s ease",
                        cursor: "pointer",
                      }}
                      onMouseEnter={(e) => (e.currentTarget.style.background = "#f8fafc")}
                      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
                    >
                      {/* Name & Avatar */}
                      <td style={{ padding: "14px 18px" }}>
                        <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
                          <div
                            style={{
                              width: "36px",
                              height: "36px",
                              borderRadius: "50%",
                              background: staff.is_active ? "#dcfce7" : "#e2e8f0",
                              color: staff.is_active ? "#15803d" : "#64748b",
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              fontWeight: "800",
                              fontSize: "13px",
                            }}
                          >
                            {initials}
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <button
                              type="button"
                              aria-label={`Open account ${accountName(staff)}`}
                              onClick={(e) => { e.stopPropagation(); openDetails(staff); }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  openDetails(staff);
                                }
                              }}
                              style={{ display: "block", padding: 0, border: "none", background: "none", textAlign: "left", cursor: "pointer" }}
                            >
                              <strong style={{ display: "block", color: "#0f172a", fontSize: "14px" }}>
                                {accountName(staff)}
                              </strong>
                            </button>
                            <AccountBadge staff={staff} />
                          </div>
                        </div>
                      </td>

                      {/* Username */}
                      <td style={{ padding: "14px 18px", fontSize: "13.5px", color: "#334155" }}>
                        <span
                          style={{
                            fontFamily: "monospace",
                            background: "#f1f5f9",
                            padding: "3px 8px",
                            borderRadius: "6px",
                            color: "#0f172a",
                          }}
                        >
                          @{staff.username}
                        </span>
                      </td>

                      {/* Email */}
                      <td style={{ padding: "14px 18px", fontSize: "13.5px", color: "#475569" }}>
                        {staff.email ? (
                          <span style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}>
                            <FiMail size={14} color="#94a3b8" />
                            {staff.email}
                          </span>
                        ) : (
                          <span style={{ color: "#94a3b8", fontStyle: "italic" }}>No email recorded</span>
                        )}
                      </td>

                      {/* Status Badge */}
                      <td style={{ padding: "14px 18px", textAlign: "center" }}>
                        <span
                          style={{
                            display: "inline-block",
                            padding: "4px 10px",
                            borderRadius: "12px",
                            fontSize: "11.5px",
                            fontWeight: "800",
                            letterSpacing: "0.5px",
                            background: staff.is_active ? "#dcfce7" : "#fee2e2",
                            color: staff.is_active ? "#15803d" : "#b91c1c",
                          }}
                        >
                          {staff.is_active ? "ACTIVE" : "INACTIVE"}
                        </span>
                      </td>

                      {/* Date Created */}
                      <td style={{ padding: "14px 18px", fontSize: "13px", color: "#64748b" }}>
                        {formatDisplayDate(staff.date_joined)}
                      </td>

                      {/* Actions */}
                      <td style={{ padding: "14px 18px", textAlign: "center" }}>
                        {isSelf ? (
                          <span
                            style={{
                              fontSize: "11.5px",
                              color: "#64748b",
                              background: "#f1f5f9",
                              padding: "4px 8px",
                              borderRadius: "6px",
                              fontWeight: "600",
                            }}
                          >
                            Current Account
                          </span>
                        ) : !staff.can_edit ? null : (
                          <button
                            type="button"
                            onClick={(e) => { e.stopPropagation(); promptToggleStatus(staff); }}
                            style={{
                              padding: "6px 12px",
                              borderRadius: "6px",
                              fontSize: "12.5px",
                              fontWeight: "700",
                              cursor: "pointer",
                              border: staff.is_active ? "1px solid #fecaca" : "1px solid #bbf7d0",
                              background: staff.is_active ? "#fff" : "#15803d",
                              color: staff.is_active ? "#dc2626" : "#ffffff",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "6px",
                              transition: "all 0.15s ease",
                            }}
                          >
                            {staff.is_active ? (
                              <>
                                <FiUserX size={14} /> Deactivate
                              </>
                            ) : (
                              <>
                                <FiUserCheck size={14} /> Activate
                              </>
                            )}
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── MODAL: ADD NEW INSPECTOR ── */}
      {isAddModalOpen && (
        <div
          className="establishment-modal-backdrop"
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.6)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: "20px",
          }}
          onClick={closeAddModal}
        >
          <div
            style={{
              background: "#ffffff",
              borderRadius: "16px",
              width: "100%",
              maxWidth: "520px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
              overflow: "hidden",
            }}
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-labelledby="staff-create-title"
          >
            {/* Modal Header */}
            <div
              style={{
                padding: "20px 24px",
                borderBottom: "1px solid #e2e8f0",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                background: "#f8fafc",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                <div
                  style={{
                    width: "36px",
                    height: "36px",
                    borderRadius: "8px",
                    background: "#dcfce7",
                    color: "#15803d",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <FiShield size={20} />
                </div>
                <div>
                  <h2 id="staff-create-title" style={{ margin: 0, fontSize: "17px", fontWeight: "800", color: "#0f172a" }}>
                    Create Sanitary Inspector Account
                  </h2>
                  <p style={{ margin: "2px 0 0", fontSize: "12.5px", color: "#64748b" }}>
                    Credentials will allow mobile inspector login and sanitation recording.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={closeAddModal}
                style={{ background: "none", border: "none", cursor: "pointer", color: "#94a3b8" }}
              >
                <FiX size={20} />
              </button>
            </div>

            {/* Modal Body */}
            <form onSubmit={handleCreateStaff} style={{ padding: "24px" }}>
              {formError && (
                <div
                  style={{
                    background: "#fef2f2",
                    border: "1px solid #fecaca",
                    color: "#b91c1c",
                    padding: "10px 14px",
                    borderRadius: "8px",
                    marginBottom: "16px",
                    fontSize: "13px",
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                  }}
                >
                  <FiAlertCircle size={16} />
                  <span>{formError}</span>
                </div>
              )}

              {/* Name Grid */}
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "14px", marginBottom: "14px" }}>
                <div>
                  <label htmlFor="staff-create-first-name" style={{ display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" }}>
                    First Name <span style={{ color: "#dc2626" }}>*</span>
                  </label>
                  <input
                    id="staff-create-first-name"
                    type="text"
                    required
                    placeholder="e.g. Maria"
                    value={form.first_name}
                    onChange={(e) => handleFormChange("first_name", e.target.value)}
                    style={{
                      width: "100%",
                      boxSizing: "border-box",
                      padding: "9px 12px",
                      borderRadius: "8px",
                      border: "1px solid #cbd5e1",
                      fontSize: "13.5px",
                    }}
                  />
                </div>

                <div>
                  <label htmlFor="staff-create-last-name" style={{ display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" }}>
                    Last Name <span style={{ color: "#dc2626" }}>*</span>
                  </label>
                  <input
                    id="staff-create-last-name"
                    type="text"
                    required
                    placeholder="e.g. Santos"
                    value={form.last_name}
                    onChange={(e) => handleFormChange("last_name", e.target.value)}
                    style={{
                      width: "100%",
                      boxSizing: "border-box",
                      padding: "9px 12px",
                      borderRadius: "8px",
                      border: "1px solid #cbd5e1",
                      fontSize: "13.5px",
                    }}
                  />
                </div>
              </div>

              {/* Username */}
              <div style={{ marginBottom: "14px" }}>
                <label htmlFor="staff-create-username" style={{ display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" }}>
                  Username <span style={{ color: "#dc2626" }}>*</span>
                </label>
                <div style={{ position: "relative" }}>
                  <span style={{ position: "absolute", left: "12px", top: "10px", color: "#94a3b8", fontSize: "13.5px" }}>
                    @
                  </span>
                  <input
                    id="staff-create-username"
                    type="text"
                    required
                    placeholder="inspector_maria"
                    value={form.username}
                    onChange={(e) => handleFormChange("username", e.target.value)}
                    style={{
                      width: "100%",
                      boxSizing: "border-box",
                      padding: "9px 12px 9px 28px",
                      borderRadius: "8px",
                      border: "1px solid #cbd5e1",
                      fontSize: "13.5px",
                    }}
                  />
                </div>
                <small style={{ color: "#64748b", fontSize: "11.5px", marginTop: "3px", display: "block" }}>
                  Unique username for mobile app sign-in.
                </small>
              </div>

              {/* Email */}
              <div style={{ marginBottom: "14px" }}>
                <label htmlFor="staff-create-email" style={{ display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" }}>
                  Email Address <span style={{ color: "#64748b", fontWeight: "normal" }}>(Optional)</span>
                </label>
                <input
                  id="staff-create-email"
                  type="email"
                  placeholder="maria.santos@mauban.gov.ph"
                  value={form.email}
                  onChange={(e) => handleFormChange("email", e.target.value)}
                  style={{
                    width: "100%",
                    boxSizing: "border-box",
                    padding: "9px 12px",
                    borderRadius: "8px",
                    border: "1px solid #cbd5e1",
                    fontSize: "13.5px",
                  }}
                />
              </div>

              {/* Account type: managers create field accounts only */}
              <div style={{ marginBottom: "14px" }}>
                <label htmlFor="staff-create-type" style={labelStyle}>
                  Account type {mustChooseType ? <span style={{ color: "#dc2626" }}>*</span> : null}
                </label>
                <select
                  id="staff-create-type"
                  value={form.sanitation_account_type}
                  onChange={(e) => handleFormChange("sanitation_account_type", e.target.value)}
                  style={inputStyle}
                >
                  {isManager ? <option value="">Choose a field account type</option> : null}
                  {isHead ? <option value="">Choose an account type</option> : null}
                  {accountTypes.map((type) => (
                    <option key={type.value || "unclassified"} value={type.value}>{type.label}</option>
                  ))}
                </select>
              </div>

              {/* Initial Password */}
              <div style={{ marginBottom: "22px" }}>
                <label htmlFor="staff-create-password" style={{ display: "block", fontSize: "13px", fontWeight: "700", color: "#334155", marginBottom: "5px" }}>
                  Initial Password <span style={{ color: "#dc2626" }}>*</span>
                </label>
                <div style={{ position: "relative" }}>
                  <input
                    id="staff-create-password"
                    type={showPassword ? "text" : "password"}
                    required
                    placeholder="At least 8 characters, not a common word or only numbers"
                    value={form.password}
                    onChange={(e) => handleFormChange("password", e.target.value)}
                    style={{
                      width: "100%",
                      boxSizing: "border-box",
                      padding: "9px 40px 9px 12px",
                      borderRadius: "8px",
                      border: "1px solid #cbd5e1",
                      fontSize: "13.5px",
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={`${showPassword ? "Hide" : "Show"} initial password`}
                    style={{
                      position: "absolute",
                      right: "10px",
                      top: "9px",
                      background: "none",
                      border: "none",
                      cursor: "pointer",
                      color: "#64748b",
                    }}
                  >
                    {showPassword ? <FiEyeOff size={16} /> : <FiEye size={16} />}
                  </button>
                </div>
              </div>

              {/* Modal Actions */}
              <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                <button
                  type="button"
                  onClick={closeAddModal}
                  disabled={saving}
                  style={{
                    padding: "10px 16px",
                    borderRadius: "8px",
                    border: "1px solid #cbd5e1",
                    background: "#ffffff",
                    color: "#475569",
                    fontWeight: "600",
                    fontSize: "13.5px",
                    cursor: "pointer",
                  }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  style={{
                    padding: "10px 20px",
                    borderRadius: "8px",
                    border: "none",
                    background: "#15803d",
                    color: "#ffffff",
                    fontWeight: "700",
                    fontSize: "13.5px",
                    cursor: saving ? "not-allowed" : "pointer",
                    boxShadow: "0 2px 4px rgba(21, 128, 61, 0.2)",
                  }}
                >
                  {saving ? "Creating Account..." : "Create Inspector"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── MODAL: STATUS TOGGLE CONFIRMATION ── */}
      {toggleTarget && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.6)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: "20px",
          }}
          onClick={() => !toggling && setToggleTarget(null)}
        >
          <div
            style={{
              background: "#ffffff",
              borderRadius: "16px",
              width: "100%",
              maxWidth: "440px",
              padding: "24px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1)",
              textAlign: "center",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                width: "48px",
                height: "48px",
                borderRadius: "50%",
                background: toggleTarget.nextStatus ? "#dcfce7" : "#fee2e2",
                color: toggleTarget.nextStatus ? "#15803d" : "#dc2626",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                margin: "0 auto 16px",
                fontSize: "24px",
              }}
            >
              {toggleTarget.nextStatus ? <FiUserCheck /> : <FiAlertCircle />}
            </div>

            <h3 style={{ margin: "0 0 8px", fontSize: "18px", fontWeight: "800", color: "#0f172a" }}>
              {toggleTarget.nextStatus ? "Activate Inspector Account?" : "Deactivate Inspector Account?"}
            </h3>

            <p style={{ margin: "0 0 20px", color: "#64748b", fontSize: "13.5px", lineHeight: "1.5" }}>
              {toggleTarget.nextStatus ? (
                <>
                  Are you sure you want to activate <strong>{toggleTarget.full_name || toggleTarget.username}</strong> (@{toggleTarget.username})? They will immediately regain access to the Sanitary Inspector mobile portal.
                </>
              ) : (
                <>
                  Are you sure you want to deactivate <strong>{toggleTarget.full_name || toggleTarget.username}</strong> (@{toggleTarget.username})? They will be immediately prevented from logging into the mobile inspection system.
                </>
              )}
            </p>

            <div style={{ display: "flex", gap: "10px", justifyContent: "center" }}>
              <button
                type="button"
                onClick={() => setToggleTarget(null)}
                disabled={toggling}
                style={{
                  padding: "10px 18px",
                  borderRadius: "8px",
                  border: "1px solid #cbd5e1",
                  background: "#ffffff",
                  color: "#475569",
                  fontWeight: "600",
                  fontSize: "13.5px",
                  cursor: "pointer",
                }}
              >
                Cancel
              </button>

              <button
                type="button"
                onClick={confirmToggleStatus}
                disabled={toggling}
                style={{
                  padding: "10px 20px",
                  borderRadius: "8px",
                  border: "none",
                  background: toggleTarget.nextStatus ? "#15803d" : "#dc2626",
                  color: "#ffffff",
                  fontWeight: "700",
                  fontSize: "13.5px",
                  cursor: toggling ? "not-allowed" : "pointer",
                }}
              >
                {toggling
                  ? "Updating..."
                  : toggleTarget.nextStatus
                  ? "Yes, Activate Account"
                  : "Yes, Deactivate Account"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── PANEL: ACCOUNT DETAILS (read-only; actions only where the server allows) ── */}
      {detailTarget && (
        <div style={backdropStyle} onClick={() => setDetailTarget(null)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Account details: ${accountName(detailTarget)}`}
            style={panelStyle}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "16px" }}>
              <div>
                <h2 style={{ margin: 0, fontSize: "18px", fontWeight: "800", color: "#0f172a" }}>{accountName(detailTarget)}</h2>
                <p style={{ margin: "4px 0 0", color: "#64748b", fontSize: "13px" }}>Account details</p>
              </div>
              <button type="button" aria-label="Close account details" onClick={() => setDetailTarget(null)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "#94a3b8" }}>
                <FiX size={20} />
              </button>
            </div>
            <dl style={{ display: "grid", gridTemplateColumns: "140px 1fr", gap: "10px 14px", margin: "0 0 20px", fontSize: "13.5px" }}>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Name</dt><dd style={{ margin: 0 }}>{accountName(detailTarget)}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Username</dt><dd style={{ margin: 0 }}>@{detailTarget.username}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Email</dt><dd style={{ margin: 0 }}>{detailTarget.email || "No email recorded"}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Account type</dt><dd style={{ margin: 0 }}>{accountBadge(detailTarget).label}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Status</dt><dd style={{ margin: 0 }}>{detailTarget.is_active ? "Active" : "Inactive"}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Date joined</dt><dd style={{ margin: 0 }}>{formatDisplayDate(detailTarget.date_joined)}</dd>
              <dt style={{ fontWeight: "700", color: "#475569" }}>Last login</dt><dd style={{ margin: 0 }}>{detailTarget.last_login ? formatDisplayDate(detailTarget.last_login) : "Never"}</dd>
            </dl>
            {detailTarget.can_edit ? (
              <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", justifyContent: "flex-end" }}>
                <button type="button" style={secondaryButton} onClick={() => openEdit(detailTarget)}>
                  <FiEdit2 size={14} /> Edit details
                </button>
                <button type="button" style={secondaryButton} onClick={() => openPassword(detailTarget)}>
                  <FiKey size={14} /> Set new password
                </button>
                <button
                  type="button"
                  style={{ ...secondaryButton, color: detailTarget.is_active ? "#dc2626" : "#15803d" }}
                  onClick={() => { const target = detailTarget; setDetailTarget(null); promptToggleStatus(target); }}
                >
                  {detailTarget.is_active ? <><FiUserX size={14} /> Deactivate</> : <><FiUserCheck size={14} /> Activate</>}
                </button>
              </div>
            ) : null}
          </div>
        </div>
      )}

      {/* ── DIALOG: EDIT ACCOUNT (no username or role) ── */}
      {editTarget && editForm && (
        <div style={backdropStyle} onClick={closeEdit}>
          <form
            role="dialog"
            aria-modal="true"
            aria-label={`Edit account: ${accountName(editTarget)}`}
            style={panelStyle}
            onClick={(e) => e.stopPropagation()}
            onSubmit={saveEdit}
          >
            <h2 style={{ margin: "0 0 4px", fontSize: "18px", fontWeight: "800", color: "#0f172a" }}>Edit account</h2>
            <p style={{ margin: "0 0 16px", color: "#64748b", fontSize: "13px" }}>
              @{editTarget.username} (the username cannot be changed)
            </p>
            {editError ? <p role="alert" style={{ color: "#b91c1c", fontSize: "13px" }}>{editError}</p> : null}
            <div style={{ marginBottom: "14px" }}>
              <label htmlFor="staff-edit-first-name" style={labelStyle}>First name</label>
              <input id="staff-edit-first-name" style={inputStyle} value={editForm.first_name}
                onChange={(e) => setEditForm((f) => ({ ...f, first_name: e.target.value }))} />
            </div>
            <div style={{ marginBottom: "14px" }}>
              <label htmlFor="staff-edit-last-name" style={labelStyle}>Last name</label>
              <input id="staff-edit-last-name" style={inputStyle} value={editForm.last_name}
                onChange={(e) => setEditForm((f) => ({ ...f, last_name: e.target.value }))} />
            </div>
            <div style={{ marginBottom: "14px" }}>
              <label htmlFor="staff-edit-email" style={labelStyle}>Email</label>
              <input id="staff-edit-email" type="email" style={inputStyle} value={editForm.email}
                onChange={(e) => setEditForm((f) => ({ ...f, email: e.target.value }))} />
            </div>
            <div style={{ marginBottom: "20px" }}>
              <label htmlFor="staff-edit-type" style={labelStyle}>Account type</label>
              <select id="staff-edit-type" style={inputStyle} value={editForm.sanitation_account_type}
                onChange={(e) => setEditForm((f) => ({ ...f, sanitation_account_type: e.target.value }))}>
                {accountTypes.map((type) => (
                  <option key={type.value || "unclassified"} value={type.value}>{type.label}</option>
                ))}
              </select>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
              <button type="button" style={secondaryButton} onClick={closeEdit} disabled={editSaving}>Cancel</button>
              <button type="submit" style={primaryButton} disabled={editSaving}>{editSaving ? "Saving..." : "Save changes"}</button>
            </div>
          </form>
        </div>
      )}

      {/* ── DIALOG: SET NEW PASSWORD (the manager re-enters their own password) ── */}
      {passwordTarget && (
        <div style={backdropStyle} onClick={closePassword}>
          <form
            role="dialog"
            aria-modal="true"
            aria-label={`Set new password: ${accountName(passwordTarget)}`}
            style={panelStyle}
            onClick={(e) => e.stopPropagation()}
            onSubmit={savePassword}
          >
            <h2 style={{ margin: "0 0 4px", fontSize: "18px", fontWeight: "800", color: "#0f172a" }}>Set new password</h2>
            <p style={{ margin: "0 0 16px", color: "#64748b", fontSize: "13px" }}>
              For @{passwordTarget.username}. They will be signed out on web and phone and must sign in with the new password.
              At least 8 characters, not a common password, not only numbers, and not too similar to their name.
            </p>
            {passwordError ? <p role="alert" style={{ color: "#b91c1c", fontSize: "13px" }}>{passwordError}</p> : null}
            <PasswordField id="staff-new-password" label="New password" autoComplete="new-password"
              value={passwordForm.newPassword} shown={passwordShown.newPassword}
              onToggle={() => setPasswordShown((s) => ({ ...s, newPassword: !s.newPassword }))}
              onChange={(value) => setPasswordForm((f) => ({ ...f, newPassword: value }))} />
            <PasswordField id="staff-confirm-password" label="Confirm new password" autoComplete="new-password"
              value={passwordForm.confirmPassword} shown={passwordShown.confirmPassword}
              onToggle={() => setPasswordShown((s) => ({ ...s, confirmPassword: !s.confirmPassword }))}
              onChange={(value) => setPasswordForm((f) => ({ ...f, confirmPassword: value }))} />
            <PasswordField id="staff-current-password" label="Your password" autoComplete="current-password"
              value={passwordForm.currentPassword} shown={passwordShown.currentPassword}
              onToggle={() => setPasswordShown((s) => ({ ...s, currentPassword: !s.currentPassword }))}
              onChange={(value) => setPasswordForm((f) => ({ ...f, currentPassword: value }))} />
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px", marginTop: "6px" }}>
              <button type="button" style={secondaryButton} onClick={closePassword} disabled={passwordSaving}>Cancel</button>
              <button type="submit" style={primaryButton} disabled={passwordSaving || passwordPaused}>{passwordSaving ? "Saving..." : "Set password"}</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}