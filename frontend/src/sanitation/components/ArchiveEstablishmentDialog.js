// Confirmation for Archive (instead of Delete): nothing is deleted; an optional reason.
import { useEffect, useRef, useState } from "react";

export const ARCHIVE_REASON_MAX = 500;

export default function ArchiveEstablishmentDialog({ establishment, busy = false, error = "", onCancel, onConfirm }) {
  const [reason, setReason] = useState("");
  const reasonRef = useRef(null);

  useEffect(() => {
    reasonRef.current?.focus();
  }, []);

  function onKeyDown(event) {
    if (event.key === "Escape" && !busy) {
      event.preventDefault();
      onCancel();
    }
  }

  return (
    <div className="establishment-modal-backdrop">
      <section
        className="establishment-detail-modal establishment-archive-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="archive-dialog-title"
        onKeyDown={onKeyDown}
      >
        <h3 id="archive-dialog-title">Archive {establishment.business_name}?</h3>
        <p>
          Nothing is deleted. The establishment, its inspections, permits, renewals and logs stay
          viewable, but it can no longer be changed, inspected or renewed, and it is left out of
          current lists and counts. You can restore it at any time.
        </p>
        <label className="establishment-archive-reason">
          <span>Reason (optional)</span>
          <textarea
            ref={reasonRef}
            rows={3}
            maxLength={ARCHIVE_REASON_MAX}
            value={reason}
            disabled={busy}
            onChange={(event) => setReason(event.target.value)}
            placeholder="For example: business closed"
          />
        </label>
        {error ? <p className="sanitation-error-text" role="alert">{error}</p> : null}
        <div className="establishment-detail-actions">
          <button type="button" className="sanitation-export-btn" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
          <button
            type="button"
            className="establishment-danger-btn"
            disabled={busy}
            onClick={() => onConfirm(reason.trim())}
          >
            {busy ? "Archiving…" : "Archive"}
          </button>
        </div>
      </section>
    </div>
  );
}
