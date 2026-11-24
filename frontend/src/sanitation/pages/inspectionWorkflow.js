import { timestampMicroseconds } from "./establishmentReportData";

export function inspectionResultLabel(inspection) {
  return inspection.status_after_inspection === "violation" ? "Non-Compliant"
    : inspection.status_after_inspection_label || inspection.status_after_inspection || "Not recorded";
}

// Keep the backend's date / COALESCE(finalized_at, created_at) / numeric ID order.
export function newestInspectionFirst(a, b) {
  const date = (b.inspection_date || "").localeCompare(a.inspection_date || "");
  if (date) return date;
  const first = timestampMicroseconds(a.finalized_at ?? a.created_at);
  const second = timestampMicroseconds(b.finalized_at ?? b.created_at);
  if (first !== second) {
    if (first === null || second === null) return first === null ? 1 : -1;
    return first > second ? -1 : 1;
  }
  return String(b.id).localeCompare(String(a.id), "en", { numeric: true });
}

export function basePayload(draft) {
  // NULL on a legacy draft means unknown, unless the server explicitly recorded empty.
  return draft.base_inspection_id != null || draft.base_inspection_known_empty === true
    ? { base_inspection_id: draft.base_inspection_id ?? null } : {};
}

export function capturedCatalogueMatches(draft, state, establishment) {
  const catalogue = draft.expected_requirement_catalogue;
  if (!catalogue || catalogue.version !== 1 || catalogue.business_type_id !== establishment.business_type ||
      catalogue.permit_size !== establishment.permit_size || !Array.isArray(catalogue.requirements)) return false;
  const held = state.requirements.map(row => [row.requirement_id, row.name]).sort((a,b) => a[0] - b[0]);
  const saved = catalogue.requirements.map(row => row.slice(0,2));
  return JSON.stringify(held) === JSON.stringify(saved);
}
