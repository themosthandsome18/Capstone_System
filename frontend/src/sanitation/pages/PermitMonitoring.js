import { currentEstablishments } from "../utils/establishmentArchive";
import { complianceLabel } from "../utils/complianceLabel";
import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  FiAlertCircle,
  FiAlertOctagon,
  FiAlertTriangle,
  FiCheck,
  FiCheckCircle,
  FiClock,
  FiSearch,
} from "react-icons/fi";
import { useSanitationData } from "../context/SanitationDataContext";
import { useAuth } from "../../auth/AuthContext";
import {
  issueSanitationEnforcementStage,
  markSanitationEnforcementComplied,
} from "../services/sanitationApi";
import MarkCompliedDialog, { REINSPECTION_NEEDED } from "../components/MarkCompliedDialog";

const enforcementStages = {
  "": { label: "Not recorded", color: "neutral", next: "warning" },
  warning: { label: "Warning", color: "yellow", next: "nov_1" },
  nov_1: { label: "Notice of Violation 1", color: "orange", next: "nov_2" },
  nov_2: { label: "Notice of Violation 2", color: "orange", next: "nov_3" },
  nov_3: { label: "Notice of Violation 3", color: "orange", next: "suspension" },
  suspension: { label: "Suspension", color: "red" },
};

// Open cases that "Mark as complied" can close. Suspension is final.
const CLOSABLE_STAGES = ["warning", "nov_1", "nov_2", "nov_3"];

function enforcementConfig(row) {
  return enforcementStages[row.enforcement_stage ?? ""] || { label: "Unknown stage", color: "neutral" };
}

const permitStatusOptions = [
  { value: "all", label: "All" },
  { value: "active", label: "Active" },
  { value: "renewal_due", label: "Renewal Due" },
  { value: "conditional", label: "Conditional" },
  { value: "suspended", label: "Suspended" },
  { value: "no_permit", label: "No Permit" },
];

const SEVERITY_CONFIG = {
  suspended: {
    rank: 1,
    level: "critical",
    badgeLabel: "Critical • Suspended",
    desc: "Major sanitary violation or official MHO closure order.",
  },
  no_permit: {
    rank: 2,
    level: "high",
    badgeLabel: "Urgent • No Permit",
    desc: "Operating without permit. Subject to immediate sanitary inspection.",
  },
  conditional: {
    rank: 3,
    level: "medium",
    badgeLabel: "Moderate • Conditional",
    desc: "Permit issued with pending sanitary requirements to complete.",
  },
  renewal_due: {
    rank: 4,
    level: "low",
    badgeLabel: "Notice • Renewal Due",
    desc: "Permit expiring soon within standard 30-day period.",
  },
};

function PermitMonitoring() {
  const navigate = useNavigate();
  const { establishments: allEstablishments, inspections, permitData, loading, error,
    refreshEstablishments, refreshPermitData } =
    useSanitationData();
  // Archived establishments stay viewable in Establishment Records and reports, but are
  // left out of this page's current lists and counts (as the server does).
  const establishments = useMemo(() => currentEstablishments(allEstablishments), [allEstablishments]);
  const { role } = useAuth();
  const canIssue = role === "admin" || role === "sanitation";
  const issuingRef = useRef(false);
  const [issuing, setIssuing] = useState(false);
  const [refreshRequired, setRefreshRequired] = useState(false);
  const [feedback, setFeedback] = useState(null);
  // The row as it was when the dialog opened: its stage is the one staff decided on.
  const [complying, setComplying] = useState(null);

  function openComplied(row) {
    if (issuingRef.current || refreshRequired || !canIssue) return;
    setFeedback(null);
    setComplying({ row, error: "", conflict: false });
  }

  async function markComplied(note) {
    if (issuingRef.current || !complying) return;
    const { row } = complying;
    issuingRef.current = true;
    setIssuing(true);
    setComplying({ row, error: "", conflict: false });
    let requestError;
    try {
      await markSanitationEnforcementComplied(row.id, row.enforcement_stage, note);
    } catch (error) {
      requestError = error;
    }
    if (requestError) {
      const details = requestError.details || {};
      setComplying({
        row,
        error: details.detail || details.note?.[0] || requestError.message || "Unable to mark as complied.",
        conflict: requestError.status === 409,
      });
    } else {
      setComplying(null);
    }
    try {
      await refreshMonitoring();
      if (!requestError) {
        setFeedback({ message: `${row.business_name} marked as complied. Enforcement stage: Not recorded.` });
      }
    } catch {
      setRefreshRequired(true);
      setFeedback({ error: true, message: "Records could not be refreshed. Refresh before making another enforcement decision." });
    } finally {
      issuingRef.current = false;
      setIssuing(false);
    }
  }

  async function refreshMonitoring() {
    // Both must succeed before a new decision can use the displayed values.
    await Promise.all([refreshEstablishments(), refreshPermitData()]);
    setRefreshRequired(false);
  }

  async function issueStage(row) {
    const config = enforcementConfig(row);
    if (issuingRef.current || refreshRequired || !canIssue || !config.next) return;
    issuingRef.current = true;
    const nextLabel = enforcementStages[config.next].label;
    const confirmed = window.confirm(
      `${row.business_name}\nCurrent enforcement stage: ${config.label}\nIssue: ${nextLabel}?` +
      (config.next === "suspension" ? "\nThis also suspends the permit. Lifting it needs a passing re-inspection and a reason." : "")
    );
    if (!confirmed) {
      issuingRef.current = false;
      return;
    }
    setIssuing(true);
    setFeedback(null);
    let result;
    let requestError;
    try {
      result = await issueSanitationEnforcementStage(row.id, config.next, row.enforcement_stage ?? "");
    } catch (error) {
      requestError = error;
    }
    try {
      await refreshMonitoring();
      if (requestError?.status === 409) {
        setFeedback({ error: true, message: "The enforcement stage changed. Records refreshed. Review the current stage and confirm a new decision." });
      } else if (requestError) {
        setFeedback({ error: true, message: requestError.details?.detail || requestError.message || "Unable to issue enforcement stage." });
      } else {
        setFeedback({ message: result.changed ? `${nextLabel} issued for ${row.business_name}.` : "No change was needed. Records refreshed." });
      }
    } catch {
      setRefreshRequired(true);
      setFeedback({ error: true, message: result ? "Request completed, but records could not be refreshed. Refresh before issuing another stage." : "Unable to refresh current records. Refresh before making another issuance decision." });
    } finally {
      issuingRef.current = false;
      setIssuing(false);
    }
  }

  async function retryRefresh() {
    if (issuingRef.current) return;
    issuingRef.current = true;
    setIssuing(true);
    try {
      await refreshMonitoring();
      setFeedback({ message: "Records refreshed. Review the current stage before issuing." });
    } catch {
      setFeedback({ error: true, message: "Records could not be refreshed. Issuance remains unavailable." });
    } finally {
      issuingRef.current = false;
      setIssuing(false);
    }
  }

  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [alertFilter, setAlertFilter] = useState("all");

  const rows = useMemo(() => {
    return establishments.map((establishment) => {
      const relatedInspections = inspections
        .filter((inspection) => inspection.establishment === establishment.id)
        .sort(
          (a, b) =>
            new Date(b.inspection_date || 0) - new Date(a.inspection_date || 0)
        );

      const latestInspection = relatedInspections[0] || null;

      return {
        ...establishment,
        lastInspection: latestInspection?.inspection_date || "",
      };
    });
  }, [establishments, inspections]);

  const filteredRows = useMemo(() => {
    const keyword = searchTerm.toLowerCase().trim();

    return rows.filter((row) => {
      const searchText = [
        row.business_name,
        row.owner_name,
        row.business_type_name,
        row.permit_size_label,
        row.permit_number,
        row.barangay,
        row.permit_status_label,
        complianceLabel(row.compliance_status, row.compliance_status_label),
      ]
        .join(" ")
        .toLowerCase();

      const matchesSearch = searchText.includes(keyword);
      const matchesStatus =
        statusFilter === "all" || row.permit_status === statusFilter;

      return matchesSearch && matchesStatus;
    });
  }, [rows, searchTerm, statusFilter]);

  const summary = permitData?.summary || {
    active: rows.filter((row) => row.permit_status === "active").length,
    renewalDue: rows.filter((row) => row.permit_status === "renewal_due").length,
    conditional: rows.filter((row) => row.permit_status === "conditional").length,
    suspended: rows.filter((row) => row.permit_status === "suspended").length,
    noPermit: rows.filter((row) => row.permit_status === "no_permit").length,
  };

  const allAlertRows = useMemo(() => {
    return rows
      .filter(
        (row) =>
          row.permit_status === "suspended" ||
          row.permit_status === "no_permit" ||
          row.permit_status === "conditional" ||
          row.permit_status === "renewal_due"
      )
      .sort((a, b) => {
        const rankA = SEVERITY_CONFIG[a.permit_status]?.rank ?? 99;
        const rankB = SEVERITY_CONFIG[b.permit_status]?.rank ?? 99;
        return rankA - rankB;
      });
  }, [rows]);

  const filteredAlertRows = useMemo(() => {
    if (alertFilter === "all") return allAlertRows;
    return allAlertRows.filter((r) => r.permit_status === alertFilter);
  }, [allAlertRows, alertFilter]);

  if (loading) {
    return <div className="permit-page">Loading permit records...</div>;
  }

  return (
    <div className="permit-page">
      <div className="permit-header">
        <h1>Sanitary Permit Monitoring</h1>
        <p>Track and manage sanitary permits for all registered establishments</p>
      </div>

      {error ? <p className="sanitation-error-text">{error}</p> : null}
      {feedback ? <p role={feedback.error ? "alert" : "status"}>{feedback.message}</p> : null}
      {refreshRequired ? <button type="button" disabled={issuing} onClick={retryRefresh}>Refresh monitoring records</button> : null}

      <div className="permit-stat-grid">
        <PermitStat
          title="Active Permits"
          value={summary.active || 0}
          icon={<FiCheckCircle />}
          color="green"
        />
        <PermitStat
          title="Renewal Due"
          value={summary.renewalDue || 0}
          icon={<FiClock />}
          color="yellow"
        />
        <PermitStat
          title="Conditional"
          value={summary.conditional || 0}
          icon={<FiAlertCircle />}
          color="orange"
        />
        <PermitStat
          title="Suspended"
          value={summary.suspended || 0}
          icon={<FiAlertOctagon />}
          color="red"
        />
        <PermitStat
          title="No Permit"
          value={summary.noPermit || 0}
          icon={<FiAlertTriangle />}
          color="rose"
        />
      </div>

      <div className="permit-alert-section">
        <div className="permit-alert-section-header">
          <div>
            <h2>Permit Warnings & Action Alerts</h2>
            <p>
              Categorized by severity: serious cases (Suspended &amp; No Permit) to moderate warnings (Conditional &amp; Renewal)
            </p>
          </div>

          <div className="permit-alert-filter-bar">
            <button
              type="button"
              className={`permit-alert-filter-btn ${
                alertFilter === "all" ? "active" : ""
              }`}
              onClick={() => setAlertFilter("all")}
            >
              All Warnings ({allAlertRows.length})
            </button>
            <button
              type="button"
              className={`permit-alert-filter-btn filter--critical ${
                alertFilter === "suspended" ? "active" : ""
              }`}
              onClick={() => setAlertFilter("suspended")}
            >
              🔴 Suspended ({summary.suspended || 0})
            </button>
            <button
              type="button"
              className={`permit-alert-filter-btn filter--high ${
                alertFilter === "no_permit" ? "active" : ""
              }`}
              onClick={() => setAlertFilter("no_permit")}
            >
              🟣 No Permit ({summary.noPermit || 0})
            </button>
            <button
              type="button"
              className={`permit-alert-filter-btn filter--medium ${
                alertFilter === "conditional" ? "active" : ""
              }`}
              onClick={() => setAlertFilter("conditional")}
            >
              🟠 Conditional ({summary.conditional || 0})
            </button>
            <button
              type="button"
              className={`permit-alert-filter-btn filter--low ${
                alertFilter === "renewal_due" ? "active" : ""
              }`}
              onClick={() => setAlertFilter("renewal_due")}
            >
              🟡 Renewal Due ({summary.renewalDue || 0})
            </button>
          </div>
        </div>

        <div className="permit-alert-grid">
          {filteredAlertRows.length ? (
            filteredAlertRows.slice(0, 6).map((row) => (
              <PermitAlert
                key={row.id}
                establishment={row}
                onClick={() =>
                  navigate(
                    "/sanitation/establishments?search=" +
                      encodeURIComponent(row.business_name)
                  )
                }
              />
            ))
          ) : (
            <div className="permit-alert-card permit-alert-good">
              <FiCheckCircle />
              <div>
                <h3>No warnings found</h3>
                <p>
                  All monitored establishments in this category are in good compliance standing.
                </p>
                <strong>Good standing</strong>
              </div>
            </div>
          )}
        </div>
      </div>

      <section className="permit-table-card">
        <div className="permit-table-top">
          <div>
            <h2>Permit Status and Enforcement Stages</h2>
            <p>Inspection findings and permit standing are shown separately from manually issued enforcement stages.</p>
          </div>

          <div className="permit-tools">
            <div className="permit-search">
              <FiSearch />
              <input
                type="text"
                placeholder="Search by name, owner, type..."
                value={searchTerm}
                onChange={(event) => setSearchTerm(event.target.value)}
              />
            </div>

            <select
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              {permitStatusOptions.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="permit-table-wrap">
          <table>
            <thead>
              <tr>
                <th>Business</th>
                <th>Type / Size</th>
                <th>Last Inspection</th>
                <th>Permit Status</th>
                <th>Compliance</th>
                <th>Enforcement Stage</th>
              </tr>
            </thead>

            <tbody>
              {filteredRows.length ? (
                filteredRows.map((row) => (
                  <tr key={row.id} onClick={() => navigate("/sanitation/establishments?search=" + encodeURIComponent(row.business_name))} style={{ cursor: "pointer" }}>
                    <td>
                      <strong>{row.business_name}</strong>
                      <small>{row.owner_name}</small>
                    </td>

                    <td>
                      {row.business_type_name} | {row.permit_size_label}
                    </td>

                    <td>{formatDate(row.lastInspection) || "No inspection"}</td>

                    <td>
                      <span
                        className={`permit-status ${permitClass(
                          row.permit_status_label
                        )}`}
                      >
                        {row.permit_status_label}
                      </span>
                    </td>

                    <td>
                      <span
                        className={`permit-compliance ${complianceClass(
                          complianceLabel(row.compliance_status, row.compliance_status_label)
                        )}`}
                      >
                        {complianceLabel(row.compliance_status, row.compliance_status_label)}
                      </span>
                    </td>
                    <td>
                      <span className={`enforcement-stage enforcement-stage--${enforcementConfig(row).color}`}>
                        {enforcementConfig(row).label}
                      </span>
                      {canIssue && enforcementConfig(row).next ? (
                        <div className="enforcement-action">
                          <small>Next: {enforcementStages[enforcementConfig(row).next].label}</small>
                          <div className="enforcement-buttons">
                            <button type="button" disabled={issuing || refreshRequired}
                              className={`enforcement-issue${enforcementConfig(row).next === "suspension" ? " is-suspension" : ""}`}
                              aria-label={`Issue ${enforcementStages[enforcementConfig(row).next].label} for ${row.business_name}`}
                              onClick={(event) => { event.stopPropagation(); issueStage(row); }}>
                              Issue {enforcementStages[enforcementConfig(row).next].label}
                            </button>
                            {CLOSABLE_STAGES.includes(row.enforcement_stage) ? (
                              <button type="button" disabled={issuing || refreshRequired}
                                className={`enforcement-complied${row.compliance_status === "good_standing" ? "" : " is-muted"}`}
                                aria-label={`Mark as complied for ${row.business_name}`}
                                aria-describedby={row.compliance_status === "good_standing" ? undefined : `complied-reason-${row.id}`}
                                onClick={(event) => { event.stopPropagation(); openComplied(row); }}>
                                <FiCheck aria-hidden="true" /> Mark as complied
                              </button>
                            ) : null}
                          </div>
                          {CLOSABLE_STAGES.includes(row.enforcement_stage) && row.compliance_status !== "good_standing" ? (
                            <small id={`complied-reason-${row.id}`}>{REINSPECTION_NEEDED}</small>
                          ) : null}
                        </div>
                      ) : null}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="6" className="permit-empty">
                    No permit records found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {complying ? (
        <MarkCompliedDialog
          name={complying.row.business_name}
          stageLabel={enforcementConfig(complying.row).label}
          complianceText={complianceLabel(complying.row.compliance_status, complying.row.compliance_status_label)}
          eligible={complying.row.compliance_status === "good_standing"}
          busy={issuing}
          error={complying.error}
          conflict={complying.conflict}
          onCancel={() => setComplying(null)}
          onConfirm={markComplied}
        />
      ) : null}
    </div>
  );
}

function PermitStat({ title, value, icon, color }) {
  return (
    <div className="permit-stat-card">
      <div>
        <p>{title}</p>
        <h2>{value}</h2>
      </div>

      <div className={`permit-stat-icon ${color}`}>{icon}</div>
    </div>
  );
}

function PermitAlert({ establishment, onClick }) {
  const statusKey = establishment.permit_status || "conditional";
  const config = SEVERITY_CONFIG[statusKey] || SEVERITY_CONFIG.conditional;

  return (
    <div
      className={`permit-alert-card permit-alert--${config.level}`}
      onClick={onClick}
      style={{ cursor: onClick ? "pointer" : "default" }}
      title="Click to view establishment record"
    >
      <div className={`permit-alert-icon permit-alert-icon--${config.level}`}>
        {config.level === "critical" && <FiAlertOctagon />}
        {config.level === "high" && <FiAlertTriangle />}
        {config.level === "medium" && <FiAlertCircle />}
        {config.level === "low" && <FiClock />}
      </div>

      <div className="permit-alert-content">
        <div className="permit-alert-header">
          <h3>{establishment.business_name}</h3>
          <span className={`permit-severity-tag tag--${config.level}`}>
            {config.badgeLabel}
          </span>
        </div>

        <p className="permit-alert-meta">
          {establishment.permit_number ? (
            <span>Permit #: <strong>{establishment.permit_number}</strong> • </span>
          ) : null}
          <span>{establishment.business_type_name || "Commercial"}</span>
          <span> | {establishment.permit_size_label || establishment.permit_size || "SP"}</span>
          <span> | Brgy. {establishment.barangay}</span>
        </p>

        <div className="permit-alert-footer">
          <span className={`permit-status-badge badge--${config.level}`}>
            ● {establishment.permit_status_label || establishment.permit_status}
          </span>
          <span className="permit-alert-desc-note">{config.desc}</span>
        </div>
      </div>
    </div>
  );
}

function permitClass(status = "") {
  return status
    .toLowerCase()
    .replaceAll(" ", "-")
    .replace(/[()]/g, "");
}

function complianceClass(status = "") {
  return status.toLowerCase().replaceAll(" ", "-").replaceAll("_", "-").replace("non-compliant", "violation");
}

function formatDate(value) {
  if (!value) return "";

  return new Date(value).toLocaleDateString("en-US", {
    month: "short",
    day: "2-digit",
    year: "numeric",
  });
}

export default PermitMonitoring;
