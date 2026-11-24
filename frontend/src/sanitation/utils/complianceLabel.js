// Display only: stored codes, permit validity and enforcement records are unchanged.
const labels = {
  not_yet_inspected: "Not Yet Inspected", good_standing: "Good Standing",
  for_completion: "For Completion", violation: "Non-Compliant",
  upcoming: "Upcoming", no_permit: "No Permit",
};
export function complianceLabel(code, fallback = "") {
  if (labels[code]) return labels[code];
  return fallback === "Violation" ? "Non-Compliant" : fallback || code || "";
}
