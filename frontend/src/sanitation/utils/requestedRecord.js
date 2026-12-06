/** The record id a link asked a page to open, e.g. "?household=12" -> "12" (null when there is none). */
export function requestedRecordId(name) {
  if (typeof window === "undefined") return null;
  const value = new URLSearchParams(window.location.search).get(name);
  return value ? value : null;
}
