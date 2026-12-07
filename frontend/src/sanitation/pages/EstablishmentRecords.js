import { complianceLabel } from "../utils/complianceLabel";
import { applySitioPayload, useRecordSession } from "../components/SitioField";
import React, { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  FiArrowLeft,
  FiChevronLeft,
  FiChevronRight,
  FiDownload,
  FiEdit2,
  FiEye,
  FiFileText,
  FiPlus,
  FiPrinter,
  FiRefreshCw,
  FiRotateCcw,
  FiSearch,
  FiX,
} from "react-icons/fi";
import { datedCsvFilename, exportCsv } from "../../shared/csvExport";
import { useAuth } from "../../auth/AuthContext";
import FrontPhoto from "../components/FrontPhoto";
import { useSanitationData } from "../context/SanitationDataContext";
import { fetchOwnerTrackingCode, fetchSanitaryStaffAccess, resetOwnerTrackingCode } from "../services/sanitationApi";
import RowActionsMenu from "../components/RowActionsMenu";
import ArchiveEstablishmentDialog from "../components/ArchiveEstablishmentDialog";
import {
  ARCHIVE_VIEWS,
  ARCHIVED_READ_ONLY_MESSAGE,
  archivedLine,
  canArchiveWith,
  isArchived,
  matchesArchiveView,
} from "../utils/establishmentArchive";
import {
  ownerSlipStatusText,
  printPreparingHtml,
  trackingCodeSectionHtml,
} from "../utils/ownerSlip";
import {
  CLIENT_BUSINESS_TYPE_CATEGORIES,
  businessTypeDisplayLabel,
} from "../utils/businessTypeLabels";
import "./EstablishmentRegistration.css";
import "./EstablishmentVerification.css";
import { QRCodeSVG } from "qrcode.react";
import RegisterEstablishmentModal from "../components/RegisterEstablishmentModal";
import {
  generatePermitNumber,
  initialForm,
  nextEstablishmentForm,
  optionalNumber,
  permitStatusOptions,
  sitioSelectionError,
  statusOptions,
  submitNewEstablishment,
  toApiValues,
  validatePayload,
  isReinstatement,
  reinstatementError,
} from "../utils/establishmentForm";

// Kept exported from this page for existing importers and tests.
export { OFFICIAL_MAUBAN_BARANGAYS, addOneYear, generatePermitNumber } from "../utils/establishmentForm";

function hasValidMaubanCoordinates(latitude, longitude) {
  const lat = optionalNumber(latitude);
  const lng = optionalNumber(longitude);

  return (
    lat !== null &&
    lng !== null &&
    lat >= 13.9 &&
    lat <= 14.4 &&
    lng >= 121.55 &&
    lng <= 122
  );
}

/**
 * Public verification link for a permit. It is keyed by the permit number:
 * the public endpoint no longer accepts record ids, which could be counted
 * through. No permit number means there is nothing to verify.
 */
export function permitVerifyPath(establishment) {
  const permitNumber = String(establishment?.permit_number ?? "").trim();
  return permitNumber ? `/verify-permit/${encodeURIComponent(permitNumber)}` : "";
}

/**
 * Only the fields staff actually changed. Anything left untouched is not sent,
 * so an unrelated edit cannot overwrite permit or inspection-driven data.
 */
function buildEditPayload(formValues, establishment) {
  const next = toApiValues(formValues);
  const stored = toApiValues(establishment);

  return Object.fromEntries(
    Object.entries(next).filter(([field, value]) => value !== stored[field])
  );
}

function formFromEstablishment(establishment) {
  return {
    business_name: establishment.business_name ?? "",
    owner_name: establishment.owner_name ?? "",
    business_type: establishment.business_type ?? "",
    permit_size: establishment.permit_size ?? "",
    barangay: establishment.barangay ?? "",
    address: establishment.address ?? "",
    contact_number: establishment.contact_number ?? "",
    has_permit: Boolean(establishment.has_permit),
    permit_number: establishment.permit_number ?? "",
    permit_issued_date: establishment.permit_issued_date ?? "",
    permit_expiry_date: establishment.permit_expiry_date ?? "",
    compliance_status: establishment.compliance_status ?? "",
    permit_status: establishment.permit_status ?? "",
    latitude: establishment.latitude ?? "",
    longitude: establishment.longitude ?? "",
    remarks: establishment.remarks ?? "",
  };
}

function EstablishmentRecords() {
  const {
    establishments,
    barangays,
    businessTypes,
    inspections,
    complaintData,
    renewalData,
    loading,
    error,
    createEstablishment,
    updateEstablishment,
    archiveEstablishment,
    restoreEstablishment,
    refreshEstablishments,
  } = useSanitationData();
  // Archive instead of delete: Active (default) / Archived / All.
  const [archiveView, setArchiveView] = useState("active");
  const [archiveTarget, setArchiveTarget] = useState(null);
  const [archiveBusy, setArchiveBusy] = useState(false);
  const [archiveError, setArchiveError] = useState("");
  const [archiveMessage, setArchiveMessage] = useState("");
  // Only admin, the Sanitation head and Office accounts may archive or restore.
  const [staffAccess, setStaffAccess] = useState(null);
  useEffect(() => {
    let live = true;
    // Any failure (403 for field accounts, network) means: no Archive / Restore offered.
    Promise.resolve()
      .then(() => fetchSanitaryStaffAccess())
      .then((access) => { if (live) setStaffAccess(access); })
      .catch(() => { if (live) setStaffAccess(null); });
    return () => { live = false; };
  }, []);
  const canArchive = canArchiveWith(staffAccess);
  const { role } = useAuth();
  // Private tracking codes (printed for the owner) are for sanitation staff only.
  const canIssueOwnerSlips = role === "admin" || role === "sanitation";
  // Dialog/message state never holds a tracking code.
  const [printMessage, setPrintMessage] = useState("");
  const [printDialog, setPrintDialog] = useState(null); // null | {type: "generate"} | {type: "unavailable", message}
  const [resetDialog, setResetDialog] = useState(null); // null | {stage: "confirm" | "done", error}
  const [codeBusy, setCodeBusy] = useState(false);
  const codeBusyRef = useRef(false);

  const [showModal, setShowModal] = useState(false);
  const [editingEstablishment, setEditingEstablishment] = useState(null);
  const location = useLocation();
  const navigate = useNavigate();
  const searchParams = new URLSearchParams(location.search);
  const [search, setSearch] = useState(searchParams.get("search") || "");
  const [statusFilter, setStatusFilter] = useState("all");
  const [barangayFilter, setBarangayFilter] = useState("all");
  const [businessTypeFilter, setBusinessTypeFilter] = useState("all");
  const [permitFilter, setPermitFilter] = useState("all");
  const [selectedSnapshot, setSelectedEstablishment] = useState(null);
  // The read-only detail view follows the record by ID, so a background
  // refresh updates it; the editor keeps its own captured copy and form.
  const selectedEstablishment = useMemo(() => {
    if (!selectedSnapshot) return null;
    return establishments.find((item) => item.id === selectedSnapshot.id) || selectedSnapshot;
  }, [establishments, selectedSnapshot]);
  const [form, setForm] = useState(initialForm);
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [formError, setFormError] = useState("");
  const sessionCurrent = useRecordSession(showModal, () => { setShowModal(false); setEditingEstablishment(null); setForm(initialForm); setFormError(""); setSaving(false); });
  const complaintRows = useMemo(() => complaintData?.rows || [], [complaintData]);
  const renewalRows = useMemo(() => renewalData?.rows || [], [renewalData]);
  // "View sanitation record" (Tourism Resorts) links here with ?establishment=<id>:
  // open that record's existing detail view once. Loading and filtering are unchanged.
  const requestedEstablishmentId = searchParams.get("establishment");
  const openedRequestedId = useRef(null);
  useEffect(() => {
    if (!requestedEstablishmentId || openedRequestedId.current === requestedEstablishmentId) return;
    const requested = establishments.find((item) => String(item.id) === requestedEstablishmentId);
    if (requested) {
      openedRequestedId.current = requestedEstablishmentId;
      setSelectedEstablishment(requested);
    }
  }, [establishments, requestedEstablishmentId]);

  const hasActiveFilters = Boolean(
    search ||
      statusFilter !== "all" ||
      barangayFilter !== "all" ||
      businessTypeFilter !== "all" ||
      permitFilter !== "all"
  );

  function handleClearFilters() {
    setSearch("");
    setStatusFilter("all");
    setBarangayFilter("all");
    setBusinessTypeFilter("all");
    setPermitFilter("all");
    navigate("/sanitation/establishments", { replace: true });
  }
  const barangayOptions = useMemo(
    () =>
      [...new Set(establishments.map((item) => item.barangay).filter(Boolean))].sort(),
    [establishments]
  );
  // Filters are intentionally limited to the client's approved categories.
  // Unknown underlying types remain stored and searchable by their real name,
  // but never create an unapproved client-facing filter category.
  const businessTypeFilterOptions = CLIENT_BUSINESS_TYPE_CATEGORIES;
  const selectedTimeline = useMemo(() => {
    if (!selectedEstablishment) {
      return [];
    }

    return buildEstablishmentTimeline(
      selectedEstablishment,
      inspections,
      complaintRows,
      renewalRows
    );
  }, [complaintRows, inspections, renewalRows, selectedEstablishment]);

  const filteredEstablishments = useMemo(() => {
    const keyword = search.trim().toLowerCase();

    return establishments.filter((item) => {
      const searchText = [
        item.business_name,
        item.owner_name,
        item.business_type_name,
        businessTypeDisplayLabel(item.business_type_name),
        item.barangay,
        item.address,
        item.permit_number,
        complianceLabel(item.compliance_status, item.compliance_status_label),
      ]
        .join(" ")
        .toLowerCase();

      const matchesSearch = searchText.includes(keyword);
      const matchesStatus =
        statusFilter === "all" || item.compliance_status === statusFilter;
      const matchesBarangay =
        barangayFilter === "all" || item.barangay === barangayFilter;
      // The filter value is a client-facing display label, which several real
      // business types can share, so match on the label the table shows.
      const matchesType =
        businessTypeFilter === "all" ||
        businessTypeDisplayLabel(item.business_type_name) === businessTypeFilter;
      const matchesPermit =
        permitFilter === "all" || item.permit_status === permitFilter;

      return (
        matchesArchiveView(item, archiveView) &&
        matchesSearch &&
        matchesStatus &&
        matchesBarangay &&
        matchesType &&
        matchesPermit
      );
    });
  }, [
    archiveView,
    barangayFilter,
    businessTypeFilter,
    establishments,
    permitFilter,
    search,
    statusFilter,
  ]);
  const viewCount = useMemo(
    () => establishments.filter((item) => matchesArchiveView(item, archiveView)).length,
    [archiveView, establishments]
  );

  function updateField(field, value) {
    setForm((current) => nextEstablishmentForm(current, field, value));
  }

  function openModal() {
    setEditingEstablishment(null);
    setForm(initialForm);
    setFormError("");
    setShowModal(true);
  }

  function openEditModal(establishment, options = {}) {
    if (isArchived(establishment)) {
      // Archived records are read-only (the server refuses the edit too).
      setArchiveMessage(ARCHIVED_READ_ONLY_MESSAGE);
      return;
    }
    const { forceEnablePermit = false } = options;
    setEditingEstablishment(establishment);

    // Stored values load exactly as recorded; nothing is back-filled or coerced.
    const loaded = formFromEstablishment(establishment);

    // Only the explicit "Issue & Generate Permit Now" action pre-fills a new
    // permit. Staff still review these values before saving.
    if (forceEnablePermit) {
      loaded.has_permit = true;

      if (
        !loaded.permit_number.trim() ||
        loaded.permit_number.toLowerCase().includes("no permit")
      ) {
        loaded.permit_number = generatePermitNumber(
          establishments,
          loaded.permit_size || "sp"
        );
      }
      if (!loaded.permit_issued_date) {
        loaded.permit_issued_date = new Date().toISOString().slice(0, 10);
      }
      if (!loaded.permit_expiry_date) {
        loaded.permit_expiry_date = `${new Date().getFullYear()}-12-31`;
      }
      // Issuing a permit is an administrative act, not an inspection finding,
      // so it never sets a compliance status. Only an inspection does that.
      if (loaded.permit_status === "no_permit") {
        loaded.permit_status = "active";
      }
    }

    setForm(loaded);
    setFormError("");
    setShowModal(true);
  }

  function openDetailModal(establishment) {
    setPrintMessage("");
    setPrintDialog(null);
    setResetDialog(null);
    setSelectedEstablishment(establishment);
  }

  function closeDetailModal() {
    setSelectedEstablishment(null);
  }

  function editSelectedEstablishment(forceEnablePermit = false) {
    const target = selectedEstablishment;

    setSelectedEstablishment(null);

    if (target) {
      openEditModal(target, { forceEnablePermit });
    }
  }

  function closeModal(force = false) {
    if (saving && force !== true) return;
    setShowModal(false);
    setEditingEstablishment(null);
    setForm(initialForm);
    setFormError("");
  }

  // Print windows are opened inside the click handler, before any await, or
  // pop-up blockers stop them. The tracking code goes from the answer straight
  // into that window's HTML; it is never put in state, storage or the URL.
  function openPrintWindow() {
    const printWindow = window.open("", "_blank", "width=860,height=900");
    if (!printWindow) {
      setPrintMessage("The browser blocked the print window. Allow pop-ups and try again.");
      return null;
    }
    printWindow.document.open?.();
    printWindow.document.write(printPreparingHtml());
    printWindow.document.close();
    return printWindow;
  }

  function beginCodeWork() {
    if (codeBusyRef.current) return false;
    codeBusyRef.current = true;
    setCodeBusy(true);
    return true;
  }

  function endCodeWork() {
    codeBusyRef.current = false;
    setCodeBusy(false);
  }

  async function refreshSelected(establishmentId) {
    const refreshed = refreshEstablishments ? await refreshEstablishments() : null;
    const updated = (refreshed || []).find((item) => item.id === establishmentId);
    if (updated) {
      setSelectedEstablishment((current) =>
        current && current.id === updated.id ? updated : current
      );
    }
  }

  async function printWithTrackingCode(establishment, timeline) {
    setPrintMessage("");
    if (codeBusyRef.current) return;
    const printWindow = openPrintWindow();
    if (!printWindow) return;
    beginCodeWork();
    try {
      printEstablishmentReport(establishment, timeline, await fetchOwnerTrackingCode(establishment.id), printWindow);
    } catch (requestError) {
      printWindow.close?.();
      if (requestError?.status === 409 && requestError?.details?.code === "no_reprintable_code") {
        setPrintDialog({ type: "generate" });
      } else if (requestError?.status === 503) {
        setPrintDialog({ type: "unavailable", message: getErrorMessage(requestError) });
      } else {
        setPrintMessage(`Nothing was printed. ${getErrorMessage(requestError)}`);
      }
    } finally {
      endCodeWork();
    }
  }

  async function generateCodeAndPrint(establishment, timeline) {
    if (codeBusyRef.current) return;
    const printWindow = openPrintWindow();
    if (!printWindow) {
      setPrintDialog(null);
      return;
    }
    beginCodeWork();
    try {
      printEstablishmentReport(establishment, timeline, await resetOwnerTrackingCode(establishment.id), printWindow);
      setPrintDialog(null);
    } catch (requestError) {
      printWindow.close?.();
      setPrintDialog(null);
      setPrintMessage(`No tracking code was generated and nothing was printed. ${getErrorMessage(requestError)}`);
      return;
    } finally {
      endCodeWork();
    }
    await refreshSelected(establishment.id);
  }

  function printRecordWithoutCode(establishment, timeline) {
    setPrintDialog(null);
    const printWindow = openPrintWindow();
    if (printWindow) {
      printEstablishmentReport(establishment, timeline, null, printWindow);
    }
  }

  async function confirmResetCode(establishment) {
    if (!beginCodeWork()) return;
    try {
      // The answer carries the new code; it is not kept (Print fetches it again).
      await resetOwnerTrackingCode(establishment.id);
      setResetDialog({ stage: "done" });
    } catch (requestError) {
      setResetDialog({ stage: "confirm", error: `The code was not reset. ${getErrorMessage(requestError)}` });
      return;
    } finally {
      endCodeWork();
    }
    await refreshSelected(establishment.id);
  }

  function getErrorMessage(requestError) {
    if (requestError?.details?.detail) {
      return requestError.details.detail;
    }

    if (requestError?.details && typeof requestError.details === "object") {
      return Object.entries(requestError.details)
        .map(([field, messages]) => {
          const text = Array.isArray(messages) ? messages.join(" ") : messages;
          return `${field}: ${text}`;
        })
        .join(" ");
    }

    return requestError?.message || "Unable to save establishment.";
  }

  async function handleSubmit(event) {
    const requestCurrent = sessionCurrent.checkpoint();
    event.preventDefault();
    if (saving || !requestCurrent()) return;
    const sitioError = sitioSelectionError(form);
    if (sitioError) {
      setFormError(sitioError); return;
    }

    const values = toApiValues(form);
    const validationError = validatePayload(values, editingEstablishment)
      || reinstatementError(form, editingEstablishment);

    if (validationError) {
      setFormError(validationError);
      return;
    }

    const changes = editingEstablishment
      ? applySitioPayload(buildEditPayload(form, editingEstablishment), form)
      : null;

    if (changes && Object.keys(changes).length === 0) {
      // Nothing was changed, so there is nothing to save.
      closeModal();
      return;
    }

    if (changes && isReinstatement(editingEstablishment, values.permit_status)) {
      changes.reinstatement_reason = form.reinstatement_reason.trim();
    }

    if (changes && ("latitude" in changes || "longitude" in changes)) {
      changes.latitude = values.latitude;
      changes.longitude = values.longitude;
      if (values.latitude !== null && values.longitude !== null) changes.location_capture = { method: "manual" };
    }
    setSaving(true);
    setFormError("");

    try {
      if (editingEstablishment) {
        await updateEstablishment(editingEstablishment.id, changes);
      } else {
        await submitNewEstablishment(form, createEstablishment);
      }

      if (!requestCurrent()) return;
      setSaveMessage(`${values.business_name} ${editingEstablishment ? "updated" : "registered"} successfully.`);
      closeModal(true);
    } catch (requestError) {
      if (!requestCurrent()) return;
      setFormError(getErrorMessage(requestError));
    } finally {
      if (requestCurrent()) setSaving(false);
    }
  }

  function openArchiveDialog(establishment) {
    setArchiveError("");
    setArchiveMessage("");
    setArchiveTarget(establishment);
  }

  async function confirmArchive(reason) {
    if (!archiveTarget || archiveBusy) return;
    setArchiveBusy(true);
    setArchiveError("");
    try {
      await archiveEstablishment(archiveTarget.id, reason);
      setArchiveMessage(`${archiveTarget.business_name} was archived. Nothing was deleted; find it under Archived.`);
      setArchiveTarget(null);
    } catch (requestError) {
      setArchiveError(getErrorMessage(requestError));
    } finally {
      setArchiveBusy(false);
    }
  }

  async function handleRestore(establishment) {
    setArchiveMessage("");
    try {
      await restoreEstablishment(establishment.id);
      setArchiveMessage(`${establishment.business_name} was restored and is active again.`);
    } catch (requestError) {
      setArchiveMessage(getErrorMessage(requestError));
    }
  }

  function handleExport() {
    const headers = [
      "Establishment ID",
      "Business Name",
      "Owner",
      "Business Type",
      "Permit Coverage (SP/Large)",
      "Permit Number",
      "Barangay",
      "Address",
      "Contact Number",
      "Permit Status",
      "Compliance Status",
      "Remarks",
      "Underlying Business Type",
      "Record Status",
    ];
    const rows = filteredEstablishments.map((item) => [
      item.id,
      item.business_name,
      item.owner_name,
      businessTypeDisplayLabel(item.business_type_name),
      item.permit_size_label || item.permit_size?.toUpperCase(),
      item.permit_number,
      item.barangay,
      item.address,
      item.contact_number,
      item.permit_status_label,
      complianceLabel(item.compliance_status, item.compliance_status_label),
      item.remarks,
      item.business_type_name,
      isArchived(item) ? "Archived" : "Active",
    ]);

    exportCsv(datedCsvFilename("sanitary-establishments"), headers, rows);
  }

  if (loading) {
    return (
      <div className="establishment-page establishment-records-page">
        <div className="sanitation-loading">
          <div className="sanitation-spinner" />
          <p className="sanitation-loading-text">Loading establishments...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="establishment-page establishment-records-page">
      {saveMessage ? <p className="registration-success" role="status">{saveMessage}</p> : null}
      <div className="establishment-header">
        <div className="establishment-header-left">
          <button
            type="button"
            className="establishment-back-btn"
            onClick={() => navigate(-1)}
            title="Go back to previous page"
          >
            <FiArrowLeft /> Back
          </button>
          <div>
            <h1>Establishment Records</h1>
            <p>Manage and monitor all registered establishments</p>
          </div>
        </div>

        <div className="sanitation-header-actions">
          <button
            type="button"
            className="sanitation-export-btn"
            onClick={handleExport}
          >
            <FiDownload /> Export CSV
          </button>

          <button
            type="button"
            className="add-establishment-btn"
            onClick={openModal}
          >
            <FiPlus /> Add Establishment
          </button>
        </div>
      </div>

      {hasActiveFilters ? (
        <div className="active-filter-banner">
          <div>
            <strong>Active Filters:</strong>
            {search ? <span> Search: <em>"{search}"</em></span> : null}
            {statusFilter !== "all" ? <span> • Status: <em>{statusFilter}</em></span> : null}
            {barangayFilter !== "all" ? <span> • Barangay: <em>{barangayFilter}</em></span> : null}
            {businessTypeFilter !== "all" ? (
              <span> • Type: <em>{businessTypeFilter}</em></span>
            ) : null}
            {permitFilter !== "all" ? <span> • Permit: <em>{permitFilter}</em></span> : null}
          </div>
          <button type="button" onClick={handleClearFilters}>
            <FiRotateCcw /> Reset Filters
          </button>
        </div>
      ) : null}

      {error ? <p className="sanitation-error-text">{error}</p> : null}
      {archiveMessage ? (
        <p className="establishment-archive-message" role="status">{archiveMessage}</p>
      ) : null}
      {printMessage && !selectedEstablishment ? (
        <p className="sanitation-error-text" role="alert">
          {printMessage}
        </p>
      ) : null}

      <section className="establishment-table-card establishment-records-table">
        <div className="establishment-archive-views" role="group" aria-label="Show establishments">
          {ARCHIVE_VIEWS.map((view) => (
            <button
              key={view.value}
              type="button"
              className={archiveView === view.value ? "is-active" : undefined}
              aria-pressed={archiveView === view.value}
              onClick={() => setArchiveView(view.value)}
            >
              {view.label}
            </button>
          ))}
        </div>
        <div className="establishment-tools">
          <div className="establishment-search">
            <FiSearch />
            <input
              type="text"
              placeholder="Search by name, owner, type, or barangay..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>

          <select
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
          >
            <option value="all">All Statuses</option>
            {statusOptions.map((status) => (
              <option key={status.value} value={status.value}>
                {status.label}
              </option>
            ))}
          </select>

          <select
            value={barangayFilter}
            onChange={(event) => setBarangayFilter(event.target.value)}
          >
            <option value="all">All Barangays</option>
            {barangayOptions.map((barangay) => (
              <option key={barangay} value={barangay}>
                {barangay}
              </option>
            ))}
          </select>

          <select
            value={businessTypeFilter}
            onChange={(event) => setBusinessTypeFilter(event.target.value)}
          >
            <option value="all">All Business Types</option>
            {businessTypeFilterOptions.map((label) => (
              <option key={label} value={label}>
                {label}
              </option>
            ))}
          </select>

          <select
            value={permitFilter}
            onChange={(event) => setPermitFilter(event.target.value)}
          >
            <option value="all">All Permit Statuses</option>
            {permitStatusOptions.map((status) => (
              <option key={status.value} value={status.value}>
                {status.label}
              </option>
            ))}
          </select>
        </div>

        <div className="establishment-table-wrap">
          <table>
            <thead>
              <tr>
                <th style={{ width: "6%" }}>ID</th>
                <th style={{ width: "22%" }}>Business Name</th>
                <th style={{ width: "16%" }}>Owner / Proprietor</th>
                <th style={{ width: "20%" }}>Business Type</th>
                <th style={{ width: "22%" }}>Address</th>
                <th style={{ width: "14%", textAlign: "center" }}>Status</th>
                <th style={{ width: "10%", textAlign: "center" }}>Action</th>
              </tr>
            </thead>

            <tbody>
              {filteredEstablishments.length ? (
                filteredEstablishments.map((item) => (
                  <tr key={item.id} className={isArchived(item) ? "is-archived" : undefined}>
                    <td>{item.id}</td>
                    <td>
                      <strong>{item.business_name}</strong>
                      {isArchived(item) ? (
                        <>
                          <span className="establishment-archived-badge">Archived</span>
                          <small className="establishment-archived-line">{archivedLine(item)}</small>
                        </>
                      ) : null}
                    </td>
                    <td>{item.owner_name}</td>
                    {/* Client-facing category; the record keeps its real business type id. */}
                    <td>{businessTypeDisplayLabel(item.business_type_name)}</td>
                    <td>{item.address || `Brgy. ${item.barangay}, Mauban`}</td>
                    <td style={{ textAlign: "center" }}>
                      <span
                        className={`status-pill ${statusClass(
                          complianceLabel(item.compliance_status, item.compliance_status_label)
                        )}`}
                      >
                        {complianceLabel(item.compliance_status, item.compliance_status_label)}
                      </span>
                    </td>
                    <td style={{ textAlign: "center" }}>
                      <div className="establishment-action-buttons">
                        <button
                          type="button"
                          className="establishment-icon-btn view"
                          title="View establishment"
                          onClick={() => openDetailModal(item)}
                        >
                          <FiEye />
                        </button>

                        {isArchived(item) ? (
                          canArchive ? (
                            <button
                              type="button"
                              className="establishment-restore-btn"
                              onClick={() => handleRestore(item)}
                            >
                              <FiRotateCcw aria-hidden="true" /> Restore
                            </button>
                          ) : null
                        ) : (
                          <>
                            <button
                              type="button"
                              className="establishment-icon-btn edit"
                              title="Edit establishment"
                              onClick={() => openEditModal(item)}
                            >
                              <FiEdit2 />
                            </button>
                            {canArchive ? (
                              <RowActionsMenu
                                label={`More actions for ${item.business_name}`}
                                items={[{ label: "Archive", danger: true, onSelect: () => openArchiveDialog(item) }]}
                              />
                            ) : null}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="7" className="establishment-empty">
                    {archiveView === "archived" ? "No archived establishments." : "No establishment records found."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="establishment-pagination">
          <p>
            Showing {filteredEstablishments.length} of {viewCount}{" "}
            {archiveView === "archived" ? "Archived Establishments" : archiveView === "all" ? "Establishments (all)" : "Establishments"}
          </p>

          <div>
            <button type="button">
              <FiChevronLeft />
            </button>
            <button type="button">
              <FiChevronRight />
            </button>
          </div>
        </div>
      </section>

      {archiveTarget ? (
        <ArchiveEstablishmentDialog
          establishment={archiveTarget}
          busy={archiveBusy}
          error={archiveError}
          onCancel={() => { if (!archiveBusy) setArchiveTarget(null); }}
          onConfirm={confirmArchive}
        />
      ) : null}

      {showModal ? (
        <RegisterEstablishmentModal
          form={form}
          establishments={establishments}
          businessTypes={businessTypes}
          barangays={barangays}
          barangayOptions={barangayOptions}
          saving={saving}
          formError={formError}
          editingEstablishment={editingEstablishment}
          onChange={updateField}
          onClose={closeModal}
          onSubmit={handleSubmit}
        />
      ) : null}

      {selectedEstablishment ? (
        <EstablishmentDetailModal
          establishment={selectedEstablishment}
          timeline={selectedTimeline}
          onClose={closeDetailModal}
          onEdit={editSelectedEstablishment}
          canIssueOwnerSlips={canIssueOwnerSlips}
          codeBusy={codeBusy}
          onPrint={() => printWithTrackingCode(selectedEstablishment, selectedTimeline)}
          onResetCode={() => setResetDialog({ stage: "confirm" })}
          printMessage={printMessage}
        />
      ) : null}

      {selectedEstablishment && printDialog?.type === "generate" ? (
        <div className="establishment-modal-backdrop">
          <section
            className="establishment-detail-modal"
            role="alertdialog"
            aria-modal="true"
            aria-label="Generate a tracking code"
          >
            <h3>No tracking code yet</h3>
            <p>
              This establishment has no permanent tracking code yet. Generate one now? The owner
              will use it in the mobile app.
            </p>
            <div className="establishment-detail-actions">
              <button type="button" className="sanitation-export-btn" disabled={codeBusy} onClick={() => setPrintDialog(null)}>
                Cancel
              </button>
              <button
                type="button"
                className="add-establishment-btn"
                disabled={codeBusy}
                onClick={() => generateCodeAndPrint(selectedEstablishment, selectedTimeline)}
              >
                {codeBusy ? "Generating…" : "Generate"}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      {selectedEstablishment && printDialog?.type === "unavailable" ? (
        <div className="establishment-modal-backdrop">
          <section
            className="establishment-detail-modal"
            role="alertdialog"
            aria-modal="true"
            aria-label="Tracking code unavailable"
          >
            <h3>Tracking code unavailable</h3>
            <p className="sanitation-error-text" role="alert">{printDialog.message}</p>
            <p>You can print the record without the tracking code. It will say "Tracking code not included".</p>
            <div className="establishment-detail-actions">
              <button type="button" className="sanitation-export-btn" onClick={() => setPrintDialog(null)}>
                Cancel
              </button>
              <button
                type="button"
                className="add-establishment-btn"
                onClick={() => printRecordWithoutCode(selectedEstablishment, selectedTimeline)}
              >
                Print record without tracking code
              </button>
            </div>
          </section>
        </div>
      ) : null}

      {selectedEstablishment && resetDialog ? (
        <div className="establishment-modal-backdrop">
          <section
            className="establishment-detail-modal"
            role="alertdialog"
            aria-modal="true"
            aria-label="Reset tracking code"
          >
            {resetDialog.stage === "done" ? (
              <>
                <h3>New tracking code generated</h3>
                <p>
                  The old code no longer works. Print the record now and give the new printout to
                  the owner.
                </p>
                <div className="establishment-detail-actions">
                  <button type="button" className="sanitation-export-btn" onClick={() => setResetDialog(null)}>
                    Close
                  </button>
                  <button
                    type="button"
                    className="add-establishment-btn"
                    disabled={codeBusy}
                    onClick={() => {
                      setResetDialog(null);
                      printWithTrackingCode(selectedEstablishment, selectedTimeline);
                    }}
                  >
                    <FiPrinter /> Print now
                  </button>
                </div>
              </>
            ) : (
              <>
                <h3>Reset tracking code?</h3>
                <p>
                  A new tracking code will be generated for {selectedEstablishment.business_name}.
                  The old code and any printed copy stop working immediately, and the owner must
                  get the new printout.
                </p>
                {resetDialog.error ? (
                  <p className="sanitation-error-text" role="alert">{resetDialog.error}</p>
                ) : null}
                <div className="establishment-detail-actions">
                  <button type="button" className="sanitation-export-btn" disabled={codeBusy} onClick={() => setResetDialog(null)}>
                    Cancel
                  </button>
                  <button
                    type="button"
                    className="establishment-danger-btn"
                    disabled={codeBusy}
                    onClick={() => confirmResetCode(selectedEstablishment)}
                  >
                    {codeBusy ? "Resetting…" : "Reset code"}
                  </button>
                </div>
              </>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}

function EstablishmentDetailModal({
  establishment,
  timeline,
  onClose,
  onEdit,
  canIssueOwnerSlips = false,
  codeBusy = false,
  onPrint,
  onResetCode,
  printMessage = "",
}) {
  const displayLabel = businessTypeDisplayLabel(establishment.business_type_name);
  const archived = isArchived(establishment);
  const hasCoordinates =
    optionalNumber(establishment.latitude) !== null &&
    optionalNumber(establishment.longitude) !== null;
  // The current schema does not retain whether coordinates were selected by
  // staff or generated by the backend from the barangay. Treat every valid
  // point as a non-verified map reference, and never link invalid legacy data.
  const hasValidMapReference = hasValidMaubanCoordinates(
    establishment.latitude,
    establishment.longitude
  );
  const mapsUrl = hasValidMapReference
    ? `https://www.google.com/maps/search/?api=1&query=${establishment.latitude},${establishment.longitude}`
    : "";
  const verifyPath = permitVerifyPath(establishment);
  const openComplaints =
    establishment.open_complaints === null ||
    establishment.open_complaints === undefined
      ? null
      : String(establishment.open_complaints);

  return (
    <div className="establishment-modal-backdrop">
      <section
        className="establishment-detail-modal establishment-details-view"
        role="dialog"
        aria-modal="true"
        aria-label={`${establishment.business_name} establishment details`}
      >
        <button type="button" className="modal-close-btn" onClick={onClose}>
          <FiX />
        </button>

        <div className="establishment-detail-header">
          <div>
            <span>Establishment Profile</span>
            <h2>{establishment.business_name}</h2>
            <p>
              {displayLabel} | {establishment.barangay}
            </p>
            {/* Real underlying type, shown only when it differs from the label. */}
            {isSameBusinessTypeText(
              displayLabel,
              establishment.business_type_name
            ) ? null : (
              <p className="underlying-type">
                {establishment.business_type_name}
              </p>
            )}
            <p className="establishment-record-id">
              Establishment ID: {establishment.id} (internal record number, not
              a permit number)
            </p>
          </div>

          <div className="establishment-detail-actions">
            <button
              type="button"
              className="sanitation-export-btn"
              disabled={codeBusy}
              onClick={onPrint}
            >
              <FiPrinter /> Print
            </button>
            {canIssueOwnerSlips ? (
              <button
                type="button"
                className="establishment-danger-btn establishment-reset-code-btn"
                disabled={codeBusy || archived}
                title={archived ? ARCHIVED_READ_ONLY_MESSAGE : undefined}
                onClick={onResetCode}
              >
                <FiRefreshCw /> Reset tracking code
              </button>
            ) : null}
            <button
              type="button"
              className="add-establishment-btn"
              disabled={archived}
              title={archived ? ARCHIVED_READ_ONLY_MESSAGE : undefined}
              onClick={() => onEdit(false)}
            >
              <FiEdit2 /> Edit
            </button>
          </div>
        </div>

        {archived ? (
          <div className="establishment-archived-banner" role="note">
            <strong>{archivedLine(establishment)}</strong>
            <p>{ARCHIVED_READ_ONLY_MESSAGE}</p>
          </div>
        ) : null}

        <FrontPhoto key={establishment.id} kind="establishment" recordId={establishment.id} readOnly={archived} />
        <h3 className="establishment-detail-section-title">Establishment Details</h3>
        <div className="establishment-detail-grid">
          <InfoTile label="Establishment ID" value={String(establishment.id)} />
          <InfoTile label="Owner / Proprietor" value={establishment.owner_name} />
          <InfoTile label="Business Type" value={displayLabel} />
          <InfoTile label="Contact Number" value={establishment.contact_number} />
          <InfoTile label="Owner's Slip" value={ownerSlipStatusText(establishment)} />
        </div>

        {printMessage ? (
          <p className="sanitation-error-text" role="alert">
            {printMessage}
          </p>
        ) : null}

        <div className="establishment-detail-note">
          <FiFileText />
          <div>
            <strong>Remarks</strong>
            <p>{establishment.remarks || "No remarks recorded."}</p>
          </div>
        </div>

        <h3 className="establishment-detail-section-title">Location / Reference</h3>
        <div className="establishment-detail-grid">
          <InfoTile label="Barangay" value={establishment.barangay} />
          <InfoTile label="Complete Address" value={establishment.address} />
          <InfoTile
            label="Location Coordinates"
            value={
              hasCoordinates
                ? `${establishment.latitude}, ${establishment.longitude}`
                : "No location coordinates recorded"
            }
          />
          <InfoTile
            label="Map Reference"
            value={
              mapsUrl ? (
                <a href={mapsUrl} target="_blank" rel="noreferrer">
                  Open in Google Maps
                </a>
              ) : (
                hasCoordinates
                  ? "No valid map reference available"
                  : "No map reference recorded"
              )
            }
          />
        </div>

        <h3 className="establishment-detail-section-title">Sanitary Permit</h3>
        {establishment.has_permit ? null : (
          <p className="establishment-detail-empty">
            No sanitary permit is on record for this establishment.
          </p>
        )}
        <div className="establishment-detail-grid">
          <InfoTile
            label="Permit Number"
            value={establishment.permit_number || "No permit number recorded"}
          />
          <InfoTile
            label="Permit Status"
            value={establishment.permit_status_label || establishment.permit_status}
          />
          <InfoTile
            label="Permit Issued Date"
            value={formatDisplayDate(establishment.permit_issued_date)}
          />
          <InfoTile
            label="Permit Expiry Date"
            value={formatDisplayDate(establishment.permit_expiry_date)}
          />
          <InfoTile
            label="Permit Coverage (internal SP / Large)"
            value={establishment.permit_size_label || establishment.permit_size}
          />
        </div>

        <div className="establishment-detail-qr-card">
          {verifyPath ? (
            <div className="qr-box">
              <QRCodeSVG
                id="establishment-detail-qr-svg"
                role="img"
                aria-label={`Permit verification QR for ${establishment.permit_number}`}
                value={`${window.location.origin}${verifyPath}`}
                size={224}
                level="H"
                includeMargin={true}
              />
            </div>
          ) : null}
          <div className="qr-info">
            <div className="qr-badge-row">
              <span className="qr-badge official">Establishment Verification QR</span>
              {establishment.has_permit ? (
                <span className="qr-badge valid">
                  Permit: {establishment.permit_number || "number not recorded"}
                </span>
              ) : (
                <span className="qr-badge unissued">No permit on record</span>
              )}
            </div>
            <h4>Verification QR Code</h4>
            {verifyPath ? (
              <p>
                This code links to permit {establishment.permit_number}. Scanning
                it with the Mauban Mobile App or any smartphone camera opens the
                public verification page, which shows permit status and validity dates.
              </p>
            ) : (
              <p>
                No permit number is recorded, so there is no verification QR yet.
              </p>
            )}
            <div className="qr-actions">
              {verifyPath ? (
                <a
                  href={verifyPath}
                  target="_blank"
                  rel="noreferrer"
                  className="qr-test-link"
                >
                  Open Verification Page &rarr;
                </a>
              ) : null}
              {!establishment.has_permit && (
                <button
                  type="button"
                  className="qr-issue-btn"
                  disabled={archived}
                  onClick={() => onEdit(true)}
                >
                  + Issue & Generate Permit Now
                </button>
              )}
            </div>
          </div>
        </div>

        <h3 className="establishment-detail-section-title">Compliance Overview</h3>
        <div className="establishment-detail-grid">
          <InfoTile
            label="Compliance Status"
            value={complianceLabel(establishment.compliance_status, establishment.compliance_status_label) || establishment.compliance_status}
          />
          <InfoTile label="Open Complaints" value={openComplaints} />
        </div>

        <div className="establishment-timeline-panel">
          <div className="establishment-timeline-title">
            <FiFileText />
            <h3>Record Timeline</h3>
          </div>

          {timeline.length ? (
            <div className="establishment-timeline-list">
              {timeline.map((item) => (
                <div
                  className={`establishment-timeline-row ${item.tone}`}
                  key={item.id}
                >
                  <span className="timeline-dot" />
                  <div>
                    <strong>{item.title}</strong>
                    <p>{item.screenDetail ?? item.detail}</p>
                    {item.notes ? <TimelineInspectionNotes notes={item.notes} /> : null}
                    <small>{formatDisplayDate(item.date)}</small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="establishment-timeline-empty">
              No inspection, complaint, or renewal activity recorded yet.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

function InfoTile({ label, value }) {
  return (
    <div className="establishment-info-tile">
      <span>{label}</span>
      <strong>{value || "Not recorded"}</strong>
    </div>
  );
}

function statusClass(status = "") {
  return status.toLowerCase().replaceAll(" ", "-").replaceAll("_", "-").replace("non-compliant", "violation");
}

/**
 * True when a display label and a real business type name are the same text,
 * ignoring casing and spacing, so unmapped types (and types that map to
 * themselves) are not shown twice in the detail modal header.
 */
function isSameBusinessTypeText(displayLabel, realName) {
  const normalize = (value) =>
    String(value ?? "")
      .trim()
      .replace(/\s+/g, " ")
      .toLowerCase();

  return normalize(displayLabel) === normalize(realName);
}

// Staff-only screen view of an inspection's notes; null when it has none.
function inspectionTimelineNotes(inspection) {
  const notes = [];
  if (inspection.findings) notes.push({ label: "General Findings", text: inspection.findings });
  if (inspection.remarks) notes.push({ label: "Follow-up Instructions", text: inspection.remarks });
  (inspection.checklist_items || []).forEach((item) => {
    if (item.notes) notes.push({ label: item.requirement_name, text: item.notes });
  });
  return notes.length ? notes : null;
}

function TimelineInspectionNotes({ notes }) {
  return (
    <dl className="timeline-inspection-notes">
      {notes.map((note, index) => (
        <div key={`${note.label}-${index}`}>
          <dt>{note.label}</dt>
          <dd className="inspection-note-text">{note.text}</dd>
        </div>
      ))}
    </dl>
  );
}

function buildEstablishmentTimeline(
  establishment,
  inspections = [],
  complaints = [],
  renewals = []
) {
  const establishmentId = String(establishment.id);
  // Display label, matching the modal header, the table and the print report.
  const businessTypeText = businessTypeDisplayLabel(
    establishment.business_type_name
  );
  const rows = [
    {
      id: `establishment-${establishmentId}`,
      title: "Establishment record encoded",
      detail: `${businessTypeText || "Business"} in ${
        establishment.barangay || "unassigned barangay"
      }`,
      date:
        establishment.updated_at ||
        establishment.created_at ||
        establishment.permit_issued_date,
      tone: "good",
    },
  ];

  if (establishment.has_permit && establishment.permit_number) {
    rows.push({
      id: `permit-${establishmentId}`,
      title: "Sanitary permit recorded",
      detail: `${establishment.permit_number} | expires ${formatDisplayDate(
        establishment.permit_expiry_date
      )}`,
      date: establishment.permit_issued_date || establishment.created_at,
      tone:
        establishment.permit_status === "suspended" ||
        establishment.permit_status === "no_permit"
          ? "danger"
          : "good",
    });
  }

  inspections
    .filter((item) => String(item.establishment) === establishmentId)
    .forEach((item) => {
      const status =
        item.status_after_inspection_label || item.status_after_inspection;

      rows.push({
        id: `inspection-${item.id}`,
        title: item.is_draft ? "Inspection draft saved" : "Inspection conducted",
        // `detail` is also the printed record's text; it is left as it was.
        detail: [
          item.inspector_name || "Inspector not assigned",
          status || "No status",
          item.findings || item.remarks || "No findings recorded",
        ]
          .filter(Boolean)
          .join(" | "),
        // On screen only: every note type, labelled, instead of findings-or-remarks.
        screenDetail: [item.inspector_name || "Inspector not assigned", status || "No status"].join(" | "),
        notes: inspectionTimelineNotes(item),
        date: item.inspection_date || item.updated_at,
        tone: timelineTone(status),
      });
    });

  complaints
    .filter((item) => String(item.establishment) === establishmentId)
    .forEach((item) => {
      rows.push({
        id: `complaint-${item.id}`,
        title: "Complaint follow-up",
        detail: [
          item.category,
          item.status_label || item.status,
          item.action_taken || item.description,
        ]
          .filter(Boolean)
          .join(" | "),
        date: item.reported_date || item.updated_at,
        tone: item.priority === "high" ? "danger" : "warning",
      });
    });

  renewals
    .filter((item) => String(item.establishment) === establishmentId)
    .forEach((item) => {
      rows.push({
        id: `renewal-${item.id}`,
        title: "Permit renewal activity",
        detail: [
          item.renewal_id,
          item.stage_label || item.stage,
          `payment ${item.payment_status_label || item.payment_status}`,
        ]
          .filter(Boolean)
          .join(" | "),
        date: item.updated_at || item.expiration_date,
        tone: item.stage === "lapsed" ? "danger" : "warning",
      });
    });

  return rows.sort((a, b) => toSortableDate(b.date) - toSortableDate(a.date));
}

function timelineTone(status = "") {
  const normalized = String(status).toLowerCase();

  if (normalized.includes("violation") || normalized.includes("suspended")) {
    return "danger";
  }

  if (
    normalized.includes("completion") ||
    normalized.includes("upcoming") ||
    normalized.includes("pending") ||
    normalized.includes("renewal")
  ) {
    return "warning";
  }

  return "good";
}

function toSortableDate(value) {
  const time = new Date(value || 0).getTime();
  return Number.isNaN(time) ? 0 : time;
}

function formatDisplayDate(value) {
  if (!value) {
    return "No date recorded";
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return new Intl.DateTimeFormat("en-PH", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  }).format(date);
}

// The private printout handed to the owner: the record plus the owner's
// tracking code and its QR (payload: the plain code). `slip` is the
// tracking-code answer, or null to print with "Tracking code not included".
function printEstablishmentReport(establishment, timeline, slip, printWindow) {
  const printedAt = new Intl.DateTimeFormat("en-PH", {
    year: "numeric",
    month: "long",
    day: "2-digit",
  }).format(new Date());

  const storedPermitNumber = String(establishment.permit_number ?? "");
  const printedPermitNumber = storedPermitNumber.trim()
    ? storedPermitNumber
    : "No permit number recorded";

  const timelineRows = timeline.length
    ? timeline
        .map(
          (item) => `
            <tr>
              <td>${escapeHtml(formatDisplayDate(item.date))}</td>
              <td>${escapeHtml(item.title)}</td>
              <td>${escapeHtml(item.detail)}</td>
            </tr>`
        )
        .join("")
    : `<tr><td colspan="3">No inspection, complaint, or renewal activity recorded yet.</td></tr>`;

  const realTypeName = establishment.business_type_name || "";
  const categoryLabel = businessTypeDisplayLabel(realTypeName);
  const categoryBox = categoryLabel && !isSameBusinessTypeText(categoryLabel, realTypeName)
    ? `<div class="box"><span>Business Category</span><strong>${escapeHtml(categoryLabel)}</strong></div>`
    : "";

  printWindow.document.open?.();
  printWindow.document.write(`
    <!doctype html>
    <html>
      <head>
        <title>Sanitary Establishment Record - ${escapeHtml(establishment.business_name)}</title>
        <style>
          body { font-family: Arial, sans-serif; color: #111827; margin: 32px; }
          .office { text-align: center; border-bottom: 2px solid #0f6b3f; padding-bottom: 14px; margin-bottom: 20px; }
          .office h1 { margin: 6px 0 2px; font-size: 20px; text-transform: uppercase; }
          .office p { margin: 2px 0; font-size: 12px; }
          h2 { margin: 0 0 14px; font-size: 18px; }
          
          .print-qr-banner {
            display: flex;
            align-items: center;
            gap: 18px;
            border: 2px solid #0f6b3f;
            border-radius: 8px;
            padding: 14px 18px;
            background: #f0fdf4;
            margin-bottom: 20px;
          }
          .print-qr-code {
            flex-shrink: 0;
            background: #ffffff;
            padding: 6px;
            border-radius: 6px;
            border: 1px solid #cbd5d1;
            display: flex;
            align-items: center;
            justify-content: center;
          }
          .print-qr-code svg, .print-qr-code img {
            width: 128px;
            height: 128px;
            display: block;
          }
          .print-qr-details {
            flex: 1;
            min-width: 0;
            overflow-wrap: anywhere;
          }
          .print-qr-tag {
            font-size: 11px;
            font-weight: 800;
            text-transform: uppercase;
            color: #065f46;
            letter-spacing: 0.5px;
          }
          .print-qr-title {
            font-size: 16px;
            font-weight: 800;
            color: #0f172a;
            margin: 2px 0 4px;
          }
          .print-qr-permit {
            font-size: 13px;
            color: #1e293b;
            margin-bottom: 4px;
          }
          .print-qr-details p {
            margin: 2px 0;
            font-size: 11px;
            color: #475569;
          }
          .print-tracking-code {
            font-family: "Courier New", Courier, monospace;
            font-size: 26px;
            font-weight: 700;
            letter-spacing: 2px;
            color: #0f172a;
            margin: 6px 0;
            white-space: nowrap;
          }
          .print-private {
            border: 2px solid #111827;
            padding: 8px 12px;
            font-size: 12px;
            font-weight: 700;
            margin: -8px 0 18px;
          }

          table { width: 100%; border-collapse: collapse; margin-bottom: 18px; }
          th, td { border: 1px solid #cbd5d1; padding: 9px 10px; font-size: 12px; vertical-align: top; }
          th { background: #edf7f1; text-align: left; }
          .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 18px; }
          .box { border: 1px solid #cbd5d1; padding: 10px; min-height: 48px; }
          .box span { display: block; font-size: 10px; font-weight: 700; text-transform: uppercase; color: #64748b; }
          .box strong { display: block; margin-top: 5px; font-size: 13px; }
          .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 80px; margin-top: 58px; }
          .line { border-top: 1px solid #111827; text-align: center; padding-top: 7px; font-size: 12px; }
          @media print {
            body { margin: 24px; }
            .signatures { margin-top: 24px; break-inside: avoid; page-break-inside: avoid; }
            .print-qr-banner { break-inside: avoid; page-break-inside: avoid; }
          }
        </style>
      </head>
      <body>
        <div class="office">
          <p>Republic of the Philippines</p>
          <p>Province of Quezon</p>
          <h1>Mauban Municipal Health Office</h1>
          <p>Sanitary Section</p>
          <p>Generated on ${escapeHtml(printedAt)}</p>
        </div>

        <h2>Sanitary Establishment Record <small style="font-size: 12px; color: #b91c1c;">PRIVATE: for the owner only</small></h2>
${trackingCodeSectionHtml(slip, {
  businessName: establishment.business_name,
  permitNumberText: printedPermitNumber,
})}

        <div class="grid">
          <div class="box"><span>Business Name</span><strong>${escapeHtml(
            establishment.business_name
          )}</strong></div>
          <div class="box"><span>Owner / Proprietor</span><strong>${escapeHtml(
            establishment.owner_name
          )}</strong></div>
          <div class="box"><span>Business Type</span><strong>${escapeHtml(
            realTypeName
          )}</strong></div>
          ${categoryBox}
          <div class="box"><span>Barangay</span><strong>${escapeHtml(
            establishment.barangay
          )}</strong></div>
          <div class="box"><span>Permit Number</span><strong>${escapeHtml(
            printedPermitNumber
          )}</strong></div>
          <div class="box"><span>Permit Status</span><strong>${escapeHtml(
            establishment.permit_status_label || establishment.permit_status
          )}</strong></div>
          <div class="box"><span>Compliance Status</span><strong>${escapeHtml(
            complianceLabel(establishment.compliance_status, establishment.compliance_status_label)
          )}</strong></div>
          <div class="box"><span>Contact Number</span><strong>${escapeHtml(
            establishment.contact_number || "Not recorded"
          )}</strong></div>
        </div>

        <table>
          <thead>
            <tr>
              <th style="width: 24%">Date</th>
              <th style="width: 28%">Activity</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>${timelineRows}</tbody>
        </table>

        <p><strong>Address:</strong> ${escapeHtml(establishment.address)}</p>
        <p><strong>Remarks:</strong> ${escapeHtml(
          establishment.remarks || "No remarks recorded."
        )}</p>

        <div class="signatures">
          <div class="line">Prepared by</div>
          <div class="line">Municipal Health Officer / Sanitary Inspector</div>
        </div>
      </body>
    </html>
  `);
  printWindow.document.close();
  printWindow.focus?.();
  printWindow.print?.();
}

function escapeHtml(value = "") {
  return String(value ?? "").replace(/[&<>"']/g, (character) => {
    const entities = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#039;",
    };

    return entities[character];
  });
}

export default EstablishmentRecords;
