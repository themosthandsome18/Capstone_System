/**
 * The status bands the Households map draws over the selected barangay, with the same rule as the
 * mobile app (mobile/lib/screens/sanitation_screens.dart `_calculateAggregates`, and
 * widgets/striped_polygon_layer.dart): every household of the barangay counts, mapped or not;
 * Needs Assistance is red, For Compliance orange, and every other status green; the bands run
 * red, orange, green from the top-left of the barangay to its bottom-right.
 */

/** The mobile stripe colours (`householdStripeColors`). */
export const HOUSEHOLD_BAND_COLORS = {
  violation: "#EF4444",
  for_completion: "#F59E0B",
  good_standing: "#22C55E",
};

/** The same name rule as the mobile app: case, spacing, and a trailing 1-5 as a roman numeral. */
export function normalizeBarangayName(name) {
  if (name == null) return "";
  return String(name).toLowerCase().trim()
    .replace(/\s+1$/, " i").replace(/\s+2$/, " ii").replace(/\s+3$/, " iii")
    .replace(/\s+4$/, " iv").replace(/\s+5$/, " v");
}

/**
 * The households of one barangay by status. `red`, `orange` and `green` are the band counts: a
 * status that is not one of the three known ones joins green (as on the mobile app), but is also
 * counted on its own in `counts.unknown` so it can be shown honestly.
 */
export function householdBarangayShares(households, barangay) {
  const wanted = normalizeBarangayName(barangay);
  const counts = { violation: 0, for_completion: 0, good_standing: 0, unknown: 0 };
  for (const item of households || []) {
    if (normalizeBarangayName(item.barangay) !== wanted) continue;
    if (item.status === "violation") counts.violation += 1;
    else if (item.status === "for_completion") counts.for_completion += 1;
    else if (item.status === "good_standing") counts.good_standing += 1;
    else counts.unknown += 1;
  }
  const total = counts.violation + counts.for_completion + counts.good_standing + counts.unknown;
  const green = counts.good_standing + counts.unknown;
  const share = (count) => (total ? count / total : 0);
  return {
    total, counts, red: counts.violation, orange: counts.for_completion, green,
    redShare: share(counts.violation), orangeShare: share(counts.for_completion), greenShare: share(green),
  };
}

/** Gradient stops with hard edges: red up to its share, then orange, then green. */
export function bandStops({ redShare, orangeShare }) {
  const redEnd = redShare;
  const orangeEnd = redShare + orangeShare;
  return [
    { offset: 0, color: HOUSEHOLD_BAND_COLORS.violation },
    { offset: redEnd, color: HOUSEHOLD_BAND_COLORS.violation },
    { offset: redEnd, color: HOUSEHOLD_BAND_COLORS.for_completion },
    { offset: orangeEnd, color: HOUSEHOLD_BAND_COLORS.for_completion },
    { offset: orangeEnd, color: HOUSEHOLD_BAND_COLORS.good_standing },
    { offset: 1, color: HOUSEHOLD_BAND_COLORS.good_standing },
  ];
}

const SEVERITY_ORDER = ["violation", "for_completion", "good_standing", "unknown"];

/** The status or statuses with the most households, most severe first; none when there are none. */
export function largestStatuses(counts) {
  const most = Math.max(...SEVERITY_ORDER.map((status) => counts[status] || 0));
  return most > 0 ? SEVERITY_ORDER.filter((status) => (counts[status] || 0) === most) : [];
}

function* coordinatePairs(geometry) {
  if (geometry?.type === "Polygon") {
    for (const ring of geometry.coordinates) yield* ring;
  } else if (geometry?.type === "MultiPolygon") {
    for (const polygon of geometry.coordinates) for (const ring of polygon) yield* ring;
  }
}

/**
 * The end of an SVG linearGradient (it starts at 0,0, in bounding-box units) that runs from the
 * top-left corner of the barangay to its bottom-right corner with its bands square to that
 * diagonal on the screen, which is what the mobile painter draws. Web Mercator scales both
 * directions alike at every zoom, so one vector holds for all of them.
 */
export function gradientVector(feature) {
  let west = Infinity; let east = -Infinity; let south = Infinity; let north = -Infinity;
  for (const [lng, lat] of coordinatePairs(feature?.geometry)) {
    const y = Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
    west = Math.min(west, lng); east = Math.max(east, lng);
    south = Math.min(south, y); north = Math.max(north, y);
  }
  const width = ((east - west) * Math.PI) / 180;
  const height = north - south;
  if (!(width > 0) || !(height > 0)) return { x2: 1, y2: 1 };
  const a = (width * width) / (width * width + height * height);
  const b = 1 - a;
  return { x2: a / (a * a + b * b), y2: b / (a * a + b * b) };
}
