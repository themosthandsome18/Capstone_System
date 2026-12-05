import { currentEstablishments } from "../utils/establishmentArchive";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  FiAlertTriangle,
  FiCalendar,
  FiCheckCircle,
  FiEye,
  FiFileText,
  FiPackage,
  FiRefreshCw,
  FiSearch,
  FiSend,
  FiX,
} from "react-icons/fi";
import { useSanitationData } from "../context/SanitationDataContext";

function getNextStageLabel(currentStage) {
  if (currentStage === "payment_pending") return "Proceed to: Approved";
  if (currentStage === "lapsed") return "Proceed to: Application Filed";
  const idx = activeStageOptions.findIndex((s) => s.value === currentStage);
  if (idx >= 0 && idx < activeStageOptions.length - 1) {
    return `Proceed to: ${activeStageOptions[idx + 1].label}`;
  }
  return "Advance to Next Stage";
}

const stageOptions = [
  { value: "notice_sent", label: "Notice Sent" },
  { value: "application_filed", label: "Application Filed" },
  { value: "requirements_review", label: "Requirements Review" },
  { value: "inspection_scheduled", label: "Inspection Scheduled" },
  { value: "payment_pending", label: "Payment Pending (legacy workflow)" },
  { value: "approved", label: "Approved" },
  { value: "released", label: "Released" },
  { value: "lapsed", label: "Lapsed" },
];

// Historical/special states remain filterable but are not required active steps.
const activeStageOptions = stageOptions.filter(
  (item) => item.value !== "payment_pending" && item.value !== "lapsed"
);

function hasRecordedProgress(progress) {
  return typeof progress === "number" && Number.isFinite(progress) && progress >= 0 && progress <= 100;
}

function getStageLabel(stage, recordedLabel) {
  if (stage === "payment_pending") return "Payment Pending (legacy workflow)";
  return recordedLabel || stageOptions.find((item) => item.value === stage)?.label || stage || "Stage not recorded";
}

const isReleased = (row) => row.stage === "released";

/** The establishment holds one permit expiry, the sanitary one: none is recorded for a Health Permit. */
function currentPermitExpiry(row, establishments) {
  if (isHealthPermit(row.permit_type)) {
    return "Not recorded for Health Permits";
  }
  const establishment = establishments.find((item) => String(item.id) === String(row.establishment));
  return formatRecordedDate(establishment?.permit_expiry_date);
}

/** The checklist with these ticks applied, in order. */
function applyTicks(submitted, ticks) {
  return ticks.reduce((list, { requirement, ticked }) => {
    if (!ticked) return list.filter((item) => item !== requirement);
    return list.includes(requirement) ? list : [...list, requirement];
  }, submitted);
}

const isHealthPermit = (permitType) => String(permitType || "").trim().toLowerCase() === "health permit";

/** What filing may copy from the establishment: only values it records. They are the sanitary
 * permit's, so a Health Permit has none. */
function recordedPermit(establishment, permitType) {
  if (!establishment || isHealthPermit(permitType)) return { number: "", expiry: "" };
  return {
    number: String(establishment.permit_number || "").trim(),
    expiry: establishment.permit_expiry_date || "",
  };
}

const initialForm = {
  permit_number: "",
  expiry_date: "",
  establishment: "",
  permit_type: "Sanitary Permit",
  submitted_requirements: [],
  remarks: "",
  photo_documentation: "",
};

function PermitRenewal() {
  const {
    businessTypes,
    establishments: allEstablishments,
    renewalData,
    loading,
    error,
    refreshRenewalData,
    createRenewal,
    updateRenewal,
  } = useSanitationData();
  // Archived establishments stay viewable in Establishment Records and reports, but are
  // left out of this page's current lists and counts (as the server does).
  const establishments = useMemo(() => currentEstablishments(allEstablishments), [allEstablishments]);

  const rows = useMemo(() => renewalData?.rows || [], [renewalData]);
  const summary = renewalData?.summary || {};
  const stageCounts = renewalData?.stageCounts || [];
  const barangays = renewalData?.barangays || [];

  const [filters, setFilters] = useState({
    search: "",
    stage: "all",
    business_type_id: "all",
    barangay: "all",
  });
  const [isNewOpen, setIsNewOpen] = useState(false);
  // "open": every stage but Released (Lapsed included). "history": Released.
  const [view, setView] = useState("open");
  const [existing, setExisting] = useState(null);
  const [busyNote, setBusyNote] = useState("");
  const [detail, setDetail] = useState(null);
  const [form, setForm] = useState(initialForm);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [listStale, setListStale] = useState(false);
  const [tickError, setTickError] = useState(null);
  // Per renewal with unsaved ticks: what the server last confirmed, and the ticks still to send.
  const tickQueues = useRef(new Map());
  const [, setTickVersion] = useState(0);
  const filing = useRef(false);
  const stageActionFor = useRef(null);

  const formRequirementOptions = useMemo(
    () =>
      getEstablishmentRequirements(
        form.establishment,
        establishments,
        businessTypes
      ),
    [businessTypes, establishments, form.establishment]
  );

  const currentRows = useMemo(() => rows.filter((row) => !row.establishment_is_archived), [rows]);
  const historyCount = currentRows.filter(isReleased).length;
  const selected = establishments.find((item) => String(item.id) === String(form.establishment));
  const recorded = recordedPermit(selected, form.permit_type);
  const needsNumber = Boolean(selected) && !recorded.number;
  const needsExpiry = Boolean(selected) && !recorded.expiry;

  const openRenewalOf = (establishmentId) => currentRows.find((row) => !isReleased(row)
    && String(row.establishment) === String(establishmentId)
    && String(row.permit_type || "").trim().toLowerCase() === form.permit_type.toLowerCase());
  // Only those without a renewal in progress for this permit type; they return once it is released.
  const eligible = establishments.filter((item) => !openRenewalOf(item.id));
  const selectedOpen = selected ? openRenewalOf(selected.id) : null;
  const selectedName = selected?.business_name;
  const selectedOpenId = selectedOpen?.renewal_id;

  // A choice that is no longer offered is cleared, with the reason. Not while filing: the new
  // renewal reaches the list just before the form closes.
  useEffect(() => {
    if (!isNewOpen || saving || !selectedOpenId) return;
    setForm((current) => ({ ...current, establishment: "", submitted_requirements: [], permit_number: "", expiry_date: "" }));
    setBusyNote(`${selectedName} already has a renewal in progress (${selectedOpenId}). Open it from the Open list.`);
    setExisting(null);
    setFormError("");
  }, [isNewOpen, saving, selectedName, selectedOpenId]);

  useEffect(() => {
    if (!renewalData) {
      refreshRenewalData(filters);
    }
  }, [filters, refreshRenewalData, renewalData]);

  // The open details follow the list as the server's answers arrive.
  useEffect(() => {
    setDetail((current) => {
      const fresh = current && rows.find((row) => row.id === current.id);
      return fresh ? { ...current, ...fresh } : current;
    });
  }, [rows]);

  useEffect(() => {
    if (!notice) return undefined;
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);

  // Never fails the save it follows: it only says that the list may be behind.
  async function refreshListQuietly() {
    try {
      await refreshRenewalData({});
      setListStale(false);
    } catch {
      setListStale(true);
    }
  }

  const filteredRows = useMemo(() => {
    const keyword = filters.search.trim().toLowerCase();

    return rows.filter((row) => {
      // Renewals of an archived establishment are frozen; their history is in its report.
      if (row.establishment_is_archived) return false;
      const searchText = [
        row.renewal_id,
        row.permit_number,
        row.establishment_name,
        row.owner_name,
        row.business_type_name,
        row.barangay,
      ]
        .join(" ")
        .toLowerCase();

      return (
        isReleased(row) === (view === "history") &&
        searchText.includes(keyword) &&
        (filters.stage === "all" || row.stage === filters.stage) &&
        (filters.business_type_id === "all" ||
          String(row.establishment_business_type) === filters.business_type_id ||
          String(
            establishments.find((item) => item.id === row.establishment)?.business_type
          ) === filters.business_type_id) &&
        (filters.barangay === "all" || row.barangay === filters.barangay)
      );
    });
  }, [establishments, filters, rows, view]);

  function updateFilter(field, value) {
    // Picking a stage goes to the view that holds it.
    if (field === "stage" && value !== "all") setView(value === "released" ? "history" : "open");
    setFilters((current) => ({ ...current, [field]: value }));
  }

  function changeView(next) {
    setView(next);
    setFilters((current) => (current.stage === "all" || (current.stage === "released") === (next === "history")
      ? current : { ...current, stage: "all" }));
  }

  async function openExisting() {
    let row = rows.find((item) => item.id === existing.pk);
    if (!row) {
      const data = await refreshRenewalData({}).catch(() => null);
      row = data?.rows?.find((item) => item.id === existing.pk);
    }
    if (!row) {
      setFormError(`${existing.id} could not be loaded. Refresh the page and open it from the list.`);
      return;
    }
    setExisting(null);
    setFormError("");
    setIsNewOpen(false);
    changeView(isReleased(row) ? "history" : "open");
    setDetail(row);
  }

  function updateForm(field, value) {
    setForm((current) => {
      const next = { ...current, [field]: value };

      if (field === "establishment") {
        next.submitted_requirements = [];
      }
      // Typed permit details belong to one establishment and one permit type.
      if (field === "establishment" || field === "permit_type") {
        next.permit_number = "";
        next.expiry_date = "";
      }

      return next;
    });
    if (field === "establishment" || field === "permit_type") {
      setExisting(null);
      setFormError("");
      setBusyNote("");
    }
  }

  function toggleRequirement(requirement) {
    setForm((current) => {
      const exists = current.submitted_requirements.includes(requirement);
      return {
        ...current,
        submitted_requirements: exists
          ? current.submitted_requirements.filter((item) => item !== requirement)
          : [...current.submitted_requirements, requirement],
      };
    });
  }

  async function handleCreateRenewal(event) {
    event.preventDefault();
    if (filing.current) return;
    filing.current = true;
    setSaving(true);
    setFormError("");
    setExisting(null);

    try {
      const establishment = establishments.find(
        (item) => String(item.id) === String(form.establishment)
      );

      if (!establishment) {
        setFormError("Please select an establishment.");
        return;
      }

      // Nothing is made up: a value the establishment does not record has to be typed.
      const permitNumber = recorded.number || form.permit_number.trim();
      const expiryDate = recorded.expiry || form.expiry_date;
      if (!permitNumber || !expiryDate) {
        const missing = [!permitNumber && "permit number", !expiryDate && "permit expiry date"].filter(Boolean);
        setFormError(`Enter the ${missing.join(" and ")} shown on the permit.`);
        return;
      }

      const created = await createRenewal({
        establishment: Number(form.establishment),
        permit_number: permitNumber,
        permit_type: form.permit_type,
        expiration_date: expiryDate,
        stage: "application_filed",
        submitted_requirements: form.submitted_requirements,
        remarks: form.remarks,
        photo_documentation: form.photo_documentation,
      });

      setForm(initialForm);
      setIsNewOpen(false);
      changeView("open");
      setNotice(created?.renewal_id ? `Renewal ${created.renewal_id} filed.` : "Renewal filed.");
      refreshListQuietly();
    } catch (requestError) {
      setFormError(requestError.message || "Unable to file renewal.");
      const details = requestError.details;
      if (details?.code === "renewal_already_open") {
        setExisting({ pk: details.existing_renewal, id: details.existing_renewal_id });
      }
    } finally {
      filing.current = false;
      setSaving(false);
    }
  }

  // A stage change goes after this renewal's unsaved ticks, and not at all if one was refused.
  async function afterTicks(queue) {
    if (!(await queue.done)) throw new Error("A checklist change could not be saved, so the stage was not changed.");
  }

  async function handleAdvance(row) {
    setSaving(true);
    setActionError("");
    try {
      stageActionFor.current = row.id;
      const unsaved = tickQueues.current.get(row.id);
      if (unsaved) await afterTicks(unsaved);
      const updated = await updateRenewal(row.id, { action: "advance_stage" });
      if (updated) {
        setDetail((current) => (current && current.id === row.id ? { ...current, ...updated } : current));
      }
      if (updated?.stage === "released") setNotice(`Renewal ${row.renewal_id} released. It is now in History.`);
      await refreshListQuietly();
    } catch (requestError) {
      setActionError(requestError.message || "Unable to advance renewal.");
    } finally {
      stageActionFor.current = null;
      setSaving(false);
    }
  }

  async function handleRelease(row) {
    setSaving(true);
    setActionError("");
    try {
      stageActionFor.current = row.id;
      const unsaved = tickQueues.current.get(row.id);
      if (unsaved) await afterTicks(unsaved);
      const updated = await updateRenewal(row.id, { action: "mark_released" });
      if (updated) {
        setDetail((current) =>
          current && current.id === row.id
            ? { ...current, ...updated, stage: "released", stage_label: "Released" }
            : current
        );
      }
      setNotice(`Renewal ${row.renewal_id} released. It is now in History.`);
      await refreshListQuietly();
    } catch (requestError) {
      setActionError(requestError.message || "Unable to release renewal.");
    } finally {
      stageActionFor.current = null;
      setSaving(false);
    }
  }

  function handleToggleRequirementInDetail(row, requirement) {
    if (isReleased(row) || stageActionFor.current === row.id) return;
    let queue = tickQueues.current.get(row.id);
    const idle = !queue;
    if (idle) {
      queue = { confirmed: row.submitted_requirements || [], ticks: [] };
      tickQueues.current.set(row.id, queue);
    }
    const shown = applyTicks(queue.confirmed, queue.ticks).includes(requirement);
    queue.ticks.push({ requirement, ticked: !shown });
    setTickError(null);
    setTickVersion((version) => version + 1);
    if (idle) queue.done = saveTicks(row.id, queue);
  }

  // One save at a time per renewal, in click order. Each is built on what the server confirmed,
  // so a refused tick is simply left out of the ones after it.
  async function saveTicks(id, queue) {
    let allSaved = true;
    while (queue.ticks.length) {
      const tick = queue.ticks[0];
      const next = applyTicks(queue.confirmed, [tick]);
      try {
        const updated = await updateRenewal(id, { submitted_requirements: next });
        queue.confirmed = updated?.submitted_requirements || next;
        const record = { ...(updated || {}), submitted_requirements: queue.confirmed };
        setDetail((current) => (current && current.id === id ? { ...current, ...record } : current));
      } catch (requestError) {
        allSaved = false;
        setTickError({ id, message: `Couldn't save "${tick.requirement}", so it is back to its last saved state. ${requestError.message || ""}`.trim() });
      }
      queue.ticks.shift();
      setTickVersion((version) => version + 1);
    }
    tickQueues.current.delete(id);
    setTickVersion((version) => version + 1);
    refreshListQuietly();
    return allSaved;
  }

  if (loading) {
    return <div className="renewal-page">Loading renewal records...</div>;
  }

  return (
    <div className="renewal-page">
      <div className="renewal-header">
        <div>
          <h1>Sanitary Permit Renewal</h1>
          <p>Track permit renewals, review requirements, follow inspection stages, and release renewed permits.</p>
        </div>

        <button type="button" className="renewal-new-btn" onClick={() => { setNotice(""); setFormError(""); setExisting(null); setBusyNote(""); setIsNewOpen(true); }}>
          <FiRefreshCw />
          New Renewal
        </button>
      </div>

      {error ? <p className="sanitation-error-text">{error}</p> : null}
      {actionError && !detail ? <p role="alert" className="sanitation-error-text">{actionError}</p> : null}
      {tickError && !detail ? <p role="alert" className="sanitation-error-text">{tickError.message}</p> : null}
      {notice ? <p role="status" className="renewal-notice">{notice}</p> : null}
      {listStale && !detail ? <p className="renewal-quiet-note">Couldn't refresh the list.</p> : null}

      <div className="renewal-stat-grid">
        <RenewalStat label="Total Renewals" value={summary.totalRenewals || 0} icon={<FiFileText />} />
        <RenewalStat label="Due for Renewal" value={summary.dueForRenewal || 0} icon={<FiCalendar />} />
        <RenewalStat label="In Progress" value={summary.inProgress || 0} icon={<FiRefreshCw />} />
        <RenewalStat label="Expired" value={summary.expired || 0} icon={<FiAlertTriangle />} danger />
        <RenewalStat label="Released" value={summary.released || 0} icon={<FiCheckCircle />} />
      </div>

      <div className="renewal-filter-card">
        <div className="renewal-search">
          <FiSearch />
          <input
            value={filters.search}
            onChange={(event) => updateFilter("search", event.target.value)}
            placeholder="Search by ID, permit, establishment, owner"
          />
        </div>

        <select value={filters.stage} onChange={(event) => updateFilter("stage", event.target.value)}>
          <option value="all">All renewal stages</option>
          {stageOptions.map((item) => (
            <option key={item.value} value={item.value}>{item.label}</option>
          ))}
        </select>

        <select value={filters.business_type_id} onChange={(event) => updateFilter("business_type_id", event.target.value)}>
          <option value="all">All business types</option>
          {businessTypes.map((item) => (
            <option key={item.id} value={item.id}>{item.name}</option>
          ))}
        </select>

        <select value={filters.barangay} onChange={(event) => updateFilter("barangay", event.target.value)}>
          <option value="all">All barangays</option>
          {barangays.map((barangay) => (
            <option key={barangay} value={barangay}>{barangay}</option>
          ))}
        </select>

      </div>

      <section className="renewal-pipeline-card">
        <h2>Renewal Pipeline</h2>
        <div className="renewal-pipeline-grid">
          {stageCounts.map((item) => (
            <button
              type="button"
              key={item.stage}
              className={`renewal-stage-tile ${filters.stage === item.stage ? "active" : ""}`}
              onClick={() => updateFilter("stage", item.stage)}
            >
              <span>{getStageLabel(item.stage, item.label)}</span>
              <strong>{item.count}</strong>
              <small>applications</small>
            </button>
          ))}
        </div>
      </section>

      <div className="renewal-view-toggle" role="group" aria-label="Renewals shown">
        {[["open", "Open", currentRows.length - historyCount], ["history", "History", historyCount]].map(([key, label, count]) => (
          <button type="button" key={key} aria-pressed={view === key} className={view === key ? "active" : ""} onClick={() => changeView(key)}>
            {label} ({count})
          </button>
        ))}
      </div>

      <section className="renewal-table-card">
        <table>
          <thead>
            <tr>
              <th>Renewal ID</th>
              <th>Permit No.</th>
              <th>Establishment</th>
              <th>Business Type</th>
              <th>Barangay</th>
              <th>Permit expiry</th>
              <th>Days until expiry</th>
              <th>Stage</th>
              <th>Progress</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredRows.length ? (
              filteredRows.map((row) => (
                <tr key={row.id}>
                  <td>{row.renewal_id}</td>
                  <td>{row.permit_number}</td>
                  <td><strong>{row.establishment_name}</strong><small>{row.owner_name}</small></td>
                  <td>{row.business_type_name}</td>
                  <td>{row.barangay}</td>
                  {isReleased(row) ? (
                    <>
                      <td><small>Previous expiry </small>{formatDate(row.expiration_date)}</td>
                      <td>
                        Released on {formatRecordedDate(row.released_at)}
                        <small> Current permit valid until {currentPermitExpiry(row, establishments)}</small>
                      </td>
                    </>
                  ) : (
                    <>
                      <td>{formatDate(row.expiration_date)}</td>
                      <td className={getDaysLeft(row.expiration_date) < 0 ? "days-late" : ""}>{formatDaysLeft(row.expiration_date)}</td>
                    </>
                  )}
                  <td><span className={`renewal-stage-pill ${row.stage}`}>{getStageLabel(row.stage, row.stage_label)}</span></td>
                  <td>
                    <div className="renewal-progress">
                      {hasRecordedProgress(row.progress) ? <b style={{ width: `${row.progress}%` }} /> : null}
                    </div>
                    <small>{hasRecordedProgress(row.progress) ? `${row.progress}%` : "Not recorded"}</small>
                  </td>
                  <td>
                    <div className="renewal-actions">
                      <button type="button" onClick={() => { setActionError(""); setDetail(row); }} title="View Full Details" disabled={saving}><FiEye /></button>
                      {!isReleased(row) ? (
                        <>
                          <button type="button" onClick={() => handleAdvance(row)} title={getNextStageLabel(row.stage)} disabled={saving}><FiSend /></button>
                          <button type="button" onClick={() => handleRelease(row)} title="Mark as Released" disabled={saving}><FiPackage /></button>
                        </>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan="10" className="renewal-empty">No renewal records found.</td>
              </tr>
            )}
          </tbody>
        </table>
      </section>

      {isNewOpen ? (
        <div className="renewal-modal-backdrop">
          <form className="renewal-form-modal" onSubmit={handleCreateRenewal}>
            <div className="renewal-modal-title">
              <div>
                <h2>File New Renewal Application</h2>
                <p>Start a renewal for an existing sanitary permit.</p>
              </div>
              <button type="button" onClick={() => setIsNewOpen(false)} disabled={saving}><FiX /></button>
            </div>

            {establishments.length && !eligible.length ? (
              <p className="renewal-missing-note">All establishments already have a renewal in progress.</p>
            ) : (
              <label className="renewal-field full">
                <span>Establishment</span>
                <select value={form.establishment} onChange={(event) => updateForm("establishment", event.target.value)} required>
                  <option value="">Select establishment</option>
                  {eligible.map((item) => (
                    <option key={item.id} value={item.id}>{item.business_name}</option>
                  ))}
                </select>
              </label>
            )}
            {busyNote ? <p role="note" className="renewal-missing-note">{busyNote}</p> : null}

            <div className="renewal-form-grid">
              <label className="renewal-field">
                <span>Permit Type</span>
                <select value={form.permit_type} onChange={(event) => updateForm("permit_type", event.target.value)}>
                  <option>Sanitary Permit</option>
                  <option>Health Permit</option>
                </select>
              </label>
            </div>

            {needsNumber || needsExpiry ? (
              <>
                <p className="renewal-missing-note">
                  {isHealthPermit(form.permit_type)
                    ? "Establishment records hold only the sanitary permit. Enter the Health Permit's own number and expiry date."
                    : `This establishment has no ${needsNumber && needsExpiry ? "permit number and expiry date" : needsNumber ? "permit number" : "permit expiry date"} on record. Enter what the permit shows.`}
                </p>
                <div className="renewal-form-grid">
                  {needsNumber ? (
                    <label className="renewal-field">
                      <span>Permit number</span>
                      <input value={form.permit_number} maxLength={80} required onChange={(event) => updateForm("permit_number", event.target.value)} />
                    </label>
                  ) : null}
                  {needsExpiry ? (
                    <label className="renewal-field">
                      <span>Permit expiry date</span>
                      <input type="date" value={form.expiry_date} required onChange={(event) => updateForm("expiry_date", event.target.value)} />
                    </label>
                  ) : null}
                </div>
              </>
            ) : null}

            <div className="renewal-checklist">
              <span>Renewal Documents</span>
              <div>
                {formRequirementOptions.length ? (
                  formRequirementOptions.map((requirement) => (
                    <label key={requirement}>
                      <input
                        type="checkbox"
                        checked={form.submitted_requirements.includes(requirement)}
                        onChange={() => toggleRequirement(requirement)}
                      />
                      {requirement}
                    </label>
                  ))
                ) : (
                  <label>
                    {form.establishment
                      ? "No requirements configured yet."
                      : "Select an establishment to load requirements."}
                  </label>
                )}
              </div>
            </div>

            <label className="renewal-field full">
              <span>Remarks</span>
              <textarea value={form.remarks} onChange={(event) => updateForm("remarks", event.target.value)} placeholder="Notes about this renewal application..." />
            </label>

            <label className="renewal-upload">
              <span><FiFileText /> Photo Documentation (optional)</span>
              <input value={form.photo_documentation} onChange={(event) => updateForm("photo_documentation", event.target.value)} placeholder="Paste photo filename or reference" />
            </label>

            {formError ? <p role="alert" className="sanitation-error-text">{formError}</p> : null}
            {existing ? (
              <button type="button" className="renewal-open-existing" onClick={openExisting}>Open {existing.id}</button>
            ) : null}

            <div className="renewal-modal-actions">
              <button type="button" className="renewal-cancel" onClick={() => setIsNewOpen(false)} disabled={saving}>Cancel</button>
              <button type="submit" className="renewal-submit" disabled={saving}><FiSend /> {saving ? "Filing…" : "File Renewal"}</button>
            </div>
          </form>
        </div>
      ) : null}

      {detail ? (
        <RenewalDetailModal
          row={detail}
          establishments={establishments}
          businessTypes={businessTypes}
          onClose={() => setDetail(null)}
          onAdvance={() => handleAdvance(detail)}
          onRelease={() => handleRelease(detail)}
          onToggleRequirement={(r, req) => handleToggleRequirementInDetail(r, req)}
          saving={saving}
          actionError={actionError}
          ticks={tickQueues.current.get(detail.id)}
          tickError={tickError?.id === detail.id ? tickError.message : ""}
          listStale={listStale}
        />
      ) : null}
    </div>
  );
}

function RenewalStat({ label, value, icon, danger = false }) {
  return (
    <div className={`renewal-stat-card ${danger ? "danger" : ""}`}>
      <div>
        <p>{label}</p>
        <h2>{value}</h2>
      </div>
      {icon}
    </div>
  );
}

function RenewalDetailModal({
  row,
  establishments,
  businessTypes,
  onClose,
  onAdvance,
  onRelease,
  onToggleRequirement,
  saving,
  actionError,
  ticks,
  tickError,
  listStale,
}) {
  const released = isReleased(row);
  const daysLeft = getDaysLeft(row.expiration_date);
  const expiresToday = daysLeft === 0;
  const isOverdue = !released && (daysLeft < 0 || row.stage === "lapsed");
  const currentStageIndex = activeStageOptions.findIndex((item) => item.value === row.stage);

  // `confirmed` is what the server holds; `submitted` also shows the ticks still being saved.
  const confirmed = ticks ? ticks.confirmed : row.submitted_requirements || [];
  const submitted = ticks ? applyTicks(confirmed, ticks.ticks) : confirmed;
  const savingItems = new Set(ticks?.ticks.map((tick) => tick.requirement));
  const baseRequirements = getEstablishmentRequirements(
    row,
    establishments,
    businessTypes
  );

  // Union of baseRequirements and submitted (no requirement is ever omitted or mismatched)
  const allRequirements = Array.from(
    new Set([...baseRequirements, ...confirmed, ...submitted])
  );

  const compliedCount = allRequirements.filter((r) => confirmed.includes(r)).length;
  const progressPercent = allRequirements.length
    ? Math.round((compliedCount / allRequirements.length) * 100)
    : 100;

  return (
    <div className="renewal-modal-backdrop" onClick={onClose}>
      <div className="renewal-detail-modal" onClick={(e) => e.stopPropagation()}>
        <div className="renewal-detail-title">
          <div>
            <h2>{row.establishment_name}</h2>
            <p>
              {row.renewal_id} • Permit #{row.permit_number} • {row.business_type_name}
            </p>
          </div>
          <button type="button" onClick={onClose}>
            <FiX />
          </button>
        </div>

        {/* OVERDUE ALERT BANNER */}
        {isOverdue && (
          <div className="renewal-overdue-banner">
            <div className="renewal-overdue-info">
              <FiAlertTriangle />
              <div>
                <strong>Overdue Application Warning</strong>
                <p>
                  {expiresToday
                    ? `Permit expires today (${formatDate(row.expiration_date)}).`
                    : `Permit expired on ${formatDate(row.expiration_date)} (${Math.abs(daysLeft)} days overdue).`}
                </p>
              </div>
            </div>
          </div>
        )}

        {/* DETAILS INFO GRID */}
        <div className="renewal-detail-info">
          <Info label="Establishment" value={row.establishment_name} />
          <Info label="Owner" value={row.owner_name} />
          <Info label="Barangay" value={row.barangay} />
          <Info
            label="Business Type"
            value={`${row.business_type_name} (${row.permit_size_label || "SP"})`}
          />
          {released ? (
            <>
              <Info label="Previous expiry" value={formatDate(row.expiration_date)} />
              <Info label="Released on" value={formatRecordedDate(row.released_at)} />
              <Info label="Current permit valid until" value={currentPermitExpiry(row, establishments)} />
            </>
          ) : (
            <>
              <Info label="Permit expiry" value={formatDate(row.expiration_date)} />
              <Info
                label="Days until expiry"
                value={
                  expiresToday ? (
                    <span style={{ color: "#e11d48", fontWeight: "800" }}>Expires today</span>
                  ) : isOverdue ? (
                    <span style={{ color: "#e11d48", fontWeight: "800" }}>
                      {Math.abs(daysLeft)}d overdue
                    </span>
                  ) : (
                    <span style={{ color: "#059669", fontWeight: "700" }}>
                      {daysLeft}d left
                    </span>
                  )
                }
              />
            </>
          )}
        </div>

        {/* TIMELINE */}
        {row.stage === "payment_pending" ? (
          <p role="note">
            Recorded stage: Payment Pending (legacy workflow). No payment entry or
            confirmation is required here. Advance once to request the next stage
            from the server.
          </p>
        ) : null}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            margin: "16px 0 8px",
          }}
        >
          <h3 style={{ margin: 0 }}>Renewal Pipeline Timeline</h3>
          <span style={{ fontSize: "12px", fontWeight: "700", color: "#047857" }}>
            {currentStageIndex >= 0
              ? `Stage ${currentStageIndex + 1} of ${activeStageOptions.length}`
              : row.stage === "payment_pending"
                ? "Legacy workflow state"
                : row.stage === "lapsed"
                  ? "Lapsed — outside active workflow"
                  : getStageLabel(row.stage, row.stage_label)}
          </span>
        </div>
        <ol className="renewal-timeline">
          {activeStageOptions.map((stage, index) => {
            return (
              <li
                key={stage.value}
                className={currentStageIndex >= 0 && index <= currentStageIndex ? "done" : ""}
              >
                <span>{index + 1}</span>
                {stage.label}
              </li>
            );
          })}
        </ol>

        {/* REQUIREMENTS CHECKLIST REDESIGNED */}
        <div className="renewal-req-header-row">
          <h3>📋 Renewal Documents</h3>
          <span
            className={`renewal-req-progress-badge ${
              compliedCount === allRequirements.length ? "" : "incomplete"
            }`}
          >
            {compliedCount} of {allRequirements.length} submitted
          </span>
        </div>
        <p className="renewal-req-readonly-note">
          Documents submitted for this renewal. Inspection compliance is recorded in Inspection Management.
        </p>
        <div className="renewal-req-progress-bar">
          <div
            className="renewal-req-progress-bar-fill"
            style={{ width: `${progressPercent}%` }}
          />
        </div>
        {released ? <p className="renewal-req-readonly-note">Released renewals are read-only.</p> : null}
        <div className="renewal-detail-requirements">
          {allRequirements.length === 0 ? (
            <p className="renewal-req-empty">No requirements configured yet.</p>
          ) : null}
          {allRequirements.map((requirement) => {
            const isComplied = submitted.includes(requirement);
            return (
              <div
                key={requirement}
                className={`renewal-req-item ${isComplied ? "complied" : ""} ${released ? "readonly" : ""}`}
                onClick={released ? undefined : () => onToggleRequirement(row, requirement)}
                title={released ? undefined : "Click to toggle requirement status"}
              >
                <div className="renewal-req-item-left">
                  <input
                    type="checkbox"
                    className="renewal-req-checkbox"
                    checked={isComplied}
                    disabled={released}
                    onChange={() => onToggleRequirement(row, requirement)}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <span className="renewal-req-name">{requirement}</span>
                </div>
                <span
                  className={`renewal-req-status-pill ${
                    isComplied && !savingItems.has(requirement) ? "submitted" : "pending"
                  }`}
                  aria-live="polite"
                >
                  {savingItems.has(requirement) ? "Saving…" : isComplied ? "✅ Submitted" : "⏳ Not submitted"}
                </span>
              </div>
            );
          })}
        </div>

        {/* REMARKS */}
        {row.remarks ? (
          <label className="renewal-field full" style={{ marginTop: "14px" }}>
            <span>Remarks &amp; Audit Log</span>
            <textarea value={row.remarks} readOnly style={{ minHeight: "58px" }} />
          </label>
        ) : null}

        {/* MODAL FOOTER ACTIONS */}
        {actionError ? <p role="alert" className="sanitation-error-text">{actionError}</p> : null}
        {tickError ? <p role="alert" className="sanitation-error-text">{tickError}</p> : null}
        {listStale ? <p className="renewal-quiet-note">Couldn't refresh the list.</p> : null}
        <div className="renewal-modal-actions" style={{ marginTop: "20px" }}>
          <button type="button" className="renewal-cancel" onClick={onClose}>
            Close
          </button>
          {row.stage !== "released" && row.stage !== "lapsed" ? (
            <button
              type="button"
              className="renewal-advance-btn"
              onClick={onAdvance}
              disabled={saving}
            >
              <FiSend /> {saving ? "Advancing..." : getNextStageLabel(row.stage)}
            </button>
          ) : null}
          {row.stage !== "released" && (
            <button
              type="button"
              className="renewal-submit"
              onClick={onRelease}
              disabled={saving}
            >
              <FiPackage /> Mark as Released
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function getEstablishmentRequirements(
  establishmentIdOrRow,
  establishments = [],
  businessTypes = []
) {
  let establishment = null;
  let businessTypeId = null;
  let permitSize = "sp";

  if (typeof establishmentIdOrRow === "object" && establishmentIdOrRow !== null) {
    const row = establishmentIdOrRow;
    establishment = establishments.find(
      (item) => String(item.id) === String(row.establishment)
    );
    businessTypeId =
      row.business_type_id ||
      establishment?.business_type ||
      row.establishment_business_type;
    permitSize = String(
      row.permit_size || establishment?.permit_size || "sp"
    ).toLowerCase();
  } else {
    establishment = establishments.find(
      (item) => String(item.id) === String(establishmentIdOrRow)
    );
    businessTypeId = establishment?.business_type;
    permitSize = String(establishment?.permit_size || "sp").toLowerCase();
  }

  const businessType = businessTypes.find(
    (item) =>
      String(item.id) === String(businessTypeId) ||
      (establishment?.business_type_name &&
        item.name?.toLowerCase() === establishment.business_type_name.toLowerCase())
  );

  const matched = (businessType?.requirements || [])
    .filter((req) => {
      const reqSize = String(req.permit_size || "sp").toLowerCase();
      if (permitSize === "large" || permitSize === "bp") {
        return reqSize === "large" || reqSize === "bp";
      }
      return reqSize === "sp" || reqSize === "small";
    })
    .map((req) => req.requirement_name);

  if (matched.length > 0) {
    return matched;
  }

  if (businessType?.requirements?.length) {
    return businessType.requirements.map((req) => req.requirement_name);
  }

  // No requirements configured for this type (or no establishment selected).
  // Never substitute a generic list: the official requirements for such a type
  // (e.g. Ambulant Food Vendor) have not been provided yet.
  return [];
}

function Info({ label, value }) {
  return (
    <div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function formatDate(value) {
  if (!value) return "--";
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  });
}

function formatRecordedDate(value) {
  return value ? formatDate(value) : "Not recorded";
}

function getDaysLeft(value) {
  if (!value) return null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.ceil((new Date(`${value}T00:00:00`) - today) / 86400000);
}

function formatDaysLeft(value) {
  const days = getDaysLeft(value);
  if (days === null) return "Not recorded";
  if (days === 0) return "Expires today";
  if (days < 0) return `${Math.abs(days)}d overdue`;
  return `${days}d`;
}

export default PermitRenewal;
