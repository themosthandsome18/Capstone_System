import { apiRequest, buildQueryString } from "../../shared/apiClient";


const SANITATION_API_ERROR = "Sanitation API request failed.";

const sanitationPath = (path) => `/sanitation${path}`;
const householdPath = (path) => `/households${path}`;


function request(endpoint, options = {}) {
  return apiRequest(endpoint, {
    errorMessage: SANITATION_API_ERROR,
    ...options,
  });
}


function save(endpoint, method, payload) {
  return request(endpoint, {
    method,
    body: JSON.stringify(payload),
  });
}


function remove(endpoint) {
  return request(endpoint, {
    method: "DELETE",
  });
}


function withQuery(endpoint, params = {}) {
  return `${endpoint}${buildQueryString(params)}`;
}


export function fetchSanitationBootstrap() {
  return request(sanitationPath("/bootstrap/"));
}


// Only pass `signal` when the caller has one: an explicit undefined would
// replace apiRequest's own timeout signal.
function readOptions({ signal } = {}) {
  return signal ? { signal } : {};
}


export function fetchSanitationDashboard(options) {
  return request(sanitationPath("/dashboard/"), readOptions(options));
}


export function fetchSanitationBusinessTypes() {
  return request(sanitationPath("/business-types/"));
}


export function fetchSanitationEstablishments(options) {
  return request(sanitationPath("/establishments/"), readOptions(options));
}


// Read-only: resorts registered in the Tourism System (not sanitary permits).
export function fetchSanitationTourismResorts({ includeInactive = false } = {}) {
  return request(
    withQuery(sanitationPath("/tourism-resorts/"), {
      include_inactive: includeInactive ? "true" : undefined,
    })
  );
}


// Manual search only (q >= 2 characters). Never takes a resort.
export function searchEstablishmentCandidates(query, { limit } = {}) {
  return request(
    withQuery(sanitationPath("/tourism-resorts/establishment-candidates/"), { q: query, limit })
  );
}


// Explicit, confirmed staff link. Never issues a permit or implies compliance.
export function linkTourismResort(resortId, establishmentId) {
  return save(
    sanitationPath(`/tourism-resorts/${encodeURIComponent(resortId)}/link/`),
    "POST",
    { establishment_id: establishmentId, confirm: true }
  );
}


export function unlinkTourismResort(resortId) {
  return save(
    sanitationPath(`/tourism-resorts/${encodeURIComponent(resortId)}/unlink/`),
    "POST",
    { confirm: true }
  );
}


export function createSanitationEstablishment(payload) {
  return save(sanitationPath("/establishments/"), "POST", payload);
}


export function updateSanitationEstablishment(id, payload) {
  return save(
    sanitationPath(`/establishments/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}

export function issueSanitationEnforcementStage(id, stage, expectedPreviousStage) {
  return save(
    sanitationPath(`/establishments/${encodeURIComponent(id)}/enforcement-stage/`),
    "POST",
    { stage, expected_previous_stage: expectedPreviousStage }
  );
}


// Closes an open case after the owner complies; the stage returns to Not recorded.
export function markSanitationEnforcementComplied(id, expectedPreviousStage, note) {
  return save(
    sanitationPath(`/establishments/${encodeURIComponent(id)}/enforcement-stage/complied/`),
    "POST",
    { expected_previous_stage: expectedPreviousStage, note }
  );
}


export function deleteSanitationEstablishment(id) {
  return remove(sanitationPath(`/establishments/${encodeURIComponent(id)}/`));
}


// Archive instead of delete: nothing is deleted. The answer is the updated establishment.
export function archiveSanitationEstablishment(id, reason = "") {
  return save(sanitationPath(`/establishments/${encodeURIComponent(id)}/archive/`), "POST", { reason });
}


export function unarchiveSanitationEstablishment(id) {
  return save(sanitationPath(`/establishments/${encodeURIComponent(id)}/unarchive/`), "POST", {});
}


/**
 * The establishment's permanent private tracking code, for printing only
 * (SAN-25a). 409 `no_reprintable_code` when it has none yet. The caller must
 * put the code straight into the print window and keep it nowhere else.
 */
export function fetchOwnerTrackingCode(id) {
  return request(
    sanitationPath(`/establishments/${encodeURIComponent(id)}/tracking-code/`)
  );
}

/** Replaces the tracking code; the old code and printed copies stop working. */
export function resetOwnerTrackingCode(id) {
  return save(
    sanitationPath(`/establishments/${encodeURIComponent(id)}/tracking-code/reset/`),
    "POST",
    { confirm: true }
  );
}


export function fetchSanitationInspectors() {
  return request(sanitationPath("/inspectors/"));
}

export function fetchSanitationInspections(options) {
  return request(sanitationPath("/inspections/"), readOptions(options));
}

export function fetchSanitationRequirementState(id) {
  return request(sanitationPath(`/establishments/${encodeURIComponent(id)}/requirement-state/`));
}


export function createSanitationInspection(payload, photo) {
  if (!photo) return save(sanitationPath("/inspections/"), "POST", payload);
  // With a photo the very same object travels as text beside the file.
  const body = new FormData();
  body.append("payload", JSON.stringify(payload));
  body.append("photo", photo);
  return request(sanitationPath("/inspections/"), { method: "POST", body, timeout: 120000 });
}


export function updateSanitationInspection(id, payload) {
  return save(
    sanitationPath(`/inspections/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}


export function deleteSanitationInspection(id) {
  return remove(sanitationPath(`/inspections/${encodeURIComponent(id)}/`));
}


export function fetchSanitationPermits(params = {}) {
  return request(withQuery(sanitationPath("/permits/"), params));
}


export function fetchSanitationRenewals(params = {}) {
  return request(withQuery(sanitationPath("/renewals/"), params));
}


export function createSanitationRenewal(payload) {
  return save(sanitationPath("/renewals/"), "POST", payload);
}


export function updateSanitationRenewal(id, payload) {
  return save(
    sanitationPath(`/renewals/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}


export function deleteSanitationRenewal(id) {
  return remove(sanitationPath(`/renewals/${encodeURIComponent(id)}/`));
}


export function fetchSanitationComplaints(params = {}) {
  return request(withQuery(sanitationPath("/complaints/"), params));
}


export function createSanitationComplaint(payload) {
  return save(sanitationPath("/complaints/"), "POST", payload);
}


export function updateSanitationComplaint(id, payload) {
  return save(
    sanitationPath(`/complaints/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}


export function deleteSanitationComplaint(id) {
  return remove(sanitationPath(`/complaints/${encodeURIComponent(id)}/`));
}


export function fetchSanitationSubmissions(params = {}) {
  return request(withQuery(sanitationPath("/submissions/"), params));
}


export function fetchSanitationReports(params = {}, options) {
  return request(withQuery(sanitationPath("/reports/"), params), readOptions(options));
}


export function fetchHouseholdBootstrap() {
  return request(householdPath("/bootstrap/"));
}


export function fetchHouseholdBarangays() {
  return request(householdPath("/barangays/"));
}


export function fetchHouseholdDashboard() {
  return request(householdPath("/dashboard/"));
}


export function fetchHouseholdRecords(params = {}) {
  return request(withQuery(householdPath("/records/"), params));
}


export function createHouseholdRecord(payload) {
  return save(householdPath("/records/"), "POST", payload);
}


export function updateHouseholdRecord(id, payload) {
  return save(
    householdPath(`/records/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}


export function deleteHouseholdRecord(id) {
  return remove(householdPath(`/records/${encodeURIComponent(id)}/`));
}


export function fetchSanitaryStaff() {
  return request(sanitationPath("/staff/"));
}


export function createSanitaryStaff(payload) {
  return save(sanitationPath("/staff/"), "POST", payload);
}


export function updateSanitaryStaff(id, payload) {
  return save(
    sanitationPath(`/staff/${encodeURIComponent(id)}/`),
    "PATCH",
    payload
  );
}


// What the signed-in account may do on Staff / Inspector Accounts.
export function fetchSanitaryStaffAccess() {
  return request(sanitationPath("/staff/access/"));
}


// The actor re-enters their own password; the target must sign in again.
export function setSanitaryStaffPassword(id, { newPassword, confirmPassword, currentPassword }) {
  return save(
    sanitationPath(`/staff/${encodeURIComponent(id)}/set-password/`),
    "POST",
    { new_password: newPassword, confirm_password: confirmPassword, current_password: currentPassword }
  );
}


// Staff notifications (N1 backend): this person's own Sanitation notices. Each recipient has a row of
// their own, so reading, marking or removing one never changes anybody else's list.
export function fetchSanitationNotifications(limit = 30) {
  return request(withQuery("/notifications/", { module: "sanitation", limit }));
}


export function markSanitationNotificationRead(id) {
  return request(`/notifications/${encodeURIComponent(id)}/read/`, { method: "PATCH" });
}


export function markAllSanitationNotificationsRead() {
  return request("/notifications/mark-all-read/?module=sanitation", { method: "POST" });
}


export function deleteSanitationNotification(id) {
  return remove(`/notifications/${encodeURIComponent(id)}/`);
}
