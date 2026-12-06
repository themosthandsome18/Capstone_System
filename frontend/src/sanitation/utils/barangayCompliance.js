// Compliance by Barangay (Business Report & Analytics). The segments and colours are the ones the
// Dashboard's Compliance Distribution already uses; archived establishments are left out by the caller.

export const COMPLIANCE_SEGMENTS = [
  { key: "goodStanding", label: "Good Standing", color: "#20a957" },
  { key: "upcoming", label: "Upcoming", color: "#f7c318" },
  { key: "forCompletion", label: "For Completion", color: "#ff8b21" },
  { key: "violation", label: "Non-Compliant", color: "#ef2222" },
  { key: "noPermit", label: "No Permit", color: "#6b7280" },
];

/** The segment one establishment belongs to, or "" when it belongs to none (not yet inspected, or an unknown value). */
export function complianceSegment(establishment) {
  // No permit is a fact about the permit, so it wins over the inspection result.
  if (establishment.permit_status === "no_permit" || establishment.compliance_status === "no_permit") return "noPermit";
  switch (establishment.compliance_status) {
    case "good_standing": return "goodStanding";
    case "upcoming": return "upcoming";
    case "for_completion": return "forCompletion";
    case "violation": return "violation";
    default: return "";
  }
}

/**
 * One row per barangay, problems first: Non-Compliant + No Permit, then For Completion, then size, then name.
 * `total` counts every establishment of the barangay, including those in no segment.
 */
export function buildBarangayCompliance(establishments) {
  const rows = new Map();
  for (const item of establishments) {
    const name = String(item.barangay ?? "").trim() || "Unspecified";
    if (!rows.has(name)) {
      rows.set(name, { barangay: name, total: 0, notYetInspected: 0, goodStanding: 0, upcoming: 0, forCompletion: 0, violation: 0, noPermit: 0 });
    }
    const row = rows.get(name);
    row.total += 1;
    const segment = complianceSegment(item);
    if (segment) row[segment] += 1;
    else if (item.compliance_status === "not_yet_inspected") row.notYetInspected += 1;
  }
  return [...rows.values()].sort((a, b) =>
    (b.violation + b.noPermit) - (a.violation + a.noPermit)
    || b.forCompletion - a.forCompletion
    || b.total - a.total
    || a.barangay.localeCompare(b.barangay));
}
