import React, { useCallback, useEffect, useRef, useState } from "react";
import { FiInfo, FiRefreshCw } from "react-icons/fi";
import { fetchSanitationTourismResorts } from "../services/sanitationApi";

export const TOURISM_SOURCE_NOTE =
  "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation.";

// Read-only list (Phase 1). No link, create or sanitation-status column yet:
// nothing about sanitation can be shown honestly until a resort is linked.
function TourismResorts() {
  const [includeInactive, setIncludeInactive] = useState(false);
  const [resorts, setResorts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const latestRequest = useRef(0);

  const load = useCallback(async (withInactive) => {
    const requestId = latestRequest.current + 1;
    latestRequest.current = requestId;
    setLoading(true);
    setError("");
    try {
      const rows = await fetchSanitationTourismResorts({ includeInactive: withInactive });
      if (latestRequest.current !== requestId) return; // a newer toggle won
      setResorts(Array.isArray(rows) ? rows : []);
    } catch (requestError) {
      if (latestRequest.current !== requestId) return;
      setResorts([]);
      setError(requestError?.message || "Unable to load Tourism resorts.");
    } finally {
      if (latestRequest.current === requestId) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(includeInactive);
  }, [includeInactive, load]);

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
      <div className="establishment-table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Resort Name</th>
              <th scope="col">Type</th>
              <th scope="col">Location</th>
              <th scope="col">Tourism Status</th>
            </tr>
          </thead>
          <tbody>
            {resorts.map((resort) => (
              <tr key={resort.resort_id}>
                <td>{resort.resort_name}</td>
                <td>{resort.type || "—"}</td>
                <td>{resort.location || "—"}</td>
                <td>
                  <span className={`tourism-resort-status ${resort.is_active ? "active" : "inactive"}`}>
                    {resort.is_active ? "Active" : "Inactive"}
                  </span>
                </td>
              </tr>
            ))}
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
    </div>
  );
}

export default TourismResorts;
