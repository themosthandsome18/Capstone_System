import { buildEstablishmentReport, recordedDate, recordedTimestamp, timestampMicroseconds, validateReportResponses } from "./establishmentReportData";
import fixture from "./establishmentReport.fixture.json";
const data = () => validateReportResponses(fixture.establishments, fixture.inspections, fixture.renewals);

test("timezone normalization keeps six digits and rejects invalid ordering metadata",()=>{
 expect(timestampMicroseconds("2026-03-01T10:00:00.123457+08:00") - timestampMicroseconds("2026-03-01T02:00:00.123456Z")).toBe(BigInt(1));
 expect(timestampMicroseconds("2026-02-30T02:00:00Z")).toBeNull();
 expect(timestampMicroseconds("2026-03-01T24:00:00Z")).toBeNull();
 expect(()=>validateReportResponses(fixture.establishments,[{id:1,establishment:1,is_draft:false,created_at:"2026-03-01T02:00:00Z"}],fixture.renewals)).toThrow(/ordering metadata/);
});
test("inspection date outranks timestamps; equal timestamps use numeric ID",()=>{
 const rows=[2,10,99].map(id=>({id,establishment:1,is_draft:false,inspection_date:id===99?"2026-02-28":"2026-03-01",finalized_at:id===99?"2026-06-01T02:00:00Z":"2026-03-01T02:00:00Z"}));
 expect(buildEstablishmentReport({...data(),inspections:rows},"1").navigationInspections.map(r=>r.id)).toEqual([99,2,10]);
});

test("navigation is oldest-to-newest using full microseconds and coalesced legacy time without changing print order",()=>{
 const rows=[
  {id:9,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:"2026-03-01T02:00:00.123457Z"},
  {id:10,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:null,created_at:"2026-03-01T10:00:00.123456+08:00"},
  {id:8,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:"2026-03-01T02:00:00.123457Z"},
 ];
 const report=buildEstablishmentReport({...data(),inspections:rows},"1");
 expect(report.navigationInspections?.map(r=>r.id)).toEqual([10,8,9]);
 expect(report.inspections.map(r=>r.id)).toEqual([8,9,10]);
});
test("ID filtering separates duplicate business names and sorts dates with deterministic ID ties", () => {
  const before = JSON.stringify(fixture);
  const report = buildEstablishmentReport(data(), "1");
  expect(report.inspections.map((row) => row.id)).toEqual([10,11,12,13]);
  expect(report.renewals.map((row) => row.id)).toEqual([90,91,92]);
  expect(report.drafts).toBe(1); expect(report.unknownFinalization).toBe(1);
  expect(buildEstablishmentReport(data(), "2").inspections.map((r)=>r.id)).toEqual([22]);
  expect(buildEstablishmentReport(data(), "999")).toBeNull();
  expect(buildEstablishmentReport(data(), "")).toBeNull();
  expect(JSON.stringify(fixture)).toBe(before);
});
test("dates are literal and missing/invalid dates never use expiry or modification fallbacks", () => {
  expect(recordedDate("2026-01-01")).toBe("2026-01-01");
  expect(recordedDate(null)).toBe("Not recorded");
  expect(recordedDate("2026-02-30")).toMatch(/Unrecognized/);
  expect(recordedTimestamp("2026-01-01T03:00:00+08:00")).toBe("2026-01-01T03:00:00+08:00");
  expect(recordedTimestamp(undefined)).toBe("Not recorded");
  expect(recordedTimestamp("2026-02-30T03:00:00Z")).toMatch(/Unrecognized/);
});
test("all returned related records are retained without a frontend row limit", () => {
  const rows=Array.from({length:79},(_,index)=>({id:1000+index,establishment:1,is_draft:false,inspection_date:"2026-01-01"}));
  expect(buildEstablishmentReport({...data(),inspections:rows},"1").inspections).toHaveLength(79);
});
test.each([
 [{results:fixture.establishments,next:"/page2"},fixture.inspections,fixture.renewals],
 [fixture.establishments,{results:fixture.inspections,next:null},fixture.renewals],
 [fixture.establishments,fixture.inspections,{rows:fixture.renewals.rows,next:"/page2"}],
 [fixture.establishments,fixture.inspections,null],
 [fixture.establishments,fixture.inspections,"unsupported"],
 [fixture.establishments,[{id:1,establishment:null}],fixture.renewals],
 [fixture.establishments,[{id:1,establishment:1,checklist_items:{}}],fixture.renewals],
 [[fixture.establishments[0],fixture.establishments[0]],fixture.inspections,fixture.renewals],
])("incomplete or paginated response %#: rejected rather than printed as complete", (est,ins,ren)=>{
 expect(()=>validateReportResponses(est,ins,ren)).toThrow();
});
