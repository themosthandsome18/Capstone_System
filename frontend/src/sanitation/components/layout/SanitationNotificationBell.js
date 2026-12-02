import { useCallback, useEffect, useRef, useState } from "react";
import {
  FiAlertTriangle,
  FiBell,
  FiBriefcase,
  FiCheck,
  FiHome,
  FiMessageSquare,
  FiX,
} from "react-icons/fi";
import { useNavigate } from "react-router-dom";

import { getStoredAuthToken } from "../../../shared/apiClient";
import { timeAgo } from "../../../tourism/utils/timeAgo";
import { useVisibleInterval } from "../../../tourism/utils/useVisibleInterval";
import {
  deleteSanitationNotification,
  fetchSanitationNotifications,
  markAllSanitationNotificationsRead,
  markSanitationNotificationRead,
} from "../../services/sanitationApi";
import "./SanitationNotificationBell.css";

// The badge asks the cheapest question (one row, plus the unread count) once a minute, with the same
// scheduler the Tourism bell uses: never overlapping, paused while the tab is hidden, asked again at
// once when it comes back. The list itself (30 rows) is asked only when the panel is opened.
export const SANITATION_BELL_POLL_MS = 60 * 1000;
export const SANITATION_BELL_LIST_LIMIT = 30;

export function badgeText(count) {
  return count > 99 ? "99+" : String(count);
}

// The colour and icon of a notice, from what the server says it is about: its related_model (the
// violation alert has its own type, and is about an establishment). Only a notice without a
// related_model (an older answer) falls back to the N1 titles.
const KIND_BY_MODEL = {
  SanitaryComplaint: "report",
  HouseholdSurveyDay: "household",
  SanitaryEstablishment: "establishment",
};
const KIND_BY_TITLE = [
  [/^New community report/, "report"],
  [/^Households surveyed/, "household"],
  [/^(New establishment|Establishment archived|Establishment restored)/, "establishment"],
];

export function noticeKind(item) {
  const title = String(item?.title || "");
  if (item?.notification_type === "violation_alert") return "violation";
  if (item?.related_model) return KIND_BY_MODEL[item.related_model] || "other";
  if (/^Sanitary Violation/.test(title)) return "violation";
  const match = KIND_BY_TITLE.find(([pattern]) => pattern.test(title));
  return match ? match[1] : "other";
}

const KIND_ICONS = {
  violation: FiAlertTriangle,
  report: FiMessageSquare,
  household: FiHome,
  establishment: FiBriefcase,
  other: FiBell,
};

const ESTABLISHMENT_MODELS = ["SanitaryEstablishment", "SanitaryEnforcementStage"];
const PAGE_BY_MODEL = {
  SanitaryComplaint: "/sanitation/complaints",
  HouseholdSurveyDay: "/sanitation/households",
  SanitaryPermitRenewal: "/sanitation/renewals",
  StaffAccount: "/sanitation/staff",
};

// The notice's own path, kept only when it is a page of this app. The violation and due notices point
// at /sanitation/establishments/<id>, which is not a route of the web app: open that record's detail
// view instead.
function safeActionUrl(item) {
  const url = String(item?.action_url || "");
  if (!/^\/sanitation(\/|\?|$)/.test(url)) return "";
  const legacy = url.match(/^\/sanitation\/establishments\/(\d+)\/?$/);
  if (legacy) return `/sanitation/establishments?establishment=${legacy[1]}`;
  if (/^\/sanitation\/establishments\/./.test(url)) return "";
  return url;
}

// Where a notice leads inside the Sanitation app, or "" when nowhere: decided by related_model and
// related_object_id (an establishment opens its detail view, ?establishment=<id>); a notice whose model
// has no page of its own (an inspection) or that has no related_model uses its own safe path.
export function noticeTarget(item) {
  const model = item?.related_model;
  const id = item?.related_object_id;
  if (ESTABLISHMENT_MODELS.includes(model) && id) {
    return `/sanitation/establishments?establishment=${encodeURIComponent(id)}`;
  }
  if (PAGE_BY_MODEL[model]) return PAGE_BY_MODEL[model];
  return safeActionUrl(item);
}

function unreadOf(answer) {
  return Number(answer?.module_unread_count ?? answer?.unread_count) || 0;
}

function isOnline() {
  return typeof navigator === "undefined" || navigator.onLine !== false;
}

function SanitationNotificationBell() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState([]);
  const [unread, setUnread] = useState(0);
  const [listState, setListState] = useState("idle"); // idle | loading | ready | error
  const [problem, setProblem] = useState("");
  const rootRef = useRef(null);
  const buttonRef = useRef(null);
  const panelRef = useRef(null);
  const mounted = useRef(true);
  // Bumped by everything the person does: an answer to a request made BEFORE that must not put back
  // what they just did.
  const changes = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const poll = useCallback(async () => {
    const token = getStoredAuthToken();
    if (!token || !isOnline()) return;
    const startedAt = changes.current;
    const answer = await fetchSanitationNotifications(1);
    // Only an answer that still belongs to the state it was asked from: the same session, and nothing
    // done by the person since (a late poll never undoes a mark-read).
    if (!mounted.current || getStoredAuthToken() !== token || changes.current !== startedAt) return;
    setUnread(unreadOf(answer));
  }, []);

  const loadList = useCallback(async () => {
    const token = getStoredAuthToken();
    if (!token) return;
    const startedAt = changes.current;
    setListState((state) => (state === "ready" ? state : "loading"));
    try {
      const answer = await fetchSanitationNotifications(SANITATION_BELL_LIST_LIMIT);
      if (!mounted.current || getStoredAuthToken() !== token) return;
      if (changes.current !== startedAt) {
        loadAgain.current(); // something was done meanwhile: ask again rather than show an older list
        return;
      }
      setItems(Array.isArray(answer?.results) ? answer.results : []);
      setUnread(unreadOf(answer));
      setListState("ready");
    } catch (error) {
      if (!mounted.current || getStoredAuthToken() !== token) return;
      setListState("error");
    }
  }, []);

  const loadAgain = useRef(loadList);
  loadAgain.current = loadList;

  useEffect(() => {
    poll().catch(() => {});
  }, [poll]);
  useVisibleInterval(poll, SANITATION_BELL_POLL_MS);

  // Back online: ask at once.
  useEffect(() => {
    const again = () => {
      poll().catch(() => {});
    };
    window.addEventListener("online", again);
    return () => window.removeEventListener("online", again);
  }, [poll]);

  const close = useCallback((returnFocus) => {
    setOpen(false);
    if (returnFocus && buttonRef.current) buttonRef.current.focus();
  }, []);

  // A press outside closes it; Escape closes it and gives the focus back to the bell.
  useEffect(() => {
    if (!open) return undefined;
    const outside = (event) => {
      if (rootRef.current && !rootRef.current.contains(event.target)) close(false);
    };
    const escape = (event) => {
      if (event.key === "Escape") close(true);
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open, close]);

  useEffect(() => {
    if (open && panelRef.current) panelRef.current.focus();
  }, [open]);

  function toggle() {
    const next = !open;
    setOpen(next);
    setProblem("");
    if (next) loadList();
  }

  function put(item, patch) {
    setItems((current) => current.map((entry) => (entry.id === item.id ? { ...entry, ...patch } : entry)));
  }

  function openItem(item) {
    close(false);
    if (!item.is_read) {
      changes.current += 1;
      put(item, { is_read: true });
      setUnread((count) => Math.max(0, count - 1));
      markSanitationNotificationRead(item.id).catch(() => {
        if (!mounted.current) return;
        changes.current += 1;
        put(item, { is_read: false }); // the server did not take it: it is unread again
        setUnread((count) => count + 1);
      });
    }
    const target = noticeTarget(item);
    if (target) navigate(target);
  }

  async function remove(item) {
    changes.current += 1;
    setProblem("");
    const index = items.findIndex((entry) => entry.id === item.id);
    setItems((current) => current.filter((entry) => entry.id !== item.id));
    if (!item.is_read) setUnread((count) => Math.max(0, count - 1));
    try {
      await deleteSanitationNotification(item.id);
    } catch (error) {
      if (!mounted.current) return;
      if (error?.status === 404) return; // already gone: that is what was asked for
      changes.current += 1;
      setItems((current) => {
        const back = [...current];
        back.splice(Math.min(Math.max(index, 0), back.length), 0, item);
        return back;
      });
      if (!item.is_read) setUnread((count) => count + 1);
      setProblem("That notification could not be removed. Try again.");
    }
  }

  async function markAllRead() {
    const before = items;
    const unreadBefore = unread;
    changes.current += 1;
    setProblem("");
    setItems((current) => current.map((entry) => ({ ...entry, is_read: true })));
    setUnread(0);
    try {
      await markAllSanitationNotificationsRead();
    } catch (error) {
      if (!mounted.current) return;
      changes.current += 1;
      setItems(before);
      setUnread(unreadBefore);
      setProblem("The notifications could not be marked as read. Try again.");
    }
  }

  const now = Date.now();
  const label = unread > 0 ? `Notifications, ${unread} unread` : "Notifications";

  return (
    <div className="san-notif" ref={rootRef}>
      <button
        type="button"
        ref={buttonRef}
        className="san-notif-button"
        title="Notifications"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={toggle}
      >
        <FiBell aria-hidden="true" />
        {unread > 0 ? (
          <span className="san-notif-badge" data-testid="san-notif-badge" aria-hidden="true">
            {badgeText(unread)}
          </span>
        ) : null}
      </button>

      {open ? (
        <div
          className="san-notif-panel"
          role="dialog"
          aria-label="Notifications"
          tabIndex={-1}
          ref={panelRef}
        >
          <div className="san-notif-head">
            <h3>Notifications</h3>
            <button type="button" className="san-notif-mark-all" onClick={markAllRead} disabled={unread === 0}>
              <FiCheck size={14} aria-hidden="true" /> Mark all read
            </button>
          </div>

          {problem ? (
            <p className="san-notif-problem" role="alert">
              {problem}
            </p>
          ) : null}

          {listState === "idle" || listState === "loading" ? (
            <p className="san-notif-empty">Loading…</p>
          ) : listState === "error" && !items.length ? (
            <div className="san-notif-empty" role="status">
              <p>The notifications could not be loaded.</p>
              <button type="button" className="san-notif-retry" onClick={loadList}>
                Retry
              </button>
            </div>
          ) : items.length ? (
            <ul className="san-notif-list">
              {items.map((item) => {
                const kind = noticeKind(item);
                const Icon = KIND_ICONS[kind];
                return (
                  <li key={item.id} className={`san-notif-item${item.is_read ? "" : " unread"}`}>
                    <button type="button" className="san-notif-main" onClick={() => openItem(item)}>
                      <span className={`san-notif-icon is-${kind}`} data-kind={kind} aria-hidden="true">
                        <Icon size={16} />
                      </span>
                      <span className="san-notif-text">
                        <strong>{item.title}</strong>
                        <span className="san-notif-message">{item.message}</span>
                        <small>{timeAgo(item.created_at, now)}</small>
                      </span>
                      {item.is_read ? null : (
                        <>
                          <span className="san-notif-dot" aria-hidden="true" />
                          <span className="san-notif-sr">Unread</span>
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      className="san-notif-remove"
                      onClick={() => remove(item)}
                      aria-label={`Remove notification: ${item.title}`}
                      title="Remove"
                    >
                      <FiX size={14} aria-hidden="true" />
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="san-notif-empty">
              <FiBell size={22} aria-hidden="true" />
              <p>No notifications yet</p>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

export default SanitationNotificationBell;
