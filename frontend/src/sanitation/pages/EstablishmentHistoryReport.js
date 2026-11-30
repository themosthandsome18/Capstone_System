import { useEffect, useId, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FiChevronLeft, FiChevronRight, FiFileText, FiPrinter, FiRefreshCw } from "react-icons/fi";
import { fetchSanitationEstablishments, fetchSanitationInspections, fetchSanitationRenewals } from "../services/sanitationApi";
import { buildEstablishmentReport, recordId, recordedDate, recordedText, recordedTimestamp, validateReportResponses } from "./establishmentReportData";
import { getStoredAuthToken } from "../../shared/apiClient";
import { ARCHIVED_READ_ONLY_MESSAGE, archivedLine, isArchived } from "../utils/establishmentArchive";
import "./EstablishmentHistoryReport.css";

const SCOPE_NOTE = "Recorded inspections and current renewal records, not a complete immutable compliance audit. Deleted records and earlier versions are not available here.";
const EMPTY = { establishments: [], inspections: [], renewals: [] };
function failureText(error) {
  return (typeof error?.details?.detail === "string" && error.details.detail) || error?.message || "Request failed.";
}
async function readSource(label, request) {
  try { return await request(); } catch (error) { throw new Error(`${label}: ${failureText(error)}`); }
}
const isoTime = (ms) => new Date(ms).toISOString();

// liveLists / registerBackgroundParticipant are supplied by the Reports page
// (Phase B2). Without them the report behaves exactly as a standalone loader.
export default function EstablishmentHistoryReport({ liveLists, registerBackgroundParticipant } = {}) {
  const [selectedId, setSelectedId] = useState("");
  const [inspectionSelection, setInspectionSelection] = useState({ establishmentId: "", id: "", notice: "" });
  const [reload, setReload] = useState(0);
  // listsAt / renewalsAt: when each part was retrieved; retrievedAt shows the older.
  const [state, setState] = useState({ status: "loading", data: EMPTY, error: "", retrievedAt: "",
    renewalResponse: null, listsAt: 0, renewalsAt: 0 });
  const [printSnapshot, setPrintSnapshot] = useState(null);
  const [printError, setPrintError] = useState("");
  const loadGeneration = useRef(0);
  const examinedLists = useRef({});
  const latest = useRef({ state, printSnapshot });
  latest.current = { state, printSnapshot };
  useEffect(() => {
    let current = true;
    const generation = ++loadGeneration.current;
    setState((previous) => ({ ...previous, status: "loading", error: "" }));
    Promise.all([
      readSource("Establishment records", fetchSanitationEstablishments),
      readSource("Inspection records", fetchSanitationInspections),
      readSource("Renewal records", () => fetchSanitationRenewals()),
    ]).then(([establishments, inspections, renewals]) => {
      const data = validateReportResponses(establishments, inspections, renewals);
      const now = Date.now();
      if (current && generation === loadGeneration.current) {
        setState({ status: "success", data, error: "", retrievedAt: isoTime(now), renewalResponse: renewals, listsAt: now, renewalsAt: now });
      }
    }).catch((error) => {
      if (current) setState((previous) => ({ ...previous, status: "error", error: failureText(error) }));
    });
    return () => { current = false; };
  }, [reload]);

  // Background lists: adopt only values that came from the same list
  // endpoints as this loader, newer than what is shown, passing the same
  // strict checks; never while a print snapshot is open (resumes on release).
  const liveEstablishments = liveLists?.establishments;
  const liveInspections = liveLists?.inspections;
  const getCoreListSource = liveLists?.getCoreListSource;
  useEffect(() => {
    if (!getCoreListSource || state.status !== "success" || printSnapshot) return;
    const sourceA = getCoreListSource("establishments");
    const sourceB = getCoreListSource("inspections");
    if (sourceA?.source !== "list" || sourceB?.source !== "list") return;
    const at = Math.min(sourceA.at, sourceB.at);
    if (!(at > state.listsAt)) return;
    // Each pair of list values is considered once.
    if (examinedLists.current.establishments === liveEstablishments &&
        examinedLists.current.inspections === liveInspections &&
        examinedLists.current.renewalResponse === state.renewalResponse) return;
    examinedLists.current = { establishments: liveEstablishments, inspections: liveInspections, renewalResponse: state.renewalResponse };
    let data;
    try {
      data = validateReportResponses(liveEstablishments, liveInspections, state.renewalResponse);
    } catch {
      return; // keep the last good report
    }
    setState((previous) => previous.status !== "success" || previous.listsAt >= at ? previous : {
      ...previous, data, listsAt: at, retrievedAt: isoTime(Math.min(at, previous.renewalsAt)),
    });
  }, [getCoreListSource, liveEstablishments, liveInspections, printSnapshot, state.listsAt, state.renewalResponse, state.status]);

  // Background renewals for the selected establishment, in the shared batch.
  useEffect(() => {
    if (!registerBackgroundParticipant || !selectedId) return undefined;
    let mounted = true;
    const participant = async ({ signal, isCurrent } = {}) => {
      const current = () => mounted && (!isCurrent || isCurrent());
      const { state: shown, printSnapshot: printing } = latest.current;
      if (!current()) return { status: "cancelled" };
      if (shown.status !== "success" || printing) return { status: "skipped" };
      const generation = loadGeneration.current;
      const token = getStoredAuthToken();
      const stillCurrent = () => current() && generation === loadGeneration.current && getStoredAuthToken() === token;
      try {
        const response = await fetchSanitationRenewals(signal ? { signal } : undefined);
        if (!stillCurrent()) return { status: "cancelled" };
        const now = Date.now();
        const latestShown = latest.current.state;
        const data = validateReportResponses(latestShown.data.establishments, latestShown.data.inspections, response);
        if (latest.current.printSnapshot || latestShown.status !== "success") return { status: "stale" };
        setState((previous) => previous.status !== "success" || generation !== loadGeneration.current ? previous : {
          ...previous, data, renewalResponse: response, renewalsAt: now, retrievedAt: isoTime(Math.min(previous.listsAt, now)),
        });
        return { status: "published" };
      } catch (error) {
        if (!stillCurrent()) return { status: "cancelled" };
        return { status: "failed", error };
      }
    };
    const unregister = registerBackgroundParticipant(participant);
    return () => { mounted = false; unregister(); };
  }, [registerBackgroundParticipant, selectedId]);

  const report = useMemo(() => state.status === "success" ? buildEstablishmentReport(state.data, selectedId) : null,
    [state, selectedId]);
  useEffect(() => {
    if (!report) return;
    setInspectionSelection((previous) => {
      const rows = report.navigationInspections;
      const newestId = recordId(rows[rows.length - 1]?.id);
      if (previous.establishmentId !== selectedId) return { establishmentId: selectedId, id: newestId, notice: "" };
      if (rows.some((row) => recordId(row.id) === previous.id)) return previous;
      return { establishmentId: selectedId, id: newestId,
        notice: previous.id ? "The selected inspection is no longer available. " +
          (newestId ? "The newest available inspection is now selected." : "No finalized inspections remain.") : "" };
    });
  }, [report, selectedId]);
  useEffect(() => {
    if (!printSnapshot) return undefined;
    const finish = () => setPrintSnapshot(null);
    window.addEventListener("afterprint", finish);
    try { window.print(); } catch (error) {
      setPrintError("The report could not be printed. Please try again."); finish();
    }
    return () => window.removeEventListener("afterprint", finish);
  }, [printSnapshot]);

  function refresh() { setPrintSnapshot(null); setPrintError(""); setReload((value) => value + 1); }
  function print() {
    if (state.status !== "success" || !report) return;
    setPrintError(""); setPrintSnapshot({ report, retrievedAt: state.retrievedAt });
  }
  return (
    <section className="establishment-history-report" aria-labelledby="establishment-history-heading">
      <div className="ehr-controls">
        <div><span className="ehr-eyebrow"><FiFileText aria-hidden="true" /> ESTABLISHMENT RECORD</span><h2 id="establishment-history-heading">Individual Establishment Report</h2><p>Recorded establishment details, inspection evidence and renewal records.</p></div>
        <div className="ehr-actions">
          <button type="button" onClick={refresh} disabled={state.status === "loading"}><FiRefreshCw aria-hidden="true" /> Reload report data</button>
          <button type="button" onClick={print} disabled={!report}><FiPrinter aria-hidden="true" /> Print selected establishment</button>
        </div>
      </div>
      <label className="ehr-selector">Select establishment
        <select value={selectedId} onChange={(event) => { setPrintSnapshot(null); setPrintError(""); setSelectedId(event.target.value); }}>
          <option value="">Select an establishment</option>
          {state.data.establishments.map((row) => <option key={recordId(row.id)} value={recordId(row.id)}>
            {recordedText(row.business_name)} — ID {recordId(row.id)} — {recordedText(row.barangay)}
          </option>)}
          {selectedId && !state.data.establishments.some((row) => recordId(row.id) === selectedId) &&
            <option value={selectedId}>Selected establishment ID {selectedId}</option>}
        </select>
      </label>
      {state.status === "loading" && <p role="status">Loading report records. Printing is unavailable until all report requests succeed.</p>}
      {state.status === "error" && <div role="alert"><p>{state.error}</p><p>Report data is unavailable. This does not mean there are no records.</p><button type="button" onClick={refresh}>Retry report data</button></div>}
      {printError && <p role="alert">{printError}</p>}
      {state.status === "success" && (!state.data.establishments.length ? <p role="status">No establishment records were returned.</p> :
        !selectedId ? <p role="status">Select an establishment to view its recorded information.</p> :
        !report ? <p role="status">The selected establishment is not in the loaded records. Select another establishment or reload.</p> :
        <ReportBody key={selectedId} report={report} retrievedAt={state.retrievedAt} selectedInspectionId={inspectionSelection.id}
          selectionNotice={inspectionSelection.notice} onSelectInspection={(id) => setInspectionSelection({ establishmentId: selectedId, id, notice: "" })} />)}
      {printSnapshot && createPortal(
        <div className="establishment-history-print" aria-label="Selected establishment print report">
          <h1>Individual Establishment Report</h1>
          <p>{SCOPE_NOTE}</p>
          <ReportBody {...printSnapshot} mode="print" />
        </div>, document.body)}
    </section>
  );
}
function Field({ label, children }) { return <div><dt>{label}</dt><dd>{children}</dd></div>; }
function ReportBody({ report, retrievedAt, selectedInspectionId, onSelectInspection, selectionNotice, mode = "screen" }) {
  const [activeTab, setActiveTab] = useState("Overview");
  const tabId = useId();
  const { establishment: row, inspections, renewals, drafts, unknownFinalization } = report;
  const navigation = report.navigationInspections;
  const foundIndex = navigation.findIndex((item) => recordId(item.id) === selectedInspectionId);
  const index = foundIndex >= 0 ? foundIndex : navigation.length - 1;
  const selected = navigation[index];
  const tabs = ["Overview", "Checklist", "Renewals"];
  function tabKeyDown(event) {
    const index = tabs.indexOf(activeTab);
    const next = { ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault(); setActiveTab(tabs[next]);
    event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next].focus();
  }
  return <div className="ehr-body">
    <header className="ehr-profile-header"><div><p className="ehr-eyebrow">Establishment ID {recordId(row.id)}</p>
      <h3>{recordedText(row.business_name)}</h3>
      <p>{recordedText(row.business_type_name)} &middot; {recordedText(row.barangay)}</p></div>
      <span className="ehr-record-tag">Recorded information</span></header>
    {isArchived(row) && <div className="ehr-archived-banner" role="note">
      <strong>{archivedLine(row)}</strong>
      <p>{ARCHIVED_READ_ONLY_MESSAGE} Its history below is complete.</p></div>}
    <p className="ehr-metadata">Data retrieved: {retrievedAt}</p>
    {mode === "screen" && <div className="ehr-screen-viewer">
      <div className="ehr-section-title"><h3>Inspection history</h3><span className="ehr-record-tag">{inspections.length} finalized &middot; {renewals.length} renewals</span></div>
      <p className="ehr-metadata">Excluded from this chronology: {drafts} draft record(s); {unknownFinalization} record(s) with no recorded finalization state.</p>
      {selectionNotice && <p role="status" aria-label="Inspection selection update" className="ehr-notice">{selectionNotice}</p>}
      <div className="ehr-screen-inspection">
        {selected && <nav className="ehr-inspection-nav" aria-label="Inspection history">
          <button type="button" aria-label="Older inspection" disabled={index <= 0}
            onClick={() => onSelectInspection(recordId(navigation[index - 1].id))}><FiChevronLeft aria-hidden="true" /> Older</button>
          <div aria-live="polite" aria-atomic="true"><strong>Inspection {index + 1} of {navigation.length}</strong>
            <span>{recordedDate(selected.inspection_date)} &middot; {index === navigation.length - 1 ? "Latest finalized inspection" : "Historical inspection"}</span></div>
          <button type="button" aria-label="Newer inspection" disabled={index >= navigation.length - 1}
            onClick={() => onSelectInspection(recordId(navigation[index + 1].id))}>Newer <FiChevronRight aria-hidden="true" /></button>
        </nav>}
        <div role="tablist" aria-label="Report sections" className="ehr-tabs">
          {tabs.map((tab) => <button key={tab} type="button" role="tab" id={`${tabId}-${tab}`} aria-controls={`${tabId}-panel`}
            aria-selected={activeTab === tab} tabIndex={activeTab === tab ? 0 : -1} onClick={() => setActiveTab(tab)} onKeyDown={tabKeyDown}>{tab}</button>)}
        </div>
        <div role="tabpanel" id={`${tabId}-panel`} aria-labelledby={`${tabId}-${activeTab}`} tabIndex={0} className="ehr-viewer-panel" key={activeTab}>
          {activeTab === "Overview" && <><ProfileSummary row={row} />{selected ? <InspectionRecord inspection={selected} section="overview" /> : <p>No finalized inspection records were returned for this establishment.</p>}</>}
          {activeTab === "Checklist" && (selected ? <InspectionRecord inspection={selected} section="checklist" /> : <p>No finalized inspection records were returned for this establishment.</p>)}
          {activeTab === "Renewals" && <RenewalRecords renewals={renewals} />}
        </div>
      </div>
      <p className="ehr-metadata ehr-viewer-help">Scroll within the selected section for complete recorded details. Printing includes all finalized inspections and renewals.</p>
      {inspections.some((item) => !item.inspection_date) && <p className="ehr-metadata">Undated records are retained; their chronology is not established.</p>}
    </div>}
    <div hidden={mode === "screen"} className={mode === "screen" ? "ehr-all-inspections-print" : "ehr-print-records"}>
      <ProfileSummary row={row} />
      <h3>Finalized inspection records ({inspections.length})</h3>
      <p className="ehr-metadata">Excluded from this chronology: {drafts} draft record(s); {unknownFinalization} record(s) with no recorded finalization state.</p>
      <p className="ehr-metadata">Ordered by recorded inspection date, earliest first. Same-date records use ID order; this does not establish their sequence within that day. Undated records appear last.</p>
      {inspections.map((inspection) => <InspectionRecord key={recordId(inspection.id)} inspection={inspection} />)}
      <RenewalRecords renewals={renewals} />
      <p className="ehr-metadata">{SCOPE_NOTE} Current permit information does not establish past permit validity. No scores or historical transitions are inferred.</p>
    </div>
  </div>;
}
function ProfileSummary({ row }) { return <div className="ehr-profile-grid"><section className="ehr-panel"><h4>Establishment profile</h4><dl className="ehr-fields">
      <Field label="Owner / manager">{recordedText(row.owner_name)}</Field>
      <Field label="Business type">{recordedText(row.business_type_name)}</Field>
      <Field label="Barangay">{recordedText(row.barangay)}</Field>
      <Field label="Address">{recordedText(row.address)}</Field>
      <Field label="Contact number">{recordedText(row.contact_number)}</Field>
    </dl></section><section className="ehr-panel"><h4>Permit summary</h4><p className="ehr-metadata">Permit standing is separate from inspection findings.</p><dl className="ehr-fields">
      <Field label="Permit on record">{row.has_permit === true ? "Yes (recorded)" : row.has_permit === false ? "No (recorded)" : "Not recorded"}</Field>
      <Field label="Permit number">{recordedText(row.permit_number)}</Field>
      <Field label="Permit class">{recordedText(row.permit_size_label || row.permit_size)}</Field>
      <Field label="Current recorded permit status">{recordedText(row.permit_status_label || row.permit_status)}</Field>
      <Field label="Recorded permit issue date">{recordedDate(row.permit_issued_date)}</Field>
      <Field label="Recorded permit expiry date">{recordedDate(row.permit_expiry_date)}</Field>
    </dl></section></div>; }
function RenewalRecords({ renewals }) { return <><h3>Current renewal records ({renewals.length})</h3>
    <p>Ordered by record creation timestamp, earliest first; ties use ID. Missing creation timestamps appear last. Stages are current recorded values, not a history of stage transitions. Dates are displayed as recorded; timestamps retain their supplied time zone.</p>
    {!renewals.length ? <p>No renewal records were returned for this establishment.</p> :
      <div className="ehr-table-scroll" tabIndex={0} role="region" aria-label="Renewal table"><table className="ehr-renewals"><thead><tr><th>Renewal</th><th>Current recorded stage</th><th>Actual recorded dates</th><th>Recorded remarks</th></tr></thead><tbody>
        {renewals.map((renewal) => <tr key={recordId(renewal.id)}>
          <td>ID {recordId(renewal.id)}<br />{recordedText(renewal.renewal_id)}<br />Permit: {recordedText(renewal.permit_number)}<br />{recordedText(renewal.permit_type)}</td>
          <td>{recordedText(renewal.stage_label || renewal.stage)}</td>
          <td>Record created: {recordedTimestamp(renewal.created_at)}<br />Last updated: {recordedTimestamp(renewal.updated_at)}<br />Expiry: {recordedDate(renewal.expiration_date)}<br />Recorded release date: {recordedDate(renewal.released_at)}</td>
          <td>{recordedText(renewal.remarks)}</td>
        </tr>)}
      </tbody></table></div>}</>; }

function InspectionRecord({ inspection, section = "all" }) {
  const tone = { good_standing: "good", for_completion: "pending", violation: "alert" }[inspection.status_after_inspection] || "neutral";
  return <article className="ehr-inspection" aria-label={`Inspection ${recordId(inspection.id)}`}>
      <div className="ehr-inspection-heading"><h4>Inspection ID {recordId(inspection.id)} — {recordedDate(inspection.inspection_date)}</h4><span className={`ehr-result ehr-result-${tone}`}>{recordedText(inspection.status_after_inspection_label || inspection.status_after_inspection)}</span></div>
      {section !== "checklist" && <><p className="ehr-metadata">Inspector names are stored text, not authenticated identities established by this report.</p><dl className="ehr-fields">
        <Field label="Recorded result">{recordedText(inspection.status_after_inspection_label || inspection.status_after_inspection)}</Field>
        <Field label="Inspector (recorded name)">{recordedText(inspection.inspector_name)}</Field>
        <Field label="Recorded next due date">{recordedDate(inspection.next_due_date)}</Field>
        <Field label="Findings">{recordedText(inspection.findings)}</Field>
        <Field label="Remarks">{recordedText(inspection.remarks)}</Field>
      </dl></>}
      {section !== "overview" && <><h5>Recorded checklist</h5>
      {!inspection.checklist_items?.length ? <p>No checklist entries were returned; compliance cannot be inferred.</p> :
        <div className="ehr-table-scroll" tabIndex={0} role="region" aria-label="Checklist table"><table><thead><tr><th>Requirement</th><th>Recorded finding</th><th>Notes</th></tr></thead><tbody>
          {inspection.checklist_items.map((item, index) => <tr key={item.id || index}>
            <td>{recordedText(item.requirement_name)}</td><td>{item.is_complied === true ? "Recorded complied" : item.is_complied === false ? "Recorded not complied" : "Not recorded"}</td><td>{recordedText(item.notes)}</td>
          </tr>)}
        </tbody></table></div>}</>}
    </article>;
}
