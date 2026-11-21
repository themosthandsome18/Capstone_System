import React, { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FiInfo, FiRefreshCw, FiX } from "react-icons/fi";
import {
  fetchSanitationTourismResorts,
  linkTourismResort,
  searchEstablishmentCandidates,
  unlinkTourismResort,
} from "../services/sanitationApi";
import { permitStatusChipClass, permitStatusLabel } from "../utils/permitStatus";

export const TOURISM_SOURCE_NOTE =
  "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation.";
export const LINK_CONFIRMATION_TEXT = "Linking does not issue a permit or indicate sanitary compliance.";
const SEARCH_MIN = 2;
const SEARCH_DEBOUNCE_MS = 300;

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
  const submittingRef = useRef(false);
  const latestSearch = useRef(0);
  const searchInputRef = useRef(null);
  const { dialogRef, onKeyDown } = useDialogFocus(() => { if (!submittingRef.current) onClose(); });
  const trimmed = query.trim();
  const selected = results.find((item) => item.id === selectedId) || null;

  useEffect(() => { searchInputRef.current?.focus(); }, []);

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
    // A selection that is no longer in the results (or became linked) is dropped.
    if (selectedId !== null && !results.some((item) => item.id === selectedId && !item.linked_resort)) {
      setSelectedId(null);
    }
  }, [results, selectedId]);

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
      setFormError(apiErrorText(error));
      onStale();
      setSearchRound((round) => round + 1);
    }
  }

  let resultsBody = null;
  if (trimmed.length < SEARCH_MIN) {
    resultsBody = <p className="tourism-link-hint">Type at least 2 characters to search.</p>;
  } else if (searchState === "loading") {
    resultsBody = <p className="tourism-link-hint" role="status">Searching...</p>;
  } else if (searchState === "error") {
    resultsBody = <p className="tourism-link-error" role="alert">{searchError}</p>;
  } else if (searchState === "done" && !results.length) {
    resultsBody = (
      <p className="tourism-link-hint">
        No matching establishment. If this resort is not in Establishment Records yet, add it there first, then link it here.
      </p>
    );
  } else if (results.length) {
    resultsBody = (
      <fieldset className="tourism-link-results">
        <legend className="visually-hidden">Establishments</legend>
        {results.map((item) => {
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
                <strong>{item.business_name}</strong>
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

  return (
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
        <h2 id="tourism-link-title">Set up sanitation record for {resort.resort_name}</h2>
        <p id="tourism-link-help" className="tourism-link-help">
          Search for the existing Sanitation establishment that is this resort, then confirm the link.
        </p>

        <label className="tourism-link-search">
          <span>Search establishments by business name or permit number</span>
          <input
            ref={searchInputRef}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            disabled={submitting}
            autoComplete="off"
          />
        </label>

        {resultsBody}

        {selected && !selected.is_resort_type ? (
          <p className="tourism-link-warning" role="note">
            This establishment is not a resort-type business. Make sure it is the same business as {resort.resort_name}.
          </p>
        ) : null}

        <label className="tourism-link-confirm">
          <input
            type="checkbox"
            checked={confirmed}
            disabled={submitting}
            onChange={(event) => { setConfirmed(event.target.checked); setFormError(""); }}
          />
          <span>{LINK_CONFIRMATION_TEXT}</span>
        </label>

        {formError ? <p className="tourism-link-error" role="alert">{formError}</p> : null}

        <div className="modal-actions">
          <button type="button" className="cancel-btn" onClick={onClose} disabled={submitting}>Cancel</button>
          <button type="submit" className="save-btn" disabled={submitting}>
            {submitting ? "Linking..." : "Link establishment"}
          </button>
        </div>
      </form>
    </div>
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
              <th scope="col">Tourism Status</th>
              <th scope="col">Sanitation Record</th>
              <th scope="col">Permit Status</th>
              <th scope="col">Action</th>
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
                  <td>
                    <span className={`tourism-resort-status ${resort.is_active ? "active" : "inactive"}`}>
                      {resort.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td>
                    {linked
                      ? <span className="tourism-sanitation-linked">Linked: {linked.business_name}</span>
                      : <span className="tourism-sanitation-unlinked">Not linked</span>}
                  </td>
                  <td>
                    {linked ? <PermitStatusChip code={linked.permit_status} /> : <span className="tourism-sanitation-unlinked">None</span>}
                  </td>
                  <td>
                    <div className="tourism-resort-actions">
                    {linked ? (
                      <>
                        <button type="button" className="tourism-action-primary" onClick={() => viewRecord(linked)}>
                          View sanitation record
                        </button>
                        <button
                          type="button"
                          className="tourism-action-quiet"
                          onClick={() => { setNotice(""); setUnlinkFor(resort); }}
                          aria-label={`Unlink ${linked.business_name} from ${resort.resort_name}`}
                        >
                          Unlink
                        </button>
                      </>
                    ) : (
                      <button type="button" className="tourism-action-primary" onClick={() => { setNotice(""); setLinkFor(resort); }}>
                        Set up sanitation record
                      </button>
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
