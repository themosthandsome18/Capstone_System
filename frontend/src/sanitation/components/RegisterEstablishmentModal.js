// Register New / Edit Establishment form (moved unchanged from pages/EstablishmentRecords.js).
import React, { useEffect, useRef, useState } from "react";
import { FiAlertTriangle, FiX } from "react-icons/fi";
import LocationPicker from "../../shared/LocationPicker";
import RecordedLocation from "./RecordedLocation";
import {
  CLIENT_BUSINESS_TYPE_CATEGORIES,
  businessTypeDisplayLabel,
} from "../utils/businessTypeLabels";
import {
  OFFICIAL_MAUBAN_BARANGAYS,
  addOneYear,
  generatePermitNumber,
  permitStatusOptions,
  statusOptions,
  isReinstatement,
  REINSTATEMENT_REASON_MAX,
  REINSPECTION_NEEDED_MESSAGE,
} from "../utils/establishmentForm";

/**
 * Upper-cases the first letter of each word.
 *
 * An apostrophe is part of the word, not a separator, so "perly's" becomes
 * "Perly's" and not "Perly'S". Hyphens and spaces still separate words, so
 * "sari-sari store" becomes "Sari-Sari Store".
 */
function toTitleCase(str) {
  if (!str) return "";
  return str.replace(
    /(^|[^\p{L}\p{N}'’])(\p{L})/gu,
    (_match, separator, letter) => separator + letter.toUpperCase()
  );
}

/** Real business types grouped under the client's categories, for the form. */
function groupBusinessTypesByCategory(businessTypes = []) {
  const groups = CLIENT_BUSINESS_TYPE_CATEGORIES.map((category) => ({
    category,
    types: businessTypes.filter(
      (type) => businessTypeDisplayLabel(type.name) === category
    ),
  }));
  const unmapped = businessTypes.filter(
    (type) =>
      !CLIENT_BUSINESS_TYPE_CATEGORIES.includes(businessTypeDisplayLabel(type.name))
  );

  return { groups, unmapped };
}

export default function RegisterEstablishmentModal({
  form,
  barangays,
  establishments = [],
  businessTypes,
  saving,
  formError,
  editingEstablishment,
  onChange,
  onClose,
  onSubmit,
  notice = null, // optional extra content under the intro (e.g. Tourism reference); none by default
}) {
  const modalRef = useRef(null);
  // The error line sits at the bottom of the scrolling form, below a pinned Save button, so
  // bring it into view after each save attempt that leaves one.
  const errorRef = useRef(null);
  const [attempts, setAttempts] = useState(0);
  useEffect(() => {
    if (formError) errorRef.current?.scrollIntoView?.({ block: "center" });
  }, [formError, attempts]);
  useEffect(() => {
    const previousFocus = document.activeElement;
    modalRef.current?.querySelector("input")?.focus();
    return () => previousFocus?.focus();
  }, []);

  function handleModalKeyDown(event) {
    if (event.key === "Escape" && !saving) onClose();
    if (event.key !== "Tab") return;
    const controls = [...modalRef.current.querySelectorAll("button, input, select, textarea, a[href], [tabindex='0']")]
      .filter((element) => !element.matches(":disabled") && element.getClientRects().length);
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }
  const isEditing = Boolean(editingEstablishment);
  const reinstating = isReinstatement(editingEstablishment, form.permit_status);
  const needsReinspection = reinstating && editingEstablishment.compliance_status !== "good_standing";
  const { groups, unmapped } = groupBusinessTypesByCategory(businessTypes);

  // "No Permit" is hidden while a permit is held, unless the record already
  // stores it, so a stored value is never displayed as a different one.
  function selectableStatuses(options, currentValue) {
    return options.filter(
      (status) =>
        !form.has_permit ||
        status.value !== "no_permit" ||
        status.value === currentValue
    );
  }

  return (
    <div className="establishment-modal-backdrop">
      <form ref={modalRef} onKeyDown={handleModalKeyDown} className="establishment-modal registration-form" onSubmit={(event) => { setAttempts((count) => count + 1); onSubmit(event); }} role="dialog" aria-modal="true" aria-labelledby="registration-title" aria-describedby="registration-intro" aria-busy={saving}>
        <button type="button" className="modal-close-btn" onClick={onClose} disabled={saving} aria-label="Close establishment form">
          <FiX />
        </button>

        <h2 id="registration-title">{isEditing ? "Edit Establishment" : "Register New Establishment"}</h2>

        <p id="registration-intro" className="establishment-form-hint">Complete the details below, add any supporting information, then review before saving. Business name, owner, business type, barangay and complete address are required.</p>
        {notice}
        <fieldset className="registration-fields" disabled={saving}>
        <section className="establishment-form-section">
          <h3><span className="registration-step">1</span> Establishment Details</h3>

          <label className="modal-field full">
            <span>Business Name</span>
            <input
              type="text"
              value={form.business_name}
              onChange={(event) =>
                onChange("business_name", toTitleCase(event.target.value))
              }
            />
          </label>

          <div className="modal-two-grid">
            <label className="modal-field">
              <span>Owner / Proprietor</span>
              <input
                type="text"
                value={form.owner_name}
                onChange={(event) =>
                  onChange("owner_name", toTitleCase(event.target.value))
                }
              />
            </label>

            <label className="modal-field">
              <span>Business Type</span>
              <select
                value={form.business_type}
                onChange={(event) => onChange("business_type", event.target.value)}
              >
                <option value="">Select business type</option>
                {groups.map(({ category, types }) => (
                  <optgroup key={category} label={category}>
                    {types.length ? (
                      types.map((type) => (
                        <option key={type.id} value={type.id}>
                          {type.name}
                        </option>
                      ))
                    ) : (
                      <option value={`unavailable:${category}`} disabled>
                        No business type configured yet
                      </option>
                    )}
                  </optgroup>
                ))}
                {unmapped.map((type) => (
                  <option key={type.id} value={type.id}>
                    {type.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="modal-two-grid">
            <label className="modal-field">
              <span>Barangay</span>
              <select
                value={form.barangay}
                onChange={(event) => onChange("barangay", event.target.value)}
              >
                <option value="">Select Barangay</option>
                {OFFICIAL_MAUBAN_BARANGAYS.map((bgy) => (
                  <option key={bgy} value={bgy}>
                    {bgy}
                  </option>
                ))}
              </select>
            </label>

            <label className="modal-field">
              <span>Contact Number</span>
              <input
                type="text"
                placeholder="0917 123 4567"
                value={form.contact_number}
                onChange={(event) => onChange("contact_number", event.target.value)}
              />
            </label>
          </div>

          <RecordedLocation record={editingEstablishment} />
          <label className="modal-field full">
            <span>Complete Address</span>
            <input
              type="text"
              value={form.address}
              onChange={(event) =>
                onChange("address", toTitleCase(event.target.value))
              }
            />
          </label>

          {isEditing ? (
            <label className="modal-field full">
              <span>Remarks</span>
              <input
                type="text"
                placeholder="Optional remarks"
                value={form.remarks}
                onChange={(event) => onChange("remarks", event.target.value)}
              />
            </label>
          ) : null}
        </section>

        <section className="establishment-form-section">
          <h3><span className="registration-step">2</span> Additional Information</h3>
          <p className="establishment-form-hint">Location / Reference</p>
          <LocationPicker
            label="Establishment Map Pin"
            latitude={form.latitude}
            longitude={form.longitude}
            onChange={onChange}
          />
        </section>

        {isEditing ? (
          <section className="establishment-form-section permit-record">
            <h3>Sanitary Permit &amp; Compliance Record</h3>
            <p className="establishment-form-hint">
              Managed separately from the establishment profile. Only the values
              you change here are saved.
            </p>

            {!form.has_permit ? (
              <div
                style={{
                  background: "#fffbeb",
                  border: "1px solid #fde68a",
                  borderRadius: "8px",
                  padding: "10px 14px",
                  marginBottom: "14px",
                  fontSize: "12.5px",
                  color: "#92400e",
                  display: "flex",
                  alignItems: "center",
                  gap: "8px",
                }}
              >
                <FiAlertTriangle
                  style={{ flexShrink: 0, fontSize: "16px", color: "#d97706" }}
                />
                <span>
                  This establishment will be flagged as{" "}
                  <strong>"No Permit / For Immediate Inspection"</strong> in
                  Sanitary GIS Map and Dashboard.
                </span>
              </div>
            ) : null}

            <div className="modal-two-grid">
              <label className="modal-field">
                <span>Has Permit?</span>
                <select
                  value={form.has_permit ? "yes" : "no"}
                  onChange={(event) => {
                    const hasPermit = event.target.value === "yes";
                    onChange("has_permit", hasPermit);

                    // Permit state only. Whether an establishment holds a
                    // permit is an administrative fact; its compliance status
                    // is an inspection finding and is left untouched here.
                    if (!hasPermit) {
                      onChange("permit_status", "no_permit");
                      onChange("permit_number", "");
                      onChange("permit_issued_date", "");
                      onChange("permit_expiry_date", "");
                    } else {
                      const todayStr = new Date().toISOString().slice(0, 10);
                      const endOfYearStr = `${new Date().getFullYear()}-12-31`;
                      onChange("permit_status", "active");
                      if (
                        !form.permit_number ||
                        form.permit_number.trim() === "" ||
                        form.permit_number.toLowerCase().includes("no permit")
                      ) {
                        onChange(
                          "permit_number",
                          generatePermitNumber(establishments, form.permit_size)
                        );
                      }
                      if (!form.permit_issued_date) {
                        onChange("permit_issued_date", todayStr);
                      }
                      if (!form.permit_expiry_date) {
                        onChange("permit_expiry_date", endOfYearStr);
                      }
                    }
                  }}
                >
                  <option value="yes">With Permit</option>
                  <option value="no">No Permit</option>
                </select>
              </label>

              <label className="modal-field">
                <span>Permit Status</span>
                <select
                  value={form.permit_status}
                  disabled={!form.has_permit}
                  aria-label="Permit Status"
                  aria-describedby={needsReinspection ? "reinstatement-blocked" : undefined}
                  onChange={(event) => onChange("permit_status", event.target.value)}
                >
                  {selectableStatuses(permitStatusOptions, form.permit_status).map(
                    (status) => (
                      <option key={status.value} value={status.value}>
                        {status.label}
                      </option>
                    )
                  )}
                </select>
                {needsReinspection ? (
                  <small id="reinstatement-blocked" className="reinstatement-blocked">
                    {REINSPECTION_NEEDED_MESSAGE}
                  </small>
                ) : null}
              </label>
            </div>

            {reinstating ? (
              <div className="modal-field full reinstatement-field">
                <label htmlFor="reinstatement-reason">Reason for reinstatement</label>
                <textarea
                  id="reinstatement-reason"
                  rows={3}
                  aria-required="true"
                  maxLength={REINSTATEMENT_REASON_MAX}
                  value={form.reinstatement_reason || ""}
                  aria-describedby="reinstatement-help"
                  onChange={(event) => onChange("reinstatement_reason", event.target.value)}
                />
                <small id="reinstatement-help">
                  This lifts the Suspension. The enforcement stage returns to Not recorded and the
                  reason is saved in the Activity Log.
                </small>
              </div>
            ) : null}

            <label className="modal-field full">
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span>Permit Number</span>
                {form.has_permit && (
                  <button
                    type="button"
                    className="permit-gen-btn"
                    title="Generate new sequential permit number"
                    onClick={() => {
                      const newNum = generatePermitNumber(establishments, form.permit_size);
                      onChange("permit_number", newNum);
                    }}
                  >
                    ⚡ Auto-Generate
                  </button>
                )}
              </div>
              <input
                type="text"
                placeholder="SP-2026-000"
                value={form.permit_number}
                disabled={!form.has_permit}
                onChange={(event) => onChange("permit_number", event.target.value)}
              />
            </label>

            <div className="modal-two-grid">
              <label className="modal-field">
                <span>Permit Issued Date</span>
                <input
                  type="date"
                  value={form.permit_issued_date}
                  disabled={!form.has_permit}
                  onChange={(event) =>
                    onChange("permit_issued_date", event.target.value)
                  }
                />
              </label>

              <label className="modal-field">
                <span>Permit Expiry Date</span>
                <input
                  type="date"
                  value={form.permit_expiry_date}
                  disabled={!form.has_permit}
                  onChange={(event) =>
                    onChange("permit_expiry_date", event.target.value)
                  }
                />
              </label>
            </div>

            <div className="modal-two-grid">
              <label className="modal-field">
                <span>Compliance Status</span>
                <select
                  value={form.compliance_status}
                  disabled={!form.has_permit}
                  onChange={(event) =>
                    onChange("compliance_status", event.target.value)
                  }
                >
                  {selectableStatuses(statusOptions, form.compliance_status).map(
                    (status) => (
                      <option key={status.value} value={status.value}>
                        {status.label}
                      </option>
                    )
                  )}
                </select>
              </label>

              <label className="modal-field">
                <span>Permit Coverage (SP / Large)</span>
                <select
                  value={form.permit_size}
                  onChange={(event) => onChange("permit_size", event.target.value)}
                >
                  {form.permit_size ? null : <option value="">Not set</option>}
                  <option value="sp">SP</option>
                  <option value="large">Large</option>
                </select>
              </label>
            </div>

            <p className="establishment-form-hint">
              Permit Coverage is an internal person-in-charge grouping for permit
              processing. It is not the physical size of the establishment.
            </p>
          </section>
        ) : (
          <section className="establishment-form-section permit-record">
            <h3>Sanitary Permit (optional)</h3>
            <p className="establishment-form-hint">
              If the establishment already holds a sanitary permit, record its
              number here. Leave it blank if it has none yet. A permit is valid
              for one year, so the expiry date defaults to one year after the
              date issued; you can change it.
            </p>

            <label className="modal-field full">
              <span>Sanitary Permit Number</span>
              <input
                type="text"
                value={form.permit_number}
                onChange={(event) => onChange("permit_number", event.target.value)}
              />
            </label>

            <div className="modal-two-grid">
              <label className="modal-field">
                <span>Date Issued</span>
                <input
                  type="date"
                  value={form.permit_issued_date}
                  onChange={(event) => {
                    const issued = event.target.value;
                    const untouchedDefault =
                      !form.permit_expiry_date ||
                      form.permit_expiry_date === addOneYear(form.permit_issued_date);

                    onChange("permit_issued_date", issued);
                    if (untouchedDefault) {
                      onChange("permit_expiry_date", addOneYear(issued));
                    }
                  }}
                />
              </label>

              <label className="modal-field">
                <span>Expiry Date</span>
                <input
                  type="date"
                  value={form.permit_expiry_date}
                  onChange={(event) =>
                    onChange("permit_expiry_date", event.target.value)
                  }
                />
              </label>
            </div>
          </section>
        )}

        <section className="establishment-form-section registration-review" aria-label="Review & Save">
          <h3><span className="registration-step">3</span> Review &amp; Save</h3>
          <dl>
            <div><dt>Establishment</dt><dd>{form.business_name || "Not entered"}</dd></div>
            <div><dt>Proprietor</dt><dd>{form.owner_name || "Not entered"}</dd></div>
            <div><dt>Type</dt><dd>{businessTypes.find((type) => String(type.id) === String(form.business_type))?.name || "Not selected"}</dd></div>
            <div><dt>Location</dt><dd>{[form.barangay, form.address].filter(Boolean).join(" / ") || "Not entered"}</dd></div>
            <div><dt>Contact</dt><dd>{form.contact_number || "Not recorded"}</dd></div>
            <div><dt>Permit</dt><dd>{form.permit_number || "No permit recorded"}</dd></div>
          </dl>
          <p className="establishment-form-hint">Check the information above. You can change any field before saving.</p>
        </section>
        </fieldset>
        {saving ? <p role="status" className="registration-saving">Saving establishment. Please wait...</p> : null}
        {formError ? <p ref={errorRef} role="alert" className="sanitation-error-text">{formError}</p> : null}

        <div className="modal-actions">
          <button
            type="button"
            className="cancel-btn"
            onClick={onClose}
            disabled={saving}
          >
            Cancel
          </button>

          <button type="submit" className="save-btn" disabled={saving}>
            {saving
              ? "Saving..."
              : isEditing
              ? "Save Changes"
              : "Save & Register"}
          </button>
        </div>
      </form>
    </div>
  );
}
