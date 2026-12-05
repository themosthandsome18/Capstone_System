import { currentEstablishments } from "../utils/establishmentArchive";
import { useEffect, useId, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  FiBell,
  FiCalendar,
  FiCamera,
  FiChevronLeft,
  FiChevronRight,
  FiClipboard,
  FiClock,
  FiDownload,
  FiLock,
  FiMapPin,
  FiPrinter,
  FiSearch,
  FiX,
} from "react-icons/fi";
import { useAuth } from "../../auth/AuthContext";
import { datedCsvFilename, exportCsv } from "../../shared/csvExport";
import { useSanitationData } from "../context/SanitationDataContext";
import { fetchSanitationRequirementState } from "../services/sanitationApi";
import { basePayload, capturedCatalogueMatches, newestInspectionFirst, inspectionResultLabel } from "./inspectionWorkflow";
import { InspectionPhotoPicker, SavedInspectionPhoto } from "../components/InspectionPhoto";
import "./InspectionManagement.css";

const ROWS_PER_PAGE = 10;

const statusOptions = [
  { value: "good_standing", label: "Good Standing" },
  { value: "upcoming", label: "Upcoming" },
  { value: "for_completion", label: "For Completion" },
  { value: "violation", label: "Non-Compliant" },
];

function InspectionManagement() {
  const navigate = useNavigate();
  const {
    establishments: allEstablishments,
    inspections,
    businessTypes,
    loading,
    error,
    createInspection,
    updateInspection,
    refreshAfterInspectionSave,
  } = useSanitationData();
  // Archived establishments stay viewable in Establishment Records and reports, but are
  // left out of this page's current lists and counts (as the server does).
  const establishments = useMemo(() => currentEstablishments(allEstablishments), [allEstablishments]);

  const [view, setView] = useState("list");
  const [showForm, setShowForm] = useState(false);
  const [selectedEstablishment, setSelectedEstablishment] = useState(null);
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [dueFilter, setDueFilter] = useState("all");
  const [calendarMonth, setCalendarMonth] = useState(() =>
    getMonthStart(new Date())
  );
  const [page, setPage] = useState(1);
  const [historyEstablishment, setHistoryEstablishment] = useState(null);
  const [detailInspection, setDetailInspection] = useState(null);
  const [saveNotice, setSaveNotice] = useState("");
  const [formVersion, setFormVersion] = useState(0);
  // The read-only detail follows its record by ID across background refreshes
  // (a draft finalized elsewhere stops offering "Resume"). Open forms keep
  // their own captured establishment, draft and base.
  const shownDetailInspection = detailInspection
    ? inspections.find((item) => item.id === detailInspection.id) || detailInspection
    : null;

  const rows = useMemo(() => {
    return establishments.map((establishment) => {
      const relatedInspections = inspections
        .filter((inspection) => inspection.establishment === establishment.id)
        .sort(newestInspectionFirst);

      const latestInspection = relatedInspections.find(item => item.is_draft === false) || null;
      const latestDraft = relatedInspections.find(item => item.is_draft === true) || null;
      const nextDueDate = latestInspection?.next_due_date || "";
      const lastInspectionDate = latestInspection?.inspection_date || "";

      return {
        ...establishment,
        compliance_status_label: establishment.compliance_status === "violation" ? "Non-Compliant" : establishment.compliance_status_label,
        latestInspection,
        latestDraft,
        lastInspectionDate,
        nextDueDate,
        dueText: getDueText(nextDueDate),
      };
    });
  }, [establishments, inspections]);

  const filteredRows = useMemo(() => {
    const keyword = searchTerm.toLowerCase().trim();

    return rows.filter((row) => {
      const matchesSearch =
        row.business_name?.toLowerCase().includes(keyword) ||
        row.address?.toLowerCase().includes(keyword) ||
        row.barangay?.toLowerCase().includes(keyword) ||
        row.business_type_name?.toLowerCase().includes(keyword) ||
        row.compliance_status_label?.toLowerCase().includes(keyword);
      const matchesStatus =
        statusFilter === "all" || row.compliance_status === statusFilter;
      const matchesDue = matchesDueFilter(row.nextDueDate, dueFilter);

      return matchesSearch && matchesStatus && matchesDue;
    });
  }, [dueFilter, rows, searchTerm, statusFilter]);

  // Paging is presentation only: exports and the alert counts stay over the
  // full filtered set, never just the visible page.
  const pageCount = Math.max(1, Math.ceil(filteredRows.length / ROWS_PER_PAGE));
  const currentPage = Math.min(page, pageCount);
  const visibleRows = filteredRows.slice(
    (currentPage - 1) * ROWS_PER_PAGE,
    currentPage * ROWS_PER_PAGE
  );

  function changeFilter(setter) {
    return (value) => {
      setter(value);
      setPage(1);
    };
  }

  const dueWithinSevenDays = rows.filter((row) => {
    if (!row.nextDueDate) return false;

    const diff = getDayDifference(row.nextDueDate);
    return diff >= 0 && diff <= 7;
  }).length;

  const overdueCount = rows.filter((row) => {
    if (!row.nextDueDate) return false;
    return getDayDifference(row.nextDueDate) < 0;
  }).length;

  const calendarCells = useMemo(() => {
    return buildCalendarCells(rows, calendarMonth, inspections);
  }, [calendarMonth, rows, inspections]);

  function openForm(row) {
    setSaveNotice("");
    setSelectedEstablishment(row);
    setShowForm(true);
  }

  function moveCalendarMonth(offset) {
    setCalendarMonth((currentMonth) =>
      getMonthStart(
        new Date(currentMonth.getFullYear(), currentMonth.getMonth() + offset, 1)
      )
    );
  }

  function handleExport() {
    const headers = [
      "Establishment",
      "Business Type",
      "Barangay",
      "Address",
      "Inspection Frequency",
      "Last Inspection",
      "Next inspection",
      "Due Status",
      "Compliance Status",
      "Latest Inspector",
      "Latest Findings",
      "Latest Remarks",
    ];
    const exportRows = filteredRows.map((row) => [
      row.business_name,
      row.business_type_name,
      row.barangay,
      row.address,
      formatFrequency(row.inspection_frequency),
      row.lastInspectionDate,
      row.nextDueDate,
      row.dueText,
      row.compliance_status_label,
      row.latestInspection?.inspector_name || "",
      row.latestInspection?.findings || "",
      row.latestInspection?.remarks || "",
    ]);

    exportCsv(datedCsvFilename("sanitary-inspections"), headers, exportRows);
  }

  function printInspectionReport(row) {
    const inspection = row.latestInspection || {};
    const printedAt = new Intl.DateTimeFormat("en-PH", {
      year: "numeric",
      month: "long",
      day: "2-digit",
    }).format(new Date());
    const checklistRows = inspection.checklist_items?.length
      ? inspection.checklist_items
          .map(
            (item) => `
              <tr>
                <td>${escapeHtml(item.requirement_name)}</td>
                <td>${item.is_complied ? "Complied" : "Needs action"}</td>
                <td>${escapeHtml(item.notes || "")}</td>
              </tr>`
          )
          .join("")
      : `<tr><td colspan="3">No checklist items recorded.</td></tr>`;

    const printWindow = window.open("", "_blank", "width=720,height=820");

    if (!printWindow) {
      return;
    }

    printWindow.document.write(`
      <!doctype html>
      <html>
        <head>
          <title>Sanitary Inspection Report</title>
          <style>
            body { font-family: Arial, sans-serif; margin: 32px; color: #111827; }
            .office { text-align: center; border-bottom: 2px solid #0f6b3f; padding-bottom: 14px; margin-bottom: 22px; }
            .office h1 { margin: 6px 0 2px; font-size: 20px; text-transform: uppercase; }
            .office p { margin: 2px 0; font-size: 12px; }
            h2 { margin: 0 0 14px; font-size: 18px; }
            .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 18px; }
            .box { border: 1px solid #cbd5d1; padding: 10px; min-height: 48px; }
            .box span { display: block; font-size: 10px; font-weight: 700; text-transform: uppercase; color: #64748b; }
            .box strong { display: block; margin-top: 5px; font-size: 13px; }
            table { width: 100%; border-collapse: collapse; margin: 16px 0; }
            th, td { border: 1px solid #cbd5d1; padding: 9px 10px; font-size: 12px; vertical-align: top; }
            th { background: #edf7f1; text-align: left; }
            .narrative { border: 1px solid #cbd5d1; padding: 12px; margin-top: 12px; }
            .narrative h3 { margin: 0 0 6px; font-size: 13px; }
            .narrative p { margin: 0; font-size: 12px; line-height: 1.5; }
            .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 80px; margin-top: 58px; }
            .line { border-top: 1px solid #111827; text-align: center; padding-top: 7px; font-size: 12px; }
            @media print { body { margin: 24px; } }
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

          <h2>Sanitary Inspection Report</h2>

          <div class="grid">
            <div class="box"><span>Establishment</span><strong>${escapeHtml(
              row.business_name
            )}</strong></div>
            <div class="box"><span>Business Type</span><strong>${escapeHtml(
              row.business_type_name
            )}</strong></div>
            <div class="box"><span>Barangay</span><strong>${escapeHtml(
              row.barangay || "Not recorded"
            )}</strong></div>
            <div class="box"><span>Compliance Status</span><strong>${escapeHtml(
              row.compliance_status_label
            )}</strong></div>
            <div class="box"><span>Last Inspection</span><strong>${escapeHtml(
              formatDate(row.lastInspectionDate) || "No record"
            )}</strong></div>
            <div class="box"><span>Next inspection</span><strong>${escapeHtml(
              formatDate(row.nextDueDate) || "Not set"
            )}</strong></div>
            <div class="box"><span>Inspector</span><strong>${escapeHtml(
              inspection.inspector_name || "Not assigned"
            )}</strong></div>
            <div class="box"><span>Inspection Frequency</span><strong>${escapeHtml(
              formatFrequency(row.inspection_frequency)
            )}</strong></div>
          </div>

          <table>
            <thead>
              <tr>
                <th>Requirement</th>
                <th>Status</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>${checklistRows}</tbody>
          </table>

          <div class="narrative">
            <h3>Findings</h3>
            <p>${escapeHtml(inspection.findings || "No findings recorded.")}</p>
          </div>
          <div class="narrative">
            <h3>Remarks / Action Taken</h3>
            <p>${escapeHtml(inspection.remarks || "No remarks recorded.")}</p>
          </div>

          <div class="signatures">
            <div class="line">Prepared by</div>
            <div class="line">Municipal Health Officer / Sanitary Inspector</div>
          </div>
        </body>
      </html>
    `);
    printWindow.document.close();
    printWindow.focus();
    printWindow.print();
  }

  if (loading) {
    return <div className="inspection-page">Loading inspection records...</div>;
  }

  return (
    <div className="inspection-page">
      <div className="inspection-header sanitation-split-header">
        <div>
          <h1>Inspection Management</h1>
          <p>Track and manage sanitary inspections</p>
        </div>

        <button
          type="button"
          className="sanitation-export-btn"
          onClick={handleExport}
        >
          <FiDownload /> Export CSV
        </button>
      </div>

      {error ? <p className="sanitation-error-text">{error}</p> : null}
      {saveNotice ? <p role="status">{saveNotice}</p> : null}

      <div className="inspection-alert">
        <FiBell />
        <div>
          <h3>Inspection Alerts</h3>
          <p>
            <span>{dueWithinSevenDays}</span> establishment(s) due within 7 days
            {" | "}
            <strong>{overdueCount}</strong> overdue
          </p>
        </div>
      </div>

      <div className="inspection-view-row">
        <div className="inspection-view-toggle">
          <button
            type="button"
            className={view === "list" ? "active" : ""}
            onClick={() => setView("list")}
          >
            List View
          </button>

          <button
            type="button"
            className={view === "calendar" ? "active" : ""}
            onClick={() => setView("calendar")}
          >
            Calendar View
          </button>
        </div>

        {view === "list" && (
          <div className="inspection-legend">
            <span className="good">Good Standing</span>
            <span className="upcoming">Upcoming</span>
            <span className="completion">For Completion</span>
            <span className="violation">Non-Compliant</span>
          </div>
        )}
      </div>

      {view === "list" ? (
        <section className="inspection-table-card">
          <div className="inspection-table-tools">
            <div className="inspection-search">
              <FiSearch />
              <input
                type="text"
                placeholder="Search records..."
                value={searchTerm}
                onChange={(event) => changeFilter(setSearchTerm)(event.target.value)}
              />
            </div>

            <select
              value={statusFilter}
              onChange={(event) => changeFilter(setStatusFilter)(event.target.value)}
            >
              <option value="all">All Statuses</option>
              {statusOptions.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>

            <select
              value={dueFilter}
              onChange={(event) => changeFilter(setDueFilter)(event.target.value)}
            >
              <option value="all">All Due Dates</option>
              <option value="overdue">Overdue</option>
              <option value="today">Due Today</option>
              <option value="week">Due Within 7 Days</option>
              <option value="unscheduled">No Schedule</option>
            </select>
          </div>

          <div className="inspection-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Establishment</th>
                  <th>Type</th>
                  <th>Last Inspection</th>
                  <th>Next inspection</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {visibleRows.length ? (
                  visibleRows.map((row) => (
                    <tr key={row.id}>
                      <td>
                        <strong>{row.business_name}</strong>
                        <small>{row.barangay || row.address}</small>
                      </td>

                      <td>
                        {row.business_type_name} (
                        {formatFrequency(row.inspection_frequency)})
                      </td>

                      <td>{formatDate(row.lastInspectionDate) || "No record"}</td>

                      <td>
                        <strong>{formatDate(row.nextDueDate) || "Not set"}</strong>
                        <small
                          className={
                            row.dueText.includes("overdue") ? "overdue" : ""
                          }
                        >
                          {row.dueText}
                        </small>
                      </td>

                      <td>
                        <span
                          className={`inspection-status ${statusClass(
                            row.compliance_status_label
                          )}`}
                          data-label={row.compliance_status_label}
                        >
                          {row.compliance_status_label}
                        </span>
                      </td>

                      <td className="inspection-action-cell">
                        <div className="inspection-row-actions">
                          <button
                            type="button"
                            className="inspection-icon-action locate"
                            onClick={() =>
                              navigate("/sanitation/gis-map", {
                                state: { mode: "establishments", reportId: row.id },
                              })
                            }
                            aria-label={`Locate ${row.business_name} on GIS Map`}
                            title="Locate on GIS Map"
                            data-tooltip="Locate on GIS Map"
                          >
                            <FiMapPin />
                          </button>
                          <button
                            type="button"
                            className="inspection-icon-action print"
                            onClick={() => printInspectionReport(row)}
                            aria-label={`Print inspection report for ${row.business_name}`}
                            title="Print report"
                            data-tooltip="Print report"
                          >
                            <FiPrinter />
                          </button>
                          <button
                            type="button"
                            className="inspection-icon-action history"
                            onClick={() => setHistoryEstablishment(row)}
                            aria-label={`View inspection history for ${row.business_name}`}
                            title="Inspection history"
                            data-tooltip="Inspection history"
                          >
                            <FiClock />
                          </button>
                          <button
                            type="button"
                            className="inspection-icon-action conduct"
                            onClick={() => openForm(row)}
                            aria-label={`Conduct inspection for ${row.business_name}`}
                            title="Conduct inspection"
                            data-tooltip="Conduct inspection"
                          >
                            <FiClipboard />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan="6" className="inspection-empty">
                      No inspection records found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="inspection-pagination">
            <p>
              Showing {visibleRows.length} of {filteredRows.length} | Page{" "}
              {currentPage} of {pageCount}
            </p>

            <div>
              <button
                type="button"
                onClick={() => setPage(currentPage - 1)}
                disabled={currentPage <= 1}
                aria-label="Previous page"
              >
                <FiChevronLeft />
              </button>

              <button
                type="button"
                onClick={() => setPage(currentPage + 1)}
                disabled={currentPage >= pageCount}
                aria-label="Next page"
              >
                <FiChevronRight />
              </button>
            </div>
          </div>
        </section>
      ) : (
        <section className="inspection-calendar-card">
          <div className="inspection-calendar-header">
            <div>
              <h3>
                <FiCalendar />
                Inspection Calendar
              </h3>
              <p>Review completed inspections and upcoming due dates.</p>
            </div>

            <div className="inspection-calendar-actions">
              <button
                type="button"
                onClick={() => moveCalendarMonth(-1)}
                aria-label="Previous month"
              >
                <FiChevronLeft />
              </button>
              <strong>{formatMonthTitle(calendarMonth)}</strong>
              <button
                type="button"
                onClick={() => moveCalendarMonth(1)}
                aria-label="Next month"
              >
                <FiChevronRight />
              </button>
            </div>
          </div>

          <div className="inspection-calendar-key">
            <span className="good">Upcoming Due</span>
            <span className="violation">Overdue</span>
            <span className="completed">Inspected</span>
          </div>

          <div className="calendar-weekdays">
            {["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"].map((day) => (
              <span key={day}>{day}</span>
            ))}
          </div>

          <div className="inspection-calendar-grid">
            {calendarCells.map((cell) => (
              <div
                key={cell.date}
                className={`calendar-cell ${cell.isCurrentMonth ? "" : "muted"} ${
                  cell.isToday ? "today" : ""
                }`}
              >
                <span>{cell.day}</span>

                <div className="inspection-calendar-events">
                  {cell.events.map((event) => (
                    <button
                      type="button"
                      key={event.key}
                      className={`calendar-event ${event.status}`}
                      onClick={() => openForm(event.row)}
                      title={`${event.typeLabel}: ${event.title}`}
                    >
                      <small>{event.typeLabel}</small>
                      <strong>{event.title}</strong>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {historyEstablishment ? (
        <InspectionHistoryModal
          establishment={historyEstablishment}
          inspections={inspections}
          onSelect={setDetailInspection}
          onClose={() => setHistoryEstablishment(null)}
        />
      ) : null}

      {shownDetailInspection ? (
        <InspectionDetailModal
          inspection={shownDetailInspection}
          onClose={() => setDetailInspection(null)}
          onResume={() => {
            const row = rows.find(item => item.id === shownDetailInspection.establishment);
            setDetailInspection(null);
            setHistoryEstablishment(null);
            if (row) openForm({ ...row, latestDraft: shownDetailInspection });
          }}
        />
      ) : null}

      {showForm && selectedEstablishment ? (
        <InspectionFormModal
          key={formVersion}
          establishment={selectedEstablishment}
          businessTypes={businessTypes}
          createInspection={createInspection}
          updateInspection={updateInspection}
          refreshAfterInspectionSave={refreshAfterInspectionSave}
          onSaved={setSaveNotice}
          onNew={() => { setSelectedEstablishment(current => ({ ...current, latestDraft: null })); setFormVersion(value => value + 1); }}
          onClose={() => setShowForm(false)}
        />
      ) : null}
    </div>
  );
}

// Any of the three note types: General Findings, Follow-up Instructions (stored as
// remarks) or a requirement's note. Whitespace-only text still counts as written.
function hasInspectionNotes(inspection) {
  return Boolean(inspection.findings || inspection.remarks ||
    (inspection.checklist_items || []).some((item) => item.notes));
}

function InspectionHistoryModal({
  establishment,
  inspections,
  onSelect,
  onClose,
}) {
  // Every inspection recorded for this establishment, newest first. Drafts are
  // included but labelled, since they are part of the record of work done.
  const history = inspections
    .filter((item) => item.establishment === establishment.id)
    .sort(newestInspectionFirst);

  return (
    <div className="inspection-modal-backdrop">
      <div className="inspection-history-modal">
        <button type="button" className="inspection-close-btn" onClick={onClose}>
          <FiX />
        </button>

        <div className="inspection-form-title">
          <h2>
            Inspection History : <strong>{establishment.business_name}</strong>
          </h2>
          <p>{history.length} recorded</p>
        </div>

        {history.length ? (
          <div className="inspection-history-list">
            {history.map((item) => (
              <button
                type="button"
                key={item.id}
                className="inspection-history-row"
                onClick={() => onSelect(item)}
              >
                <span className="inspection-history-date">
                  {item.inspection_date}
                </span>
                <span>{item.inspector_name || "Not recorded"}</span>
                <span>
                  {item.is_draft ? "Provisional result (draft)" : inspectionResultLabel(item)}
                </span>
                <span>{item.next_due_date || "Not set"}</span>
                {/* One fixed-width cell for the badges, so every row's columns line up. */}
                <span className="inspection-history-badges">
                  {item.is_draft ? (
                    <span className="inspection-history-draft">Draft</span>
                  ) : null}
                  {hasInspectionNotes(item) ? (
                    <span className="inspection-history-notes">Has notes</span>
                  ) : null}
                </span>
              </button>
            ))}
          </div>
        ) : (
          <p className="inspection-empty">No inspections recorded yet.</p>
        )}
      </div>
    </div>
  );
}

function InspectionDetailModal({ inspection, onClose, onResume }) {
  // Read only on purpose: a past inspection is a record of a visit, so this
  // view renders it without any control that could change it.
  const checklist = inspection.checklist_items || [];

  return (
    <div className="inspection-modal-backdrop">
      <div className="inspection-detail-modal">
        <button type="button" className="inspection-close-btn" onClick={onClose}>
          <FiX />
        </button>

        <div className="inspection-form-title">
          <h2>
            Inspection : <strong>{inspection.inspection_date}</strong>
            {inspection.is_draft ? (
              <span className="inspection-history-draft">Draft</span>
            ) : null}
          </h2>
          <p>{inspection.establishment_name}</p>
        </div>

        <dl className="inspection-detail-fields">
          <div>
            <dt>Inspector</dt>
            <dd>{inspection.inspector_name || "Not recorded"}</dd>
          </div>
          <div>
            <dt>{inspection.is_draft ? "Provisional result (draft)" : "Recorded automatic result"}</dt>
            <dd>
              {inspectionResultLabel(inspection)}
            </dd>
          </div>
          <div>
            <dt>Next inspection</dt>
            <dd>{inspection.next_due_date || "Not set"}</dd>
          </div>
          <div>
            <dt>General Findings</dt>
            <dd>{inspection.findings ? <span className="inspection-note-text">{inspection.findings}</span> : "No findings recorded."}</dd>
          </div>
          <div>
            <dt>Follow-up Instructions</dt>
            <dd>{inspection.remarks ? <span className="inspection-note-text">{inspection.remarks}</span> : "No follow-up instructions recorded."}</dd>
          </div>
        </dl>

        <h3>Requirements Checklist</h3>
        {inspection.is_draft ? <button type="button" onClick={onResume}>Resume this draft</button> : null}
        {checklist.length ? (
          <ul className="inspection-detail-checklist">
            {checklist.map((item, index) => (
              <li
                key={`${item.requirement_name}-${index}`}
                className="inspection-detail-check"
              >
                <strong>{item.requirement_name}</strong>
                <span>{item.is_complied ? "Complied" : "Not complied"}</span>
                {item.notes ? (
                  <small className="inspection-detail-note">
                    <b>Note</b>
                    <span className="inspection-note-text">{item.notes}</span>
                  </small>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="inspection-empty">No checklist items recorded.</p>
        )}

        <h3>Photo Documentation</h3>
        {inspection.photo_documentation
          ? <SavedInspectionPhoto value={inspection.photo_documentation} />
          : <p className="inspection-photo-note">No photo attached.</p>}
      </div>
    </div>
  );
}

function RequirementChecklistRow({ item, position, disabled, onCheck, onNoteChange }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const nameId = `${id}-requirement`;
  const noteId = `${id}-note`;
  const panelId = `${id}-panel`;
  const labelId = `${id}-label`;
  const hasNote = item.notes.length > 0;
  const action = expanded ? "Hide note" : hasNote ? "Edit note" : "Add note";

  return (
    <div className={`check-row ${item.is_complied ? "checked" : ""}`}>
      <div className="inspection-check-row-header">
        <label className="inspection-requirement-label">
          <input type="checkbox" checked={item.is_complied} onChange={onCheck} disabled={disabled} />
          <span id={nameId} className="inspection-requirement-name">{item.requirement_name}</span>
        </label>
        <div className="inspection-note-actions">
          {hasNote ? <span className="inspection-note-indicator">Has note</span> : null}
          <button type="button" className="inspection-note-toggle" disabled={disabled}
            aria-label={`${action} for ${item.requirement_name} (item ${position})`}
            aria-expanded={expanded} aria-controls={panelId}
            onClick={() => setExpanded(value => !value)}>{action}</button>
        </div>
      </div>
      <div id={panelId} className="inspection-note-panel" hidden={!expanded}>
        <label id={labelId} htmlFor={noteId}>Note</label>
        <textarea id={noteId} aria-labelledby={`${labelId} ${nameId}`}
          value={item.notes} disabled={disabled} onChange={event => onNoteChange(event.target.value)} />
      </div>
    </div>
  );
}

function ObservationNote({ label, value, disabled, onChange }) {
  const [expanded, setExpanded] = useState(false);
  const id = useId();
  const hasNote = value.length > 0;
  const action = expanded ? "Hide note" : hasNote ? "Edit note" : "Add note";

  return (
    <div className="inspection-observation-note">
      <div className="inspection-check-row-header">
        <span id={`${id}-label`} className="inspection-observation-label">{label}</span>
        <div className="inspection-note-actions">
          {hasNote ? <span className="inspection-note-indicator">Has note</span> : null}
          <button type="button" className="inspection-note-toggle" disabled={disabled}
            aria-label={`${action} for ${label}`} aria-expanded={expanded}
            aria-controls={`${id}-panel`} onClick={() => setExpanded(current => !current)}>{action}</button>
        </div>
      </div>
      <div id={`${id}-panel`} className="inspection-note-panel" hidden={!expanded}>
        <textarea aria-labelledby={`${id}-label`} value={value} disabled={disabled}
          onChange={event => onChange(event.target.value)} />
      </div>
    </div>
  );
}

function InspectionFormModal({
  establishment,
  businessTypes,
  createInspection,
  updateInspection,
  refreshAfterInspectionSave,
  onSaved,
  onNew,
  onClose,
}) {
  const selectedType = businessTypes.find(
    (type) => String(type.id) === String(establishment.business_type)
  );

  // Only the requirements configured for this business type and permit
  // coverage. An unconfigured type gets an empty checklist, never a
  // substituted generic list.
  const defaultRequirements = (selectedType?.requirements || []).filter(
    (requirement) => requirement.permit_size === establishment.permit_size
  );

  // Only an unfinished draft is reopened for editing. A finalized inspection
  // is a record of a visit that happened, so a second visit the same day
  // creates a new inspection instead of overwriting the first.
  const [draft, setDraft] = useState(establishment.latestDraft || null);
  const draftChecks = draft?.checklist_items || [];
  const savedNames = draftChecks.map((item) => item.requirement_name).sort();
  const catalogueNames = defaultRequirements.map((item) => item.requirement_name).sort();
  const draftChecklistDiffers = draft && (
    savedNames.length !== catalogueNames.length ||
    savedNames.some((name, index) => name !== catalogueNames[index])
  );

  const { user } = useAuth();
  // An inspection is a record of who carried it out, so it is attributed to
  // the signed-in account and never to a stand-in name.
  const defaultInspector = useMemo(() => {
    if (draft?.inspector_name) return draft.inspector_name;

    const fullName = [user?.first_name, user?.last_name]
      .filter(Boolean)
      .join(" ")
      .trim();

    return user?.display_name?.trim() || fullName || user?.username || "";
  }, [draft, user]);

  const inspectorName = defaultInspector;
  const [inspectionDate, setInspectionDate] = useState(draft?.inspection_date || getTodayDate());
  const [nextDueDate, setNextDueDate] = useState(
    draft?.next_due_date || getSuggestedNextDueDate(
      draft?.inspection_date || getTodayDate(),
      establishment.inspection_frequency || "monthly"
    )
  );
  // Chosen for a new inspection; it goes with the first save only.
  const [photo, setPhoto] = useState(null);
  const [findings, setFindings] = useState(draft?.findings || "");
  const [remarks, setRemarks] = useState(draft?.remarks || "");
  const observationsId = useId();
  const initialChecks = (() => {
    // The saved draft is its own evidence, including an intentionally empty
    // checklist. Never replace it with today's catalogue or merge same-name
    // observations: row IDs, exact names and per-item notes belong to that visit.
    if (draft) {
      return draftChecks.map((item) => ({
        ...(item.id == null ? {} : { id: item.id }),
        requirement_name: item.requirement_name,
        is_complied: item.is_complied,
        notes: item.notes ?? "",
      }));
    }

    return [];
  })();

  const [checks, setChecks] = useState(initialChecks);

  const [requirementState, setRequirementState] = useState(null);
  const [loadingRequirements, setLoadingRequirements] = useState(!draft);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const legacyDraft = draft && (!draft.expected_requirement_catalogue ||
    (draft.base_inspection_id == null && draft.base_inspection_known_empty !== true));

  useEffect(() => {
    if (draft) return;
    let active = true;
    setLoadingRequirements(true);
    setLoadError("");
    fetchSanitationRequirementState(establishment.id).then(state => {
      if (!active) return;
      if (state.establishment_id !== establishment.id || !Object.prototype.hasOwnProperty.call(state, "base_inspection_id") ||
          (state.base_inspection_id !== null && (!Number.isSafeInteger(state.base_inspection_id) || state.base_inspection_id < 1)) ||
          !Array.isArray(state.requirements) || typeof state.zero_requirements !== "boolean" ||
          state.zero_requirements !== (state.requirements.length === 0) || state.requirements.some(row =>
            !Number.isSafeInteger(row.requirement_id) || typeof row.name !== "string" || typeof row.is_complied !== "boolean")) {
        throw new Error("The requirement-state response is incomplete. Reload against the updated backend.");
      }
      setRequirementState(state);
      // `note` is the previous inspection's requirement note, when it may be carried forward.
      setChecks(state.requirements.map(row => ({ requirement_name: row.name, is_complied: row.is_complied,
        notes: typeof row.note === "string" ? row.note : "" })));
    }).catch(error => { if (active) setLoadError(error.message || "Unable to load requirements."); })
      .finally(() => { if (active) setLoadingRequirements(false); });
    return () => { active = false; };
  }, [draft, establishment.id, loadAttempt]);

  const completedCount = checks.filter((item) => item.is_complied).length;
  const totalCount = checks.length || 1;
  const percentage = Math.round((completedCount / totalCount) * 100);

  function handleCheck(index) {
    // This records observations only; the server calculates the result.
    setChecks(
      checks.map((item, itemIndex) =>
        itemIndex === index
          ? { ...item, is_complied: !item.is_complied }
          : item
      )
    );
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

    return requestError?.message || "Unable to submit inspection.";
  }

  async function handleSubmit(isDraft = false) {
    if (saving || loadingRequirements || loadError || conflict || (!draft && !requirementState)) return;
    if (!inspectorName.trim()) {
      setFormError("Inspector name is required.");
      return;
    }

    if (!inspectionDate) {
      setFormError("Inspection date is required.");
      return;
    }

    if (!isDraft && (checks.length === 0 || legacyDraft)) {
      setFormError("No requirements configured. Save a draft; finalization is unavailable.");
      return;
    }

    setSaving(true);
    setFormError("");
    // Set when the draft was created without its own reload because finalizing follows.
    let reloadOwed = false;

    try {
      const payload = {
        establishment: establishment.id,
        inspector_name: inspectorName.trim(),
        inspection_date: inspectionDate,
        next_due_date: nextDueDate || null,
        findings,
        remarks,
        is_draft: isDraft,
        checklist_items: checks,
        ...(draft ? basePayload(draft) : { base_inspection_id: requirementState.base_inspection_id }),
      };

      let saved = draft;
      let result;
      if (!saved) {
        // Capture the server catalogue before finalization. Never create a second
        // inspection if the second request fails: retain the returned draft IDs.
        // The notes were shown in this form, so a blank one was removed: the server must not refill it.
        saved = await createInspection({ ...payload, is_draft: true, notes_prefilled: true },
          photo ? { refresh: isDraft, photo } : { refresh: isDraft });
        reloadOwed = !isDraft;
        setDraft(saved);
        setChecks(saved.checklist_items);
        if (!capturedCatalogueMatches(saved, requirementState, establishment)) {
          setConflict(true);
          setFormError("The requirement catalogue changed while saving. Your draft evidence is retained. Record a new inspection after reviewing current requirements; this form will not rebase.");
          return;
        }
        result = saved;
      }
      if (draft || !isDraft) {
        result = await updateInspection(saved.id, { ...payload, ...basePayload(saved),
          checklist_items: saved === draft ? checks : saved.checklist_items });
        reloadOwed = false; // the finalize request refreshed the lists itself
      }

      onSaved(isDraft ? "Draft saved. Establishment compliance and sanitary permit are unchanged."
        : `Inspection finalized. Server result: ${inspectionResultLabel(result)}.`);

      onClose();
    } catch (requestError) {
      const code = requestError?.details?.code;
      if (requestError?.status === 409 && ["inspection_state_changed", "requirements_changed"].includes(code)) {
        setConflict(true);
        setFormError(`${code === "inspection_state_changed" ? "Another inspection was finalized" : "The requirement catalogue changed"}. Your entered checklist and notes are preserved in this open form. Saved evidence is retained. Copy unsaved notes before closing, then review current requirements and record a new inspection. This draft will not be silently rebased.`);
      } else setFormError(getErrorMessage(requestError));
    } finally {
      // The draft exists on the server even if finalizing failed: refresh quietly.
      if (reloadOwed) refreshAfterInspectionSave?.();
      setSaving(false);
    }
  }

  return (
    <div className="inspection-modal-backdrop">
      <div className="inspection-modal">
        <button type="button" aria-label="Close inspection form" disabled={saving} className="inspection-close-btn" onClick={onClose}>
          <FiX />
        </button>

        <div className="inspection-form-title">
          <h2>
            Inspection Form : <strong>{establishment.business_name}</strong>
          </h2>
          <p>
            {establishment.business_type_name} (
            {formatFrequency(establishment.inspection_frequency)}) |{" "}
            {establishment.barangay || establishment.address}
          </p>
          <p>{draft ? `Editing draft #${draft.id} — original provenance retained` : "New inspection — prefilled from current finalized compliance"}</p>
          {legacyDraft ? <p role="note">This legacy draft has unknown base or catalogue provenance. Its evidence can be saved, but finalization requires a separate new inspection with current requirements.</p> : null}
          {draft ? <p>To use current requirements, first copy any unsaved notes. The existing draft stays in history. <button type="button" disabled={saving} onClick={onNew}>Start a separate new inspection</button></p> : null}
        </div>

        <div className="inspection-form-grid">
          <label>
            <span>Sanitary Inspector (Auto-Assigned)</span>
            <div className="inspector-autostamp-box">
              <FiLock className="inspector-lock-icon" />
              <div className="inspector-name-badge">
                <strong>{inspectorName}</strong>
                <small>Signed-in account</small>
              </div>
            </div>
          </label>

          <label>
            <span>Date of Inspection</span>
            <div className="date-input">
              <input
                type="date"
                max={getTodayDate()}
                value={inspectionDate}
                disabled={saving}
                onChange={(event) => {
                  const value = event.target.value;
                  setInspectionDate(value);
                  setNextDueDate(
                    getSuggestedNextDueDate(
                      value,
                      establishment.inspection_frequency || "monthly"
                    )
                  );
                }}
              />
              <FiCalendar />
            </div>
          </label>
        </div>

        <div className="inspection-form-grid inspection-second-grid">
          <label>
            <span>Next inspection date</span>
            <input
              type="date"
              value={nextDueDate}
              disabled={saving}
              onChange={(event) => setNextDueDate(event.target.value)}
            />
          </label>

          <div><strong>Automatic inspection result</strong><p>The server calculates Good Standing, For Completion or Non-Compliant from the checklist. Draft results are provisional and do not change establishment compliance.</p>{draft?.status_after_inspection ? <p>Last saved draft result (provisional): {inspectionResultLabel(draft)}</p> : null}</div>
        </div>

        <div className="inspection-checklist-box">
          {loadingRequirements ? <p role="status">Loading current requirements...</p> : null}
          {loadError ? <div role="alert"><p>{loadError}</p><button type="button" onClick={() => setLoadAttempt(value => value + 1)}>Retry loading requirements</button></div> : null}
          <div className="inspection-checklist-title">
            <h3>Requirements Checklist</h3>
            <span>{percentage}% of this checklist checked</span>
          </div>

          {draftChecklistDiffers ? (
            <p className="inspection-warning">
              This draft retains its saved checklist, which differs from the current catalogue.
              No items have been added or removed.
            </p>
          ) : null}

          {checks.length ? (
            checks.map((item, index) => (
              <RequirementChecklistRow
                key={`${establishment.id}:${draft?.id ?? "new"}:${item.id != null
                  ? `saved-${item.id}` : requirementState?.requirements[index]?.requirement_id != null
                    ? `catalogue-${requirementState.requirements[index].requirement_id}` : `legacy-${index}`}`}
                item={item} position={index + 1} disabled={saving || loadingRequirements}
                onCheck={() => handleCheck(index)}
                onNoteChange={notes => setChecks(current => current.map((row, rowIndex) =>
                  rowIndex === index ? { ...row, notes } : row))}
              />
            ))
          ) : (
            <p className="inspection-empty">
              {draft
                ? "No checklist items were recorded in this saved draft."
                : "No requirements configured yet."}
            </p>
          )}
        </div>

        <section className="inspection-observations" aria-labelledby={observationsId}>
          <h3 id={observationsId}>Inspection Observations</h3>
          <ObservationNote label="General Findings" value={findings} disabled={saving} onChange={setFindings} />
          <ObservationNote label="Follow-up Instructions" value={remarks} disabled={saving} onChange={setRemarks} />
        </section>

        <div className="photo-upload-title">
          <FiCamera />
          <span>Photo Documentation (optional)</span>
        </div>

        {!draft ? (
          <InspectionPhotoPicker file={photo} onChange={setPhoto} disabled={saving} />
        ) : draft.photo_documentation ? (
          <SavedInspectionPhoto value={draft.photo_documentation} />
        ) : (
          <p className="inspection-photo-note">No photo was attached. A photo can only be added on the first save.</p>
        )}

        <p className="inspection-warning">
          Finalized inspections are historical records. Saving or finalizing never changes sanitary permits.
        </p>

        {formError ? <p role="alert" className="sanitation-error-text">{formError}</p> : null}

        <div className="inspection-form-actions">
          <button
            type="button"
            className="draft-btn"
            disabled={saving || loadingRequirements || !!loadError || conflict}
            onClick={() => handleSubmit(true)}
          >
            Save Draft
          </button>

          <button
            type="button"
            className="submit-inspection-btn"
            disabled={saving || loadingRequirements || !!loadError || conflict || checks.length === 0 || !!legacyDraft}
            onClick={() => handleSubmit(false)}
          >
            {saving ? "Submitting..." : "Submit Inspection"}
          </button>
        </div>
      </div>
    </div>
  );
}

function getTodayDate() {
  return toIsoDate(new Date());
}

// One shared rule, matching the backend and the mobile app. An unrecognised
// frequency suggests nothing rather than a silent monthly date, so a
// misconfigured business type is visible instead of quietly wrong.
const INSPECTION_FREQUENCY_MONTHS = {
  monthly: 1,
  quarterly: 3,
  annual: 12,
};

export function getSuggestedNextDueDate(dateValue, frequency) {
  const months = INSPECTION_FREQUENCY_MONTHS[frequency];

  if (!dateValue || months === undefined) return "";

  const date = parseLocalDate(dateValue);

  if (!date) return "";

  // Keep the day of the month, clamping when the target month is shorter.
  const day = date.getDate();
  date.setDate(1);
  date.setMonth(date.getMonth() + months);
  const lastDay = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
  date.setDate(Math.min(day, lastDay));

  return toIsoDate(date);
}

function getDayDifference(dateValue) {
  const today = new Date();
  const target = parseLocalDate(dateValue);

  if (!target) return 0;

  today.setHours(0, 0, 0, 0);
  target.setHours(0, 0, 0, 0);

  return Math.ceil((target - today) / (1000 * 60 * 60 * 24));
}

function getDueText(dateValue) {
  if (!dateValue) {
    return "No schedule";
  }

  const diff = getDayDifference(dateValue);

  if (diff < 0) {
    return `${Math.abs(diff)}d overdue`;
  }

  if (diff === 0) {
    return "Due today";
  }

  return `in ${diff}d`;
}

function matchesDueFilter(dateValue, filter) {
  if (filter === "all") {
    return true;
  }

  if (!dateValue) {
    return filter === "unscheduled";
  }

  const diff = getDayDifference(dateValue);

  if (filter === "overdue") {
    return diff < 0;
  }

  if (filter === "today") {
    return diff === 0;
  }

  if (filter === "week") {
    return diff >= 0 && diff <= 7;
  }

  return true;
}

function buildCalendarCells(rows, monthStart, inspections = []) {
  const todayIso = toIsoDate(new Date());
  const anchor = getMonthStart(monthStart || new Date());
  const firstVisibleDate = new Date(anchor);
  firstVisibleDate.setDate(anchor.getDate() - anchor.getDay());
  const daysInMonth = new Date(
    anchor.getFullYear(),
    anchor.getMonth() + 1,
    0
  ).getDate();
  const visibleCellCount = Math.ceil((anchor.getDay() + daysInMonth) / 7) * 7;
  const eventsByDate = buildCalendarEventMap(rows, inspections);
  const cells = [];

  for (let index = 0; index < visibleCellCount; index += 1) {
    const date = new Date(firstVisibleDate);
    date.setDate(firstVisibleDate.getDate() + index);

    const isoDate = toIsoDate(date);

    cells.push({
      date: isoDate,
      day: String(date.getDate()),
      isCurrentMonth: date.getMonth() === anchor.getMonth(),
      isToday: isoDate === todayIso,
      events: eventsByDate.get(isoDate) || [],
    });
  }

  return cells;
}

function buildCalendarEventMap(rows, inspections = []) {
  const eventsByDate = new Map();

  function addEvent(dateValue, event) {
    if (!dateValue) return;

    const events = eventsByDate.get(dateValue) || [];
    events.push(event);
    eventsByDate.set(dateValue, events);
  }

  rows.forEach((row) => {
    if (row.nextDueDate) {
      const diff = getDayDifference(row.nextDueDate);
      
      // Overdue is red, upcoming is green
      let statusClass = "good"; // Green
      let typeLabel = "Upcoming Due";

      if (diff < 0) {
        statusClass = "violation"; // Red
        typeLabel = "Overdue";
      }

      addEvent(row.nextDueDate, {
        key: `${row.id}-due-${row.nextDueDate}`,
        row,
        title: row.business_name,
        typeLabel: typeLabel,
        status: statusClass,
      });
    }
  });

  // Inspections that actually happened, on the day they happened. Drafts are
  // left out: an unfinished draft is not a completed inspection.
  const rowsById = new Map(rows.map((row) => [row.id, row]));

  inspections.forEach((inspection) => {
    if (inspection.is_draft || !inspection.inspection_date) return;

    const row = rowsById.get(inspection.establishment);

    if (!row) return;

    addEvent(inspection.inspection_date, {
      key: `${inspection.id}-inspected`,
      row,
      title: row.business_name,
      typeLabel: "Inspected",
      status: "completed",
    });
  });

  return eventsByDate;
}

function statusClass(status = "") {
  if (status === "Non-Compliant") return "violation";
  return status.toLowerCase().replaceAll(" ", "-");
}

function formatFrequency(value = "") {
  if (value === "monthly") return "Monthly";
  if (value === "quarterly") return "Quarterly";
  if (value === "annual") return "Annual";
  return value || "Not Set";
}

function formatDate(value) {
  if (!value) return "";

  const date = parseLocalDate(value);

  if (!date) return "";

  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "2-digit",
    year: "numeric",
  });
}

function formatMonthTitle(value) {
  return value.toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
  });
}

function getMonthStart(value) {
  return new Date(value.getFullYear(), value.getMonth(), 1);
}

function parseLocalDate(value) {
  if (!value) return null;

  const [year, month, day] = String(value).split("-").map(Number);

  if (!year || !month || !day) return null;

  return new Date(year, month - 1, day);
}

function toIsoDate(value) {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");

  return `${year}-${month}-${day}`;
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

export default InspectionManagement;
