import React, { Suspense, lazy, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { FiInfo, FiMoreHorizontal, FiPlus, FiRefreshCw, FiX } from "react-icons/fi";
import {
  fetchSanitationTourismResorts,
  linkTourismResort,
  searchEstablishmentCandidates,
  unlinkTourismResort,
} from "../services/sanitationApi";
import { permitStatusChipClass, permitStatusLabel } from "../utils/permitStatus";
import { useRecordSession } from "../components/SitioField";
import { useSanitationData } from "../context/SanitationDataContext";
import {
  initialForm,
  nextEstablishmentForm,
  sitioSelectionError,
  submitNewEstablishment,
  toApiValues,
  validatePayload,
} from "../utils/establishmentForm";
// The shared registration form's styles (also imported by Establishment Records).
import "./EstablishmentRegistration.css";

// Loaded only when "Create new establishment" is used: the form pulls in the map
// picker (react-leaflet). Establishment Records imports it statically, so in the
// app bundle this resolves immediately.
const RegisterEstablishmentModal = lazy(() => import("../components/RegisterEstablishmentModal"));

export const TOURISM_SOURCE_NOTE =
  "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation.";
export const LINK_CONFIRMATION_TEXT = "Linking does not issue a permit or indicate sanitary compliance.";
const SEARCH_MIN = 2;
const SEARCH_DEBOUNCE_MS = 300;
// Same names as the server's RESORT_BUSINESS_TYPE_NAMES (candidate search), used
// only to flag a newly created establishment for the soft non-resort warning.
const RESORT_BUSINESS_TYPE_NAMES = ["Resort / Picnic Ground", "Pool / Resort"];
export const CREATED_NOTICE = "Establishment created. Confirm the link below.";
export const CREATED_LINK_FAILED =
  "The establishment was created and is in Establishment Records. You can link it here once the problem is resolved.";

// Exact-name comparison only (trimmed, spaces collapsed, case-insensitive). Never similarity.
function normalizeName(value) {
  return String(value ?? "").trim().replace(/\s+/g, " ").toLowerCase();
}

// Mirrors Establishment Records' getErrorMessage, so a refused create reads the same in both places.
function formErrorText(requestError) {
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

// The server's own words for a refused request ({code, detail} or a field error).
export function apiErrorText(error, fallback = "The request could not be completed.") {
  const details = error?.details;
  if (details && typeof details === "object") {
    if (typeof details.detail === "string" && details.detail) return details.detail;
    const first = Object.values(details).find((value) => Array.isArray(value) && value.length);
    if (first) return String(first[0]);
  }
  return error?.message || fallback;
}

function PermitStatusChip({ code }) {
  const label = permitStatusLabel(code);
  return <span className={`permit-status ${permitStatusChipClass(code)}`}>{label}</span>;
}

function useDialogFocus(onEscape) {
  const dialogRef = useRef(null);
  useEffect(() => {
    const opener = document.activeElement;
    return () => {
      if (opener && typeof opener.focus === "function" && document.contains(opener)) opener.focus();
    };
  }, []);
  const onKeyDown = (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onEscape();
    }
  };
  return { dialogRef, onKeyDown };
}

// "Create new establishment": the shared Register New form in create-only mode.
// Submission mirrors Establishment Records' handleSubmit (same checks, order and
// messages). Only the business name is pre-filled; nothing is linked here.
function CreateEstablishmentForm({ resort, onCancel, onCreated }) {
  const {
    businessTypes = [],
    barangays,
    establishments = [],
    createEstablishment,
    refreshEstablishments,
  } = useSanitationData();
  const [form, setForm] = useState(() => ({ ...initialForm, business_name: resort.resort_name || "" }));
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  const sessionCurrent = useRecordSession(true, onCancel);
  const refreshRef = useRef(refreshEstablishments);

  useEffect(() => {
    // Fresh list for the duplicate-name warning; a failure keeps the loaded list.
    Promise.resolve(refreshRef.current?.()).catch(() => {});
  }, []);

  const typedName = normalizeName(form.business_name);
  const duplicate = typedName
    ? establishments.find((item) => normalizeName(item.business_name) === typedName) || null
    : null;

  function updateField(field, value) {
    setForm((current) => nextEstablishmentForm(current, field, value));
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
    const validationError = validatePayload(values, null);

    if (validationError) {
      setFormError(validationError);
      return;
    }

    setSaving(true);
    setFormError("");

    try {
      const created = await submitNewEstablishment(form, createEstablishment);
      if (!requestCurrent()) return;
      onCreated(created);
    } catch (requestError) {
      if (!requestCurrent()) return;
      setFormError(formErrorText(requestError));
    } finally {
      if (requestCurrent()) setSaving(false);
    }
  }

  const notice = (
    <div className="tourism-create-reference">
      <p className="tourism-create-source">
        <strong>From the Tourism System:</strong>{" "}
        {[resort.resort_name, resort.type, resort.location].filter(Boolean).join(" · ")}
      </p>
      <p className="establishment-form-hint">
        Name taken from the Tourism System. Edit it if the registered business name is different.
      </p>
      {duplicate ? (
        <p className="tourism-link-warning" role="note">
          An establishment with this name already exists: {duplicate.business_name}. Check the search results before creating another.
        </p>
      ) : null}
    </div>
  );

  return (
    <Suspense fallback={<div className="establishment-modal-backdrop" role="status" aria-label="Loading establishment form" />}>
      <RegisterEstablishmentModal
        form={form}
        establishments={establishments}
        businessTypes={businessTypes}
        barangays={barangays}
        saving={saving}
        formError={formError}
        editingEstablishment={null}
        onChange={updateField}
        onClose={() => { if (!saving) onCancel(); }}
        onSubmit={handleSubmit}
        notice={notice}
      />
    </Suspense>
  );
}

// "Set up sanitation record": manual search, explicit choice, explicit confirmation.
function LinkEstablishmentModal({ resort, onClose, onLinked, onStale }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [searchState, setSearchState] = useState("idle"); // idle | loading | done | error
  const [searchError, setSearchError] = useState("");
  const [searchRound, setSearchRound] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [searchedFor, setSearchedFor] = useState(null); // the query whose search last finished
  const [createOpen, setCreateOpen] = useState(false);
  const [created, setCreated] = useState(null); // at most one creation per modal session
  const submittingRef = useRef(false);
  const latestSearch = useRef(0);
  const searchInputRef = useRef(null);
  const confirmRef = useRef(null);
  const createButtonRef = useRef(null);
  const { dialogRef, onKeyDown } = useDialogFocus(() => { if (!submittingRef.current) onClose(); });
  const trimmed = query.trim();
  // The newly created establishment stays listed (and marked) even if the search does not return it.
  const displayResults = useMemo(() => {
    const marked = results.map((item) => (created && item.id === created.id ? { ...item, isNew: true } : item));
    return created && !results.some((item) => item.id === created.id) ? [created, ...marked] : marked;
  }, [results, created]);
  const selected = displayResults.find((item) => item.id === selectedId) || null;
  // Offered only after a finished search for the current text, never twice in one session.
  const canCreate = !created && !submitting && trimmed.length >= SEARCH_MIN
    && searchState === "done" && searchedFor === trimmed;

  useEffect(() => { searchInputRef.current?.focus(); }, []);
  useEffect(() => { if (created) confirmRef.current?.focus(); }, [created]);
  const wasCreateOpen = useRef(false);
  useEffect(() => {
    // Closing the form without creating returns focus to "Create new establishment".
    if (wasCreateOpen.current && !createOpen && !created) createButtonRef.current?.focus();
    wasCreateOpen.current = createOpen;
  }, [createOpen, created]);

  useEffect(() => {
    const requestId = latestSearch.current + 1;
    latestSearch.current = requestId;
    if (trimmed.length < SEARCH_MIN) {
      setResults([]);
      setSearchState("idle");
      setSearchError("");
      return undefined;
    }
    const timer = setTimeout(async () => {
      setSearchState("loading");
      setSearchError("");
      try {
        const rows = await searchEstablishmentCandidates(trimmed);
        if (latestSearch.current !== requestId) return; // a newer search won
        setResults(Array.isArray(rows) ? rows : []);
        setSearchState("done");
        setSearchedFor(trimmed);
      } catch (error) {
        if (latestSearch.current !== requestId) return;
        setResults([]);
        setSearchError(apiErrorText(error, "Search failed."));
        setSearchState("error");
      }
    }, SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [trimmed, searchRound]);

  useEffect(() => {
    // A selection that is no longer listed (or became linked) is dropped.
    if (selectedId !== null && !displayResults.some((item) => item.id === selectedId && !item.linked_resort)) {
      setSelectedId(null);
    }
  }, [displayResults, selectedId]);

  function handleCreated(record) {
    const entry = {
      id: record.id,
      business_name: record.business_name,
      business_type: record.business_type_name,
      barangay: record.barangay,
      permit_number: record.permit_number,
      permit_status: record.permit_status,
      compliance_status: record.compliance_status,
      is_resort_type: RESORT_BUSINESS_TYPE_NAMES.includes(record.business_type_name),
      linked_resort: null,
      isNew: true,
    };
    setCreated(entry);
    setSelectedId(entry.id);
    setConfirmed(false); // staff still confirm the link explicitly
    setFormError("");
    setCreateOpen(false);
    setSearchRound((round) => round + 1);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submittingRef.current) return;
    if (!selected) {
      setFormError("Choose an establishment first");
      return;
    }
    if (!confirmed) {
      setFormError("Confirm the statement above to continue");
      return;
    }
    setFormError("");
    submittingRef.current = true;
    setSubmitting(true);
    try {
      await linkTourismResort(resort.resort_id, selected.id);
      submittingRef.current = false;
      onLinked(`Linked ${selected.business_name} to ${resort.resort_name}.`);
    } catch (error) {
      submittingRef.current = false;
      setSubmitting(false);
      const message = apiErrorText(error);
      // No retry and no second record: the created establishment stays where it is.
      setFormError(created && selected.id === created.id ? `${message} ${CREATED_LINK_FAILED}` : message);
      onStale();
      setSearchRound((round) => round + 1);
    }
  }

  function renderCandidates(items) {
    return (
      <fieldset className="tourism-link-results">
        <legend className="visually-hidden">Establishments</legend>
        {items.map((item) => {
          const takenBy = item.linked_resort;
          return (
            <label key={item.id} className={`tourism-link-candidate ${takenBy ? "is-disabled" : ""} ${selectedId === item.id ? "is-selected" : ""}`}>
              <input
                type="radio"
                name="tourism-link-candidate"
                value={item.id}
                checked={selectedId === item.id}
                disabled={Boolean(takenBy) || submitting}
                onChange={() => { setSelectedId(item.id); setFormError(""); }}
                aria-label={item.business_name}
              />
              <span className="tourism-link-candidate-main">
                <strong>
                  {item.business_name}
                  {item.isNew ? <span className="tourism-new-tag">Newly created</span> : null}
                </strong>
                <span>{[item.business_type, item.barangay, item.permit_number || "No permit number"].filter(Boolean).join(" · ")}</span>
                {takenBy ? <em>Already linked to {takenBy.resort_name}</em> : null}
              </span>
              <PermitStatusChip code={item.permit_status} />
            </label>
          );
        })}
      </fieldset>
    );
  }

  let resultsBody = null;
  if (created) {
    // After a creation the new record stays listed; search status shows above it.
    resultsBody = (
      <>
        {searchState === "loading" ? <p className="tourism-link-hint" role="status">Searching...</p> : null}
        {searchState === "error" ? <p className="tourism-link-error" role="alert">{searchError}</p> : null}
        {renderCandidates(displayResults)}
      </>
    );
  } else if (trimmed.length < SEARCH_MIN) {
    resultsBody = <p className="tourism-link-hint">Type at least 2 characters to search.</p>;
  } else if (searchState === "loading") {
    resultsBody = <p className="tourism-link-hint" role="status">Searching...</p>;
  } else if (searchState === "error") {
    resultsBody = <p className="tourism-link-error" role="alert">{searchError}</p>;
  } else if (searchState === "done" && !results.length) {
    resultsBody = (
      <p className="tourism-link-hint">
        No matching establishment was found. Check the spelling, or search by permit number. If it is not registered yet, you can create it below.
      </p>
    );
  } else if (results.length) {
    resultsBody = renderCandidates(results);
  }

  return (
    <>
    <div className="establishment-modal-backdrop">
      <form
        ref={dialogRef}
        className="establishment-modal tourism-link-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="tourism-link-title"
        aria-describedby="tourism-link-help"
        aria-busy={submitting}
        onKeyDown={onKeyDown}
        onSubmit={handleSubmit}
        noValidate
      >
        <button type="button" className="modal-close-btn" onClick={onClose} disabled={submitting} aria-label="Close">
          <FiX />
        </button>
        <header className="tourism-link-header">
          <span className="tourism-link-eyebrow">Tourism resort</span>
          <h2 id="tourism-link-title">Set up sanitation record for {resort.resort_name}</h2>
          <p id="tourism-link-help" className="tourism-link-help">
            Search for the existing Sanitation establishment that is this resort, then confirm the link.
          </p>
        </header>

        <label className="tourism-link-search">
          <span>Search establishments by business name or permit number</span>
          <input
            ref={searchInputRef}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            disabled={submitting}
            autoComplete="off"
            aria-describedby="tourism-link-search-help"
          />
          <small id="tourism-link-search-help" className="tourism-link-search-help">
            Matches any part of a business name or permit number.
          </small>
        </label>

        <div className="tourism-link-results-area">{resultsBody}</div>

        {created ? null : (
          <div className="tourism-create-panel">
            <button
              ref={createButtonRef}
              type="button"
              className="tourism-action-quiet tourism-create-btn"
              onClick={() => setCreateOpen(true)}
              disabled={!canCreate}
              aria-describedby="tourism-create-hint"
            >
              <FiPlus aria-hidden="true" /> Create new establishment
            </button>
            <p id="tourism-create-hint" className="tourism-create-hint">
              {canCreate
                ? "Not found? You can create the establishment record here, then confirm the link."
                : "Search first to make sure the establishment is not already registered."}
            </p>
          </div>
        )}

        {created ? <p className="tourism-create-notice" role="status">{CREATED_NOTICE}</p> : null}

        {selected && !selected.is_resort_type ? (
          <p className="tourism-link-warning" role="note">
            This establishment is not a resort-type business. Make sure it is the same business as {resort.resort_name}.
          </p>
        ) : null}

        <label className="tourism-link-confirm">
          <input
            ref={confirmRef}
            type="checkbox"
            checked={confirmed}
            disabled={submitting}
            onChange={(event) => { setConfirmed(event.target.checked); setFormError(""); }}
          />
          <span>{LINK_CONFIRMATION_TEXT}</span>
        </label>

        {formError ? <p className="tourism-link-error" role="alert">{formError}</p> : null}

        <div className="modal-actions tourism-link-actions">
          <button type="button" className="cancel-btn" onClick={onClose} disabled={submitting}>Cancel</button>
          <button type="submit" className="save-btn" disabled={submitting}>
            {submitting ? "Linking..." : "Link establishment"}
          </button>
        </div>
      </form>
    </div>
    {createOpen ? (
      <CreateEstablishmentForm
        resort={resort}
        onCancel={() => setCreateOpen(false)}
        onCreated={handleCreated}
      />
    ) : null}
    </>
  );
}

function UnlinkDialog({ resort, onClose, onUnlinked, onStale }) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const submittingRef = useRef(false);
  const cancelRef = useRef(null);
  const { dialogRef, onKeyDown } = useDialogFocus(() => { if (!submittingRef.current) onClose(); });
  const establishmentName = resort.sanitation_establishment.business_name;

  useEffect(() => { cancelRef.current?.focus(); }, []);

  async function handleUnlink() {
    if (submittingRef.current) return;
    submittingRef.current = true;
    setSubmitting(true);
    setError("");
    try {
      await unlinkTourismResort(resort.resort_id);
      submittingRef.current = false;
      onUnlinked(`Unlinked ${establishmentName} from ${resort.resort_name}.`);
    } catch (requestError) {
      submittingRef.current = false;
      setSubmitting(false);
      setError(apiErrorText(requestError));
      onStale();
    }
  }

  return (
    <div className="establishment-modal-backdrop">
      <section
        ref={dialogRef}
        className="establishment-modal tourism-unlink-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="tourism-unlink-title"
        onKeyDown={onKeyDown}
      >
        <h2 id="tourism-unlink-title">Unlink sanitation record</h2>
        <p>
          Unlink {establishmentName} from {resort.resort_name}? The establishment's inspections, permits and history are not changed.
        </p>
        {error ? <p className="tourism-link-error" role="alert">{error}</p> : null}
        <div className="modal-actions">
          <button ref={cancelRef} type="button" className="cancel-btn" onClick={onClose} disabled={submitting}>Cancel</button>
          <button type="button" className="save-btn tourism-unlink-confirm" onClick={handleUnlink} disabled={submitting}>
            {submitting ? "Unlinking..." : "Unlink"}
          </button>
        </div>
      </section>
    </div>
  );
}

// Secondary actions for a linked row. The menu is rendered into document.body with
// fixed positioning so the table's horizontal scroll area cannot clip it.
const MENU_GAP = 4;
const MENU_EDGE = 8;

function MoreActionsMenu({ resortName, onUnlink }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const buttonRef = useRef(null);
  const menuRef = useRef(null);
  const menuId = useId();
  const label = `More actions for ${resortName}`;

  const close = useCallback((restoreFocus) => {
    setOpen(false);
    if (restoreFocus) buttonRef.current?.focus();
  }, []);

  useLayoutEffect(() => {
    if (!open || !buttonRef.current || !menuRef.current) return;
    const anchor = buttonRef.current.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = menuRef.current;
    // Right-align with the button, keep inside the viewport, open upwards if needed.
    const left = Math.min(Math.max(anchor.right - width, MENU_EDGE), window.innerWidth - width - MENU_EDGE);
    const below = anchor.bottom + MENU_GAP;
    const top = below + height > window.innerHeight - MENU_EDGE && anchor.top - MENU_GAP - height >= MENU_EDGE
      ? anchor.top - MENU_GAP - height
      : below;
    setPosition({ top, left: Math.max(left, MENU_EDGE) });
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    menuRef.current?.querySelector('[role="menuitem"]')?.focus();
    const onPointerDown = (event) => {
      if (menuRef.current?.contains(event.target) || buttonRef.current?.contains(event.target)) return;
      close(false);
    };
    const onViewportChange = () => close(false);
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    window.addEventListener("resize", onViewportChange);
    window.addEventListener("scroll", onViewportChange, true);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
      window.removeEventListener("resize", onViewportChange);
      window.removeEventListener("scroll", onViewportChange, true);
    };
  }, [open, close]);

  function onButtonKeyDown(event) {
    if (event.key === "ArrowDown" && !open) {
      event.preventDefault();
      setOpen(true);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      close(true);
    }
  }

  function onMenuKeyDown(event) {
    const items = Array.from(menuRef.current?.querySelectorAll('[role="menuitem"]') || []);
    const index = items.indexOf(document.activeElement);
    if (event.key === "Escape" || event.key === "Tab") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      items[(index + step + items.length) % items.length]?.focus();
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      items[event.key === "Home" ? 0 : items.length - 1]?.focus();
    }
  }

  function chooseUnlink() {
    // Focus the menu button first so the confirmation returns focus to it.
    close(true);
    onUnlink();
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="tourism-action-more"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => (open ? close(true) : setOpen(true))}
        onKeyDown={onButtonKeyDown}
      >
        <FiMoreHorizontal aria-hidden="true" />
      </button>
      {open ? createPortal(
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label={label}
          className="tourism-actions-menu"
          style={{ top: position.top, left: position.left }}
          onKeyDown={onMenuKeyDown}
        >
          <button type="button" role="menuitem" tabIndex={-1} className="tourism-actions-menu-item is-danger" onClick={chooseUnlink}>
            Unlink
          </button>
        </div>,
        document.body,
      ) : null}
    </>
  );
}

function TourismResorts() {
  const navigate = useNavigate();
  const [includeInactive, setIncludeInactive] = useState(false);
  const [resorts, setResorts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [linkFor, setLinkFor] = useState(null);
  const [unlinkFor, setUnlinkFor] = useState(null);
  const latestRequest = useRef(0);

  const load = useCallback(async (withInactive, { silent = false } = {}) => {
    const requestId = latestRequest.current + 1;
    latestRequest.current = requestId;
    if (!silent) {
      setLoading(true);
      setError("");
    }
    try {
      const rows = await fetchSanitationTourismResorts({ includeInactive: withInactive });
      if (latestRequest.current !== requestId) return; // a newer request won
      setResorts(Array.isArray(rows) ? rows : []);
      setError("");
    } catch (requestError) {
      if (latestRequest.current !== requestId) return;
      if (!silent) setResorts([]);
      setError(requestError?.message || "Unable to load Tourism resorts.");
    } finally {
      if (latestRequest.current === requestId) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(includeInactive);
  }, [includeInactive, load]);

  const refreshQuietly = () => load(includeInactive, { silent: true });

  function finishAction(message) {
    setLinkFor(null);
    setUnlinkFor(null);
    setNotice(message);
    refreshQuietly();
  }

  function viewRecord(summary) {
    navigate(`/sanitation/establishments?search=${encodeURIComponent(summary.business_name)}&establishment=${encodeURIComponent(summary.id)}`);
  }

  let body;
  if (loading) {
    body = <p className="tourism-resorts-state" role="status">Loading Tourism resorts...</p>;
  } else if (error) {
    body = (
      <div className="tourism-resorts-state tourism-resorts-error" role="alert">
        <p>{error}</p>
        <button type="button" onClick={() => load(includeInactive)}>Try again</button>
      </div>
    );
  } else if (!resorts.length) {
    body = (
      <p className="tourism-resorts-state">
        {includeInactive
          ? "No resorts are registered in the Tourism System."
          : "No active resorts are registered in the Tourism System."}
      </p>
    );
  } else {
    body = (
      <div className="establishment-table-wrap tourism-resorts-table-wrap">
        <table className="tourism-resorts-table">
          <thead>
            <tr>
              <th scope="col">Resort Name</th>
              <th scope="col">Type</th>
              <th scope="col">Location</th>
              <th scope="col" className="tourism-col-center">Tourism Status</th>
              <th scope="col">Sanitation Record</th>
              <th scope="col">Permit Status</th>
              <th scope="col" className="tourism-col-center">Action</th>
            </tr>
          </thead>
          <tbody>
            {resorts.map((resort) => {
              const linked = resort.sanitation_establishment;
              return (
                <tr key={resort.resort_id}>
                  <td>{resort.resort_name}</td>
                  <td>{resort.type || "—"}</td>
                  <td>{resort.location || "—"}</td>
                  <td className="tourism-col-center">
                    <span className={`tourism-resort-status ${resort.is_active ? "active" : "inactive"}`}>
                      {resort.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td>
                    {linked
                      ? <span className="tourism-sanitation-linked">Linked: {linked.business_name}
                        {linked.is_archived ? <span className="establishment-archived-badge">Archived</span> : null}</span>
                      : <span className="tourism-sanitation-unlinked">Not linked</span>}
                  </td>
                  <td>
                    {linked ? <PermitStatusChip code={linked.permit_status} /> : <span className="tourism-sanitation-unlinked">None</span>}
                  </td>
                  <td className="tourism-col-center">
                    <div className="tourism-resort-actions">
                    {linked ? (
                      <>
                        <button type="button" className="tourism-action-primary" onClick={() => viewRecord(linked)}>
                          View sanitation record
                        </button>
                        <MoreActionsMenu
                          resortName={resort.resort_name}
                          onUnlink={() => { setNotice(""); setUnlinkFor(resort); }}
                        />
                      </>
                    ) : (
                      <>
                        <button type="button" className="tourism-action-primary" onClick={() => { setNotice(""); setLinkFor(resort); }}>
                          Set up sanitation record
                        </button>
                        {/* Keeps the primary buttons of linked and unlinked rows aligned. */}
                        <span className="tourism-action-more-slot" aria-hidden="true" />
                      </>
                    )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="tourism-resorts-page">
      <div className="sanitary-page-header">
        <h1>Tourism Resorts</h1>
        <p>Resorts registered in the Tourism System.</p>
      </div>

      <p className="tourism-resorts-note">
        <FiInfo aria-hidden="true" /> <span>{TOURISM_SOURCE_NOTE}</span>
      </p>

      {notice ? <p className="registration-success" role="status">{notice}</p> : null}

      <section className="establishment-table-card">
        <div className="establishment-tools">
          <label className="tourism-resorts-toggle">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(event) => setIncludeInactive(event.target.checked)}
            />
            Show inactive
          </label>
          <button
            type="button"
            className="tourism-resorts-refresh"
            onClick={() => load(includeInactive)}
            disabled={loading}
          >
            <FiRefreshCw aria-hidden="true" /> Refresh
          </button>
          {!loading && !error ? (
            <span className="tourism-resorts-count">{resorts.length} shown</span>
          ) : null}
        </div>
        {body}
      </section>

      {linkFor ? (
        <LinkEstablishmentModal
          resort={linkFor}
          onClose={() => setLinkFor(null)}
          onLinked={finishAction}
          onStale={refreshQuietly}
        />
      ) : null}
      {unlinkFor ? (
        <UnlinkDialog
          resort={unlinkFor}
          onClose={() => setUnlinkFor(null)}
          onUnlinked={finishAction}
          onStale={refreshQuietly}
        />
      ) : null}
    </div>
  );
}

export default TourismResorts;
