/**
 * Assigned inspections (owner request before the defense): the server tells the assigned inspector.
 * The schedule keeps the inspector's display name; the page also sends the picker's id for that name
 * (only when exactly one listed inspector has it) so the server can settle a name two accounts share.
 */
import { inspectorIdFor } from "./ComplaintsManagement";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "tester" } }) }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => ({}) }));

const INSPECTORS = [
  { id: 1, name: "Ana Reyes" },
  { id: 2, name: "Ben Cruz" },
  { id: 3, name: "Sam Twin" },
  { id: 4, name: "Sam Twin" },
];

test("the picker's id is sent for a name exactly one inspector has", () => {
  expect(inspectorIdFor("Ana Reyes", INSPECTORS)).toBe(1);
  expect(inspectorIdFor("Ben Cruz", INSPECTORS)).toBe(2);
});

test("no id for a shared, unknown or empty name (the server then tells nobody rather than guess)", () => {
  expect(inspectorIdFor("Sam Twin", INSPECTORS)).toBeUndefined();
  expect(inspectorIdFor("Insp. R. Dela Pena", INSPECTORS)).toBeUndefined();
  expect(inspectorIdFor("", INSPECTORS)).toBeUndefined();
  expect(inspectorIdFor("Ana Reyes", undefined)).toBeUndefined();
});
