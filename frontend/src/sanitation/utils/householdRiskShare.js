// High-risk households by barangay, as a share (Household Records panel and Household Report &
// Analytics). "High risk" is the household status Needs Assistance (stored value `violation`), the
// same definition the panel has always used; the per-record risk_score/risk_level is not involved.
//
// Rounding: every percentage shown is rounded on its own to a whole percent (Math.round, like the
// page's other coverage figures), so the three labels of one barangay can add up to 99 or 101.
// Bar widths and chart values use the exact shares, so a bar always fills exactly 100%. Sorting
// uses the exact share too, never the rounded one.

export const NO_SURVEY_LABEL = "No survey yet";

export const STATUS_SEGMENTS = [
  { key: "needsAssistance", count: "atRisk", label: "Needs Assistance", tone: "needs-assistance", color: "#ef4444" },
  { key: "forCompliance", count: "forCompletion", label: "For Compliance", tone: "for-compliance", color: "#f59e0b" },
  { key: "goodStanding", count: "goodStanding", label: "Good Standing", tone: "good-standing", color: "#10b981" },
];

/** A whole percent of `total`, or null when there is nothing to divide by (never a fake 0%). */
export function wholePercent(count, total) {
  if (!(total > 0)) return null;
  return Math.round(((count || 0) / total) * 100);
}

/** Per-barangay status counts from household records. Records without a barangay are skipped. */
export function countStatusesByBarangay(records = []) {
  const grouped = new Map();
  records.forEach((record) => {
    const barangay = record?.barangay;
    if (!barangay) return;
    if (!grouped.has(barangay)) {
      grouped.set(barangay, { barangay, total: 0, atRisk: 0, forCompletion: 0, goodStanding: 0 });
    }
    const row = grouped.get(barangay);
    row.total += 1;
    if (record.status === "violation") row.atRisk += 1;
    else if (record.status === "for_completion") row.forCompletion += 1;
    else if (record.status === "good_standing") row.goodStanding += 1;
  });
  return Array.from(grouped.values());
}

/** Highest Needs Assistance share first; ties: more Needs Assistance households, then name. */
export function compareByNeedsAssistance(a, b) {
  return b.share - a.share || b.atRisk - a.atRisk || a.barangay.localeCompare(b.barangay);
}

/**
 * Ranks per-barangay counts ({barangay, total, atRisk, forCompletion, goodStanding}).
 * Returns { surveyed, noSurvey }: surveyed rows (total > 0) with their share, whole percents and
 * exact bar widths, sorted by compareByNeedsAssistance; and the names from `knownBarangays` (or
 * rows with total 0) that have no surveyed household, by name.
 */
export function rankBarangaysByNeedsAssistance(rows = [], knownBarangays = []) {
  const surveyed = rows
    .filter((row) => row && row.barangay && row.total > 0)
    .map((row) => {
      const percent = {};
      const width = {};
      STATUS_SEGMENTS.forEach((segment) => {
        const count = row[segment.count] || 0;
        percent[segment.key] = wholePercent(count, row.total);
        width[segment.key] = (count / row.total) * 100;
      });
      return { ...row, share: (row.atRisk || 0) / row.total, percent, width };
    })
    .sort(compareByNeedsAssistance);

  const surveyedNames = new Set(surveyed.map((row) => row.barangay));
  const noSurvey = Array.from(new Set([
    ...knownBarangays,
    ...rows.filter((row) => row && row.barangay && !(row.total > 0)).map((row) => row.barangay),
  ]))
    .filter((name) => name && !surveyedNames.has(name))
    .sort((a, b) => a.localeCompare(b));

  return { surveyed, noSurvey };
}

/** "42% · 5 of 12 households". */
export function needsAssistanceLabel({ atRisk = 0, total = 0 }) {
  return `${wholePercent(atRisk, total)}% · ${atRisk} of ${total} household${total === 1 ? "" : "s"}`;
}
