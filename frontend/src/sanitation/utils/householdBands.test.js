/** The barangay status bands of the Households map: the same rule as the mobile app. */
import {
  HOUSEHOLD_BAND_COLORS, bandStops, gradientVector, householdBarangayShares, largestStatuses, normalizeBarangayName,
} from "./householdBands";

const house = (barangay, status, extra = {}) => ({ barangay, status, ...extra });

describe("normalizeBarangayName", () => {
  test.each([
    ["  San Roque ", "san roque"], ["Cagbalete 1", "cagbalete i"], ["Cagbalete 2", "cagbalete ii"],
    ["Cagsiay 3", "cagsiay iii"], ["Remedios 4", "remedios iv"], ["Remedios 5", "remedios v"],
    ["Lual 6", "lual 6"], ["Cagbalete I", "cagbalete i"], [null, ""], [undefined, ""],
  ])("%s -> %s", (name, expected) => expect(normalizeBarangayName(name)).toBe(expected));
});

describe("householdBarangayShares", () => {
  test("counts every household of the barangay, mapped or not, and no others", () => {
    const rows = [
      house("San Roque", "violation", { latitude: 14.1, longitude: 121.7 }), house("San Roque", "violation"),
      house("san roque ", "for_completion", { latitude: null }), house("Lual", "violation"),
    ];
    const shares = householdBarangayShares(rows, "San Roque");
    expect(shares.total).toBe(3);
    expect(shares.counts).toEqual({ violation: 2, for_completion: 1, good_standing: 0, unknown: 0 });
    expect([shares.redShare, shares.orangeShare, shares.greenShare]).toEqual([2 / 3, 1 / 3, 0]);
  });

  test("a barangay with no households has no shares", () => {
    const shares = householdBarangayShares([house("Lual", "violation")], "San Roque");
    expect(shares).toMatchObject({ total: 0, redShare: 0, orangeShare: 0, greenShare: 0 });
  });

  test("one status only fills the whole barangay", () => {
    const rows = [house("San Roque", "for_completion"), house("San Roque", "for_completion")];
    const shares = householdBarangayShares(rows, "San Roque");
    expect([shares.redShare, shares.orangeShare, shares.greenShare]).toEqual([0, 1, 0]);
  });

  test("an unknown status joins the green band, as on the mobile app, but is counted apart", () => {
    const rows = [house("San Roque", "good_standing"), house("San Roque", ""), house("San Roque", null),
      house("San Roque", "something_new"), house("San Roque", "violation")];
    const shares = householdBarangayShares(rows, "San Roque");
    expect(shares.counts).toEqual({ violation: 1, for_completion: 0, good_standing: 1, unknown: 3 });
    expect([shares.redShare, shares.orangeShare, shares.greenShare]).toEqual([0.2, 0, 0.8]);
  });

  test("numbered and roman names are the same barangay", () => {
    const shares = householdBarangayShares([house("Cagbalete 1", "violation"), house("Cagbalete I", "good_standing")], "Cagbalete I");
    expect(shares.total).toBe(2);
  });
});

describe("bandStops", () => {
  test("red first, then orange, then green, with hard edges at the shares", () => {
    const stops = bandStops(householdBarangayShares(
      [house("A", "violation"), house("A", "violation"), house("A", "for_completion")], "A"));
    expect(stops.map((stop) => stop.color)).toEqual([
      HOUSEHOLD_BAND_COLORS.violation, HOUSEHOLD_BAND_COLORS.violation,
      HOUSEHOLD_BAND_COLORS.for_completion, HOUSEHOLD_BAND_COLORS.for_completion,
      HOUSEHOLD_BAND_COLORS.good_standing, HOUSEHOLD_BAND_COLORS.good_standing,
    ]);
    expect(stops.map((stop) => stop.offset)).toEqual([0, 2 / 3, 2 / 3, 1, 1, 1]);
  });

  test("the colours are the mobile stripe colours", () => {
    expect(HOUSEHOLD_BAND_COLORS).toEqual({ violation: "#EF4444", for_completion: "#F59E0B", good_standing: "#22C55E" });
  });

  test("a single status gives a single colour", () => {
    const stops = bandStops(householdBarangayShares([house("A", "good_standing")], "A"));
    expect(stops.map((stop) => stop.offset)).toEqual([0, 0, 0, 0, 0, 1]);
  });
});

describe("largestStatuses", () => {
  test("the largest, or every one that ties for it, in severity order", () => {
    expect(largestStatuses({ violation: 6, for_completion: 3, good_standing: 1, unknown: 0 })).toEqual(["violation"]);
    expect(largestStatuses({ violation: 3, for_completion: 3, good_standing: 1, unknown: 0 })).toEqual(["violation", "for_completion"]);
    expect(largestStatuses({ violation: 0, for_completion: 0, good_standing: 0, unknown: 0 })).toEqual([]);
  });
});

describe("gradientVector", () => {
  const feature = (west, south, east, north) => ({ geometry: { type: "Polygon", coordinates: [[
    [west, south], [east, south], [east, north], [west, north], [west, south]]] } });
  const position = ({ x2, y2 }, u, v) => (u * x2 + v * y2) / (x2 * x2 + y2 * y2);

  test("runs top-left to bottom-right: 0 at one corner, 1 at the other", () => {
    for (const shape of [feature(121.7, 14.1, 121.72, 14.12), feature(121.7, 14.1, 121.8, 14.12)]) {
      const vector = gradientVector(shape);
      expect(position(vector, 0, 0)).toBeCloseTo(0, 9);
      expect(position(vector, 1, 1)).toBeCloseTo(1, 9);
    }
  });

  test("the bands stay square to the diagonal of a wide barangay, as drawn on the mobile map", () => {
    const wide = gradientVector(feature(121.7, 14.1, 121.8, 14.12));
    // Wider than tall: a step along the width moves the band further than the same step down.
    expect(position(wide, 0.1, 0)).toBeGreaterThan(position(wide, 0, 0.1) * 10);
  });

  test("a multipolygon uses all of its parts", () => {
    const parts = { geometry: { type: "MultiPolygon", coordinates: [
      [[[121.7, 14.1], [121.71, 14.1], [121.71, 14.11], [121.7, 14.1]]],
      [[[121.8, 14.2], [121.81, 14.2], [121.81, 14.21], [121.8, 14.2]]]] } };
    const whole = gradientVector(feature(121.7, 14.1, 121.81, 14.21));
    expect(gradientVector(parts).x2).toBeCloseTo(whole.x2, 9);
  });
});
