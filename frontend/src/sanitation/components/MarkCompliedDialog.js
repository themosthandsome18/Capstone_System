// "Mark as complied": closes an open enforcement case after a passing re-inspection.
// When the establishment is not yet in Good Standing it only explains why.
import { useEffect, useRef, useState } from "react";

export const COMPLIANCE_NOTE_MAX = 150; // matches the server
export const REINSPECTION_NEEDED = "Needs a passing re-inspection first";

export default function MarkCompliedDialog({
  name, stageLabel, complianceText, eligible,
  busy = false, error = "", conflict = false, onCancel, onConfirm,
}) {
  const [note, setNote] = useState("");
  const [missing, setMissing] = useState(false);
  const firstRef = useRef(null);

  useEffect(() => {
    firstRef.current?.focus();
  }, []);

  function onKeyDown(event) {
    if (event.key === "Escape" && !busy) {
      event.preventDefault();
      onCancel();
    }
  }

  function submit() {
    const trimmed = note.trim();
    if (!trimmed) {
      setMissing(true);
      return;
    }
    onConfirm(trimmed);
  }

  const shownError = missing ? "Enter a compliance note." : error;

  return (
    <div className="establishment-modal-backdrop">
      <section
        className="establishment-detail-modal enforcement-complied-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="complied-dialog-title"
        onKeyDown={onKeyDown}
      >
        {eligible ? (
          <>
            <h3 id="complied-dialog-title">Mark {name} as complied?</h3>
            <p>
              The {stageLabel} stage will be closed and the enforcement stage returns to Not
              recorded. The {stageLabel} stays in the Activity Log.
            </p>
            <label className="enforcement-complied-note">
              <span>Compliance note</span>
              <textarea
                ref={firstRef}
                rows={3}
                required
                maxLength={COMPLIANCE_NOTE_MAX}
                value={note}
                disabled={busy}
                aria-label="Compliance note"
                onChange={(event) => { setNote(event.target.value); setMissing(false); }}
                placeholder="What did the owner correct?"
              />
              <small>{note.length}/{COMPLIANCE_NOTE_MAX}</small>
            </label>
            {shownError ? <p className="sanitation-error-text" role="alert">{shownError}</p> : null}
            <div className="establishment-detail-actions">
              <button type="button" className="sanitation-export-btn" disabled={busy} onClick={onCancel}>
                Cancel
              </button>
              <button
                type="button"
                className="enforcement-complied-confirm"
                disabled={busy || conflict}
                onClick={submit}
              >
                Mark as complied
              </button>
            </div>
          </>
        ) : (
          <>
            <h3 id="complied-dialog-title">{REINSPECTION_NEEDED}</h3>
            <p>
              {name} is currently {complianceText}. The {stageLabel} stage can be closed once a
              finalized inspection records Good Standing.
            </p>
            <div className="establishment-detail-actions">
              <button ref={firstRef} type="button" className="sanitation-export-btn" onClick={onCancel}>
                Close
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
