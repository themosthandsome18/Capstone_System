// Applied Reports filters, compared by meaning: include_questions defaults to
// on at the server, so its explicit "true" and its absence are the same request.
export function reportParamsKey(params) {
  return JSON.stringify(Object.entries(params || {})
    .filter(([key, value]) => !(key === "include_questions" && (value === true || value === "true")))
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
}

export function sameReportParams(a, b) {
  return reportParamsKey(a) === reportParamsKey(b);
}
