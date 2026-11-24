import { newestInspectionFirst, basePayload, capturedCatalogueMatches } from "./inspectionWorkflow";
const row = (id, fields = {}) => ({ id, inspection_date: "2026-01-01", created_at: "2026-01-01T00:00:00.123456Z", finalized_at: null, ...fields });
test("inspection date precedes finalization time", () => {
  expect([row(1), row(2, { inspection_date: "2025-12-31", finalized_at: "2026-02-01T00:00:00Z" })].sort(newestInspectionFirst).map(r => r.id)).toEqual([1,2]);
});
test("microseconds precede numeric IDs", () => {
  expect([row(10),row(2,{ finalized_at: "2026-01-01T00:00:00.123457Z" })].sort(newestInspectionFirst).map(r=>r.id)).toEqual([2,10]);
});
test("equal instants with timezone offsets use numeric descending IDs", () => {
  expect([row(2),row(10,{ finalized_at: "2026-01-01T08:00:00.123456+08:00" })].sort(newestInspectionFirst).map(r=>r.id)).toEqual([10,2]);
});
test("legacy null finalization uses created_at, never a draft as a finalized base", () => {
  expect(newestInspectionFirst(row(2), row(10))).toBeGreaterThan(0);
  expect(basePayload({ base_inspection_id: null, base_inspection_known_empty: false })).toEqual({});
  expect(basePayload({ base_inspection_id: null, base_inspection_known_empty: true })).toEqual({ base_inspection_id: null });
});
test.each([[[2,"A",true]],[[1,"Renamed",true]],[[1,"A",true],[2,"B",true]],[]].map(requirements => [requirements]))("catalogue drift never silently accepted: %j", requirements => {
  expect(capturedCatalogueMatches({ expected_requirement_catalogue: { version:1, business_type_id:2, permit_size:"sp", requirements } },
    { requirements:[{requirement_id:1,name:"A"}] }, { business_type:2,permit_size:"sp" })).toBe(false);
});
