// Archive instead of delete (backend 0087). An archived establishment keeps all its records
// and stays viewable, but it is read-only and left out of current lists and counts.

export const ARCHIVE_VIEWS = [
  { value: "active", label: "Active" },
  { value: "archived", label: "Archived" },
  { value: "all", label: "All" },
];

export const ARCHIVED_READ_ONLY_MESSAGE =
  "This establishment is archived, so it cannot be changed. Its records stay viewable. Restore it first to make changes.";

// Only these staff access levels may archive or restore (backend rule).
const ARCHIVE_ACCESS = new Set(["admin", "head", "manager"]);

export function isArchived(establishment) {
  return Boolean(establishment?.is_archived);
}

/** Establishments for current lists and counts: archived ones left out. */
export function currentEstablishments(establishments) {
  return (establishments || []).filter((item) => !isArchived(item));
}

export function matchesArchiveView(establishment, view) {
  if (view === "all") return true;
  return view === "archived" ? isArchived(establishment) : !isArchived(establishment);
}

export function canArchiveWith(access) {
  return ARCHIVE_ACCESS.has(access?.access);
}

const DATE = new Intl.DateTimeFormat("en-US", {
  month: "short", day: "numeric", year: "numeric", timeZone: "Asia/Manila",
});

/** "Archived Nov 30, 2026 by Sol Staff · reason" (parts left out when unknown). */
export function archivedLine(establishment) {
  if (!isArchived(establishment)) return "";
  const date = establishment.archived_at ? new Date(establishment.archived_at) : null;
  let line = "Archived";
  if (date && !Number.isNaN(date.getTime())) line += ` ${DATE.format(date)}`;
  if (establishment.archived_by_name) line += ` by ${establishment.archived_by_name}`;
  if (establishment.archive_reason) line += ` · ${establishment.archive_reason}`;
  return line;
}
