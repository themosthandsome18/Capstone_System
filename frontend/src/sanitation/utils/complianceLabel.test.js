import { complianceLabel } from "./complianceLabel";

test.each([
  ["violation", "Violation", "Non-Compliant"],
  ["good_standing", "outdated", "Good Standing"],
  ["for_completion", "", "For Completion"],
  ["not_yet_inspected", "", "Not Yet Inspected"],
  ["upcoming", "", "Upcoming"],
  ["no_permit", "", "No Permit"],
  ["", "Violation", "Non-Compliant"],
  ["unknown", "Recorded value", "Recorded value"],
])("inspection compliance %s displays %s as %s", (code, fallback, expected) => {
  expect(complianceLabel(code, fallback)).toBe(expected);
});
