import { useId, useState } from "react";
import "./BarangayListControls.css";

// Shared by the Household Records "High Risk Households by Barangay" panel and the Household
// Report "Sanitation Infrastructure by Barangay" table (R1b):
// - surveyed barangays are paged 10 at a time on screen; every row stays in the document with
//   `brgy-off-page` on the rows of other pages, so print shows them all;
// - barangays with no survey are one collapsed block of chips; print shows them on one line.

export const BARANGAY_PAGE_SIZE = 10;
export const OFF_PAGE_CLASS = "brgy-off-page";

/**
 * The current page of `count` rows. It returns to page 1 whenever `resetKey` changes (a new sort
 * or filter) and is clamped to the last page when rows disappear.
 */
export function useBarangayPage(count, resetKey, pageSize = BARANGAY_PAGE_SIZE) {
  const [state, setState] = useState({ key: resetKey, page: 1 });
  // Remember every key change (not just compare with the key of the last page click): otherwise
  // A -> B -> A would bring back the page last chosen under A.
  if (state.key !== resetKey) setState({ key: resetKey, page: 1 });
  const pageCount = Math.max(1, Math.ceil(count / pageSize));
  const requested = state.key === resetKey ? state.page : 1;
  const page = Math.min(Math.max(1, requested), pageCount);
  return {
    page,
    pageCount,
    pageSize,
    total: count,
    isOnPage: (index) => index >= (page - 1) * pageSize && index < page * pageSize,
    setPage: (next) => setState({ key: resetKey, page: next }),
  };
}

export function BarangayPager({ pager, label = "Barangay" }) {
  const { page, pageCount, pageSize, total, setPage } = pager;
  if (!total) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return (
    <nav className="brgy-pager brgy-screen-only" aria-label={`${label} pages`}>
      <span aria-live="polite">Showing {from}–{to} of {total}</span>
      {pageCount > 1 ? (
        <span className="brgy-pager-buttons">
          <button type="button" onClick={() => setPage(page - 1)} disabled={page <= 1}
            aria-label={`Previous page of barangays (page ${page} of ${pageCount} shown)`}>
            Previous
          </button>
          <button type="button" onClick={() => setPage(page + 1)} disabled={page >= pageCount}
            aria-label={`Next page of barangays (page ${page} of ${pageCount} shown)`}>
            Next
          </button>
        </span>
      ) : null}
    </nav>
  );
}

export function NoSurveyBarangays({ names, onSelect }) {
  const [expanded, setExpanded] = useState(false);
  const listId = useId();
  if (!names.length) return null;
  const count = `${names.length} barangay${names.length === 1 ? "" : "s"} with no survey yet`;
  return (
    <div className="brgy-no-survey">
      <div className="brgy-no-survey-head brgy-screen-only">
        <span>{count}</span>
        <button type="button" className="brgy-no-survey-toggle" aria-expanded={expanded}
          aria-controls={listId} aria-label={`${expanded ? "Hide" : "Show"} the ${count}`}
          onClick={() => setExpanded((value) => !value)}>
          {expanded ? "Hide" : "Show"}
        </button>
      </div>
      <div id={listId} className="brgy-no-survey-chips brgy-screen-only" hidden={!expanded}>
        {expanded ? names.map((name) => (
          <button type="button" key={name} className="brgy-chip" aria-label={`Filter by Brgy. ${name}`}
            onClick={() => onSelect(name)}>
            {name}
          </button>
        )) : null}
      </div>
      <p className="brgy-print-only">No survey yet: {names.join(", ")}</p>
    </div>
  );
}
