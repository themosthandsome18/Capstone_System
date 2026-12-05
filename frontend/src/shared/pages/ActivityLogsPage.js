import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FiActivity, FiRefreshCw } from "react-icons/fi";

import { apiRequest, buildQueryString } from "../apiClient";
import TablePagination, { usePagination } from "../../tourism/components/TablePagination";
import "./ActivityLogsPage.css";


const actionOptions = [
  { value: "", label: "All Actions" },
  { value: "create", label: "Created" },
  { value: "update", label: "Updated" },
  { value: "delete", label: "Deleted" },
];

// Sanitation pages on the server (GET /activity-logs/?page=&page_size=); Tourism keeps its
// browser paging of the newest 150 rows, unchanged.
export const SERVER_PAGE_SIZES = [10, 25, 50];
const EMPTY_TOTALS = { create: 0, update: 0, delete: 0 };


/** Page buttons to show: first, current ±1 and last, with "…" for each gap. */
export function pageItems(current, last) {
  const pages = new Set([1, last, current - 1, current, current + 1]);
  const sorted = [...pages].filter((page) => page >= 1 && page <= last).sort((a, b) => a - b);
  const items = [];
  sorted.forEach((page, index) => {
    if (index > 0 && page - sorted[index - 1] > 1) items.push(`gap-${page}`);
    items.push(page);
  });
  return items;
}


function ActivityLogsPage({ module }) {
  const serverPaged = module === "sanitation";
  return serverPaged ? <ServerPagedActivityLogs module={module} /> : <BrowserPagedActivityLogs module={module} />;
}


function ActivityLogsLayout({ moduleLabel, onRefresh, summary, action, onActionChange, error, children, footer, tableClassName }) {
  return (
    <div className="activity-page">
      <header className="activity-header">
        <div>
          <h1>Activity Logs</h1>
          <p>{moduleLabel} module changes and recent staff actions</p>
        </div>

        <button type="button" className="activity-refresh" onClick={onRefresh}>
          <FiRefreshCw />
          Refresh
        </button>
      </header>

      <div className="activity-summary-grid">
        <ActivitySummary label="Created" value={summary.create} tone="create" />
        <ActivitySummary label="Updated" value={summary.update} tone="update" />
        <ActivitySummary label="Deleted" value={summary.delete} tone="delete" />
      </div>

      <section className="activity-table-card">
        <div className="activity-tools">
          <div className="activity-title">
            <FiActivity />
            <span>Recent Activity</span>
          </div>

          <select value={action} onChange={(event) => onActionChange(event.target.value)}>
            {actionOptions.map((option) => (
              <option key={option.value || "all"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>

        {error ? <p className="activity-error">{error}</p> : null}

        <div className="activity-table-wrap">
          <table className={tableClassName}>
            {children}
          </table>
        </div>

        {footer}
      </section>
    </div>
  );
}


function LogRows({ loading, rows, renderDate }) {
  if (loading) {
    return (
      <tr>
        <td colSpan="5" className="activity-empty">Loading activity logs...</td>
      </tr>
    );
  }
  if (!rows.length) {
    return (
      <tr>
        <td colSpan="5" className="activity-empty">No activity logs found.</td>
      </tr>
    );
  }
  return rows.map((log) => (
    <tr key={log.id}>
      <td>{renderDate(log.created_at)}</td>
      <td>
        <strong>{log.user_display}</strong>
        <small>{log.username || "deleted-user"}</small>
      </td>
      <td>
        <span className={`activity-action ${log.action}`}>
          {log.action_label}
        </span>
      </td>
      <td>{log.record_type}</td>
      <td>
        <strong>{log.record_label}</strong>
        {log.record_id ? <small>ID: {log.record_id}</small> : null}
      </td>
    </tr>
  ));
}


const tableHead = (
  <thead>
    <tr>
      <th>Date & Time</th>
      <th>User</th>
      <th>Action</th>
      <th>Record Type</th>
      <th>Record</th>
    </tr>
  </thead>
);


function ServerPagedActivityLogs({ module }) {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(SERVER_PAGE_SIZES[0]);
  const [data, setData] = useState({ count: 0, results: [], totals: EMPTY_TOTALS });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const request = useRef(0);

  const loadLogs = useCallback(async () => {
    const current = ++request.current;
    setLoading(true);
    setError("");
    try {
      const query = buildQueryString({ module, action, page, page_size: pageSize });
      const response = await apiRequest(`/activity-logs/${query}`);
      if (current !== request.current) return;
      const count = Number(response?.count) || 0;
      const lastPage = Math.max(1, Math.ceil(count / pageSize));
      if (page > lastPage) {
        // The page no longer exists (logs were removed, or the filter shrank): show the last page.
        setPage(lastPage);
        return;
      }
      setData({
        count,
        results: Array.isArray(response?.results) ? response.results : [],
        totals: { ...EMPTY_TOTALS, ...(response?.totals || {}) },
      });
    } catch (requestError) {
      if (current !== request.current) return;
      setError(requestError.message || "Unable to load activity logs.");
    } finally {
      if (current === request.current) setLoading(false);
    }
  }, [action, module, page, pageSize]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  const lastPage = Math.max(1, Math.ceil(data.count / pageSize));
  const footer = (
    <ActivityPager
      page={page}
      lastPage={lastPage}
      pageSize={pageSize}
      count={data.count}
      disabled={loading}
      onPage={setPage}
      onPageSize={(size) => {
        setPageSize(size);
        setPage(1);
      }}
    />
  );

  return (
    <ActivityLogsLayout
      moduleLabel="Sanitation"
      onRefresh={loadLogs}
      summary={data.totals}
      action={action}
      onActionChange={(value) => {
        setAction(value);
        setPage(1);
      }}
      error={error}
      footer={footer}
      tableClassName="activity-table-fixed"
    >
      <colgroup>
        <col className="activity-col-date" />
        <col className="activity-col-user" />
        <col className="activity-col-action" />
        <col className="activity-col-type" />
        <col className="activity-col-record" />
      </colgroup>
      {tableHead}
      <tbody>
        <LogRows loading={loading} rows={data.results} renderDate={renderTwoLineDateTime} />
      </tbody>
    </ActivityLogsLayout>
  );
}


export function ActivityPager({ page, lastPage, pageSize, count, disabled, onPage, onPageSize, ariaLabel = "Activity log pages" }) {
  const first = count ? (page - 1) * pageSize + 1 : 0;
  const last = Math.min(page * pageSize, count);
  return (
    <nav className="activity-pager" aria-label={ariaLabel}>
      <label className="activity-pager-size">
        <span>Rows per page</span>
        <select value={pageSize} onChange={(event) => onPageSize(Number(event.target.value))}>
          {SERVER_PAGE_SIZES.map((size) => (
            <option key={size} value={size}>{size}</option>
          ))}
        </select>
      </label>
      <p className="activity-pager-range" aria-live="polite">
        {first}–{last} of {count}
      </p>
      <div className="activity-pager-buttons">
        <button type="button" aria-label="Previous page" disabled={disabled || page <= 1} onClick={() => onPage(page - 1)}>
          ‹
        </button>
        {pageItems(page, lastPage).map((item) => (
          typeof item === "number" ? (
            <button
              key={item}
              type="button"
              aria-label={`Page ${item}`}
              aria-current={item === page ? "page" : undefined}
              className={item === page ? "is-current" : undefined}
              disabled={disabled}
              onClick={() => onPage(item)}
            >
              {item}
            </button>
          ) : (
            <span key={item} className="activity-pager-gap" aria-hidden="true">…</span>
          )
        ))}
        <button type="button" aria-label="Next page" disabled={disabled || page >= lastPage} onClick={() => onPage(page + 1)}>
          ›
        </button>
      </div>
    </nav>
  );
}


function BrowserPagedActivityLogs({ module }) {
  const [action, setAction] = useState("");
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // The tourism page pages in the browser. The cards below count ALL the logs, not the page.
  const pagination = usePagination(logs, `${module}|${action}`);

  const summary = useMemo(() => {
    return logs.reduce(
      (totals, log) => ({
        create: totals.create + (log.action === "create" ? 1 : 0),
        update: totals.update + (log.action === "update" ? 1 : 0),
        delete: totals.delete + (log.action === "delete" ? 1 : 0),
      }),
      { create: 0, update: 0, delete: 0 }
    );
  }, [logs]);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const query = buildQueryString({
        module,
        action,
        limit: 150,
      });
      const response = await apiRequest(`/activity-logs/${query}`);
      setLogs(response);
    } catch (requestError) {
      setError(requestError.message || "Unable to load activity logs.");
    } finally {
      setLoading(false);
    }
  }, [action, module]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <ActivityLogsLayout
      moduleLabel={module === "sanitation" ? "Sanitation" : "Tourism"}
      onRefresh={loadLogs}
      summary={summary}
      action={action}
      onActionChange={setAction}
      error={error}
      footer={<TablePagination pagination={pagination} idPrefix="activity" />}
    >
      {tableHead}
      <tbody>
        <LogRows loading={loading} rows={pagination.visibleRows} renderDate={formatDateTime} />
      </tbody>
    </ActivityLogsLayout>
  );
}


function ActivitySummary({ label, value, tone }) {
  return (
    <section className={`activity-summary-card ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </section>
  );
}


function formatDateTime(value) {
  if (!value) {
    return "--";
  }

  return new Intl.DateTimeFormat("en-PH", {
    month: "short",
    day: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}


// "Nov 30, 2026" over "01:24 AM", in Philippine time.
const DATE_PART = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "Asia/Manila" });
const TIME_PART = new Intl.DateTimeFormat("en-US", { hour: "2-digit", minute: "2-digit", hour12: true, timeZone: "Asia/Manila" });

export function renderTwoLineDateTime(value) {
  if (!value) {
    return "--";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "--";
  }
  return (
    <span className="activity-datetime">
      <span className="activity-date">{DATE_PART.format(date)}</span>
      <span className="activity-time">{TIME_PART.format(date)}</span>
    </span>
  );
}


export default ActivityLogsPage;
