import {
  NO_SURVEY_LABEL,
  countStatusesByBarangay,
  needsAssistanceLabel,
  rankBarangaysByNeedsAssistance,
  wholePercent,
} from "./householdRiskShare";

const record = (barangay, status) => ({ barangay, status });
const many = (barangay, status, count) => Array.from({ length: count }, () => record(barangay, status));

// Synthetic survey: 26 households in 6 barangays.
const records = [
  ...many("Bagong Bayan", "violation", 5), ...many("Bagong Bayan", "for_completion", 3),
  ...many("Bagong Bayan", "good_standing", 4),
  ...many("Abo-abo", "violation", 1), ...many("Abo-abo", "good_standing", 1),
  ...many("Alitap", "violation", 2), ...many("Alitap", "good_standing", 2),
  record("Baao", "violation"), record("Baao", "for_completion"), record("Baao", "good_standing"),
  record("Bato", "violation"), record("Bato", "good_standing"), record("Bato", "good_standing"),
  ...many("Polo", "good_standing", 2),
];

describe("wholePercent", () => {
  test("rounds to a whole percent of the barangay's own total", () => {
    expect(wholePercent(5, 12)).toBe(42);
    expect(wholePercent(1, 3)).toBe(33);
    expect(wholePercent(2, 3)).toBe(67);
    expect(wholePercent(1, 2)).toBe(50);
    expect(wholePercent(0, 4)).toBe(0);
  });
  test("never divides by zero: no total gives null, not 0%", () => {
    expect(wholePercent(0, 0)).toBeNull();
    expect(wholePercent(3, undefined)).toBeNull();
  });
});

describe("countStatusesByBarangay", () => {
  test("counts each status per barangay and skips records without a barangay", () => {
    const rows = countStatusesByBarangay([...records, record("", "violation"), { status: "violation" }]);
    expect(rows.find((row) => row.barangay === "Bagong Bayan")).toEqual({
      barangay: "Bagong Bayan", total: 12, atRisk: 5, forCompletion: 3, goodStanding: 4,
    });
    expect(rows.map((row) => row.barangay).sort()).toEqual(
      ["Abo-abo", "Alitap", "Baao", "Bagong Bayan", "Bato", "Polo"]);
  });
  test("an unknown status counts toward the total but no segment", () => {
    const [row] = countStatusesByBarangay([record("Polo", "violation"), record("Polo", undefined)]);
    expect(row).toEqual({ barangay: "Polo", total: 2, atRisk: 1, forCompletion: 0, goodStanding: 0 });
  });
});

describe("rankBarangaysByNeedsAssistance", () => {
  const ranked = rankBarangaysByNeedsAssistance(countStatusesByBarangay(records),
    ["Polo", "Tapucan", "Abo-abo", "Santol", "", "Tapucan"]);

  test("sorts by Needs Assistance share, then higher count, then name", () => {
    expect(ranked.surveyed.map((row) => row.barangay)).toEqual(
      // 50% (2 of 4), 50% (1 of 2), 42%, 33% (1 of 3) twice by name, 0%.
      ["Alitap", "Abo-abo", "Bagong Bayan", "Baao", "Bato", "Polo"]);
  });

  test("percentages are the barangay's own share, rounded to whole percent", () => {
    const bagong = ranked.surveyed.find((row) => row.barangay === "Bagong Bayan");
    expect(bagong.percent).toEqual({ needsAssistance: 42, forCompliance: 25, goodStanding: 33 });
    expect(bagong.share).toBeCloseTo(5 / 12, 10);
    // Bar widths are exact, so a bar always fills 100% even when labels add up to 99 or 101.
    expect(bagong.width.needsAssistance + bagong.width.forCompliance + bagong.width.goodStanding)
      .toBeCloseTo(100, 10);
    const baao = ranked.surveyed.find((row) => row.barangay === "Baao");
    expect(baao.percent).toEqual({ needsAssistance: 33, forCompliance: 33, goodStanding: 33 });
  });

  test("barangays with no surveyed households come separately, by name, without a percentage", () => {
    expect(ranked.noSurvey).toEqual(["Santol", "Tapucan"]);
  });

  test("a row with a zero total is never ranked as 0%", () => {
    const result = rankBarangaysByNeedsAssistance(
      [{ barangay: "Polo", total: 0, atRisk: 0, forCompletion: 0, goodStanding: 0 }], []);
    expect(result.surveyed).toEqual([]);
    expect(result.noSurvey).toEqual(["Polo"]);
  });

  test("does not change the rows it is given", () => {
    const input = countStatusesByBarangay(records);
    const copy = JSON.parse(JSON.stringify(input));
    rankBarangaysByNeedsAssistance(input, []);
    expect(input).toEqual(copy);
  });
});

test("label reads share, then count of that barangay's households", () => {
  expect(needsAssistanceLabel({ atRisk: 5, total: 12 })).toBe("42% · 5 of 12 households");
  expect(needsAssistanceLabel({ atRisk: 1, total: 1 })).toBe("100% · 1 of 1 household");
  expect(NO_SURVEY_LABEL).toBe("No survey yet");
});
