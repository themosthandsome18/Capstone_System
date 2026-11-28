import { useEffect, useRef } from "react";
import { useAuth } from "../../auth/AuthContext";
import { getStoredAuthToken } from "../../shared/apiClient";
import { useSanitationData } from "./SanitationDataContext";

// About six GETs per minute per visible tab: three endpoints every 30 s.
export const AUTO_REFRESH_INTERVAL_MS = 30000;
// A batch that takes longer is aborted and counted as a background failure.
export const AUTO_REFRESH_TIMEOUT_MS = 20000;
// Reactivating a page refreshes at once unless data arrived this recently
// (for example the bootstrap that has just finished).
export const AUTO_REFRESH_RECENT_SYNC_MS = 5000;

function pageVisible() {
  return typeof document === "undefined" || document.visibilityState !== "hidden";
}

function networkOnline() {
  return typeof navigator === "undefined" || navigator.onLine !== false;
}

// Outside an AuthProvider (isolated page tests) nobody is signed in, so the
// scheduler stays off. useAuth always reads its context before it can throw.
function useSignedInUser() {
  try {
    return useAuth()?.user || null;
  } catch {
    return null;
  }
}

/**
 * Quiet background refresh of establishments, inspections and dashboard data
 * while an eligible Sanitation page is active, visible, online and signed in.
 * One batch at a time; extra triggers while one runs are coalesced into a
 * single follow-up. Hiding the page, going offline, deactivating the page,
 * unmounting or a session change aborts the batch and stops the timer.
 */
export default function useSanitationAutoRefresh(enabled, { keys } = {}) {
  const { refreshCoreInBackground, getLastCoreSyncAt } = useSanitationData();
  const authenticated = Boolean(useSignedInUser());
  const refreshRef = useRef(refreshCoreInBackground);
  const lastSyncRef = useRef(getLastCoreSyncAt);
  refreshRef.current = refreshCoreInBackground;
  lastSyncRef.current = getLastCoreSyncAt;
  // Which lists this page needs; all three when not given.
  const keysKey = keys && keys.length ? keys.join(",") : "";
  const available = typeof refreshCoreInBackground === "function";

  useEffect(() => {
    if (!enabled || !authenticated || !available) return undefined;
    const requestedKeys = keysKey ? keysKey.split(",") : undefined;
    const session = getStoredAuthToken();
    if (!session) return undefined;

    let disposed = false;
    let timer = null;
    let controller = null;
    let running = false;
    let rerun = false;
    let generation = 0;

    const sessionCurrent = () => getStoredAuthToken() === session;
    const eligible = () => !disposed && pageVisible() && networkOnline() && sessionCurrent();

    function clearTimer() {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
    }

    function schedule(delay = AUTO_REFRESH_INTERVAL_MS) {
      clearTimer();
      if (eligible()) {
        timer = setTimeout(() => {
          timer = null;
          run();
        }, Math.max(0, delay));
      }
    }

    // Abort the batch in flight and forget any pending follow-up.
    function cancel() {
      clearTimer();
      generation += 1;
      rerun = false;
      running = false;
      if (controller) {
        controller.abort();
        controller = null;
      }
    }

    async function run() {
      if (!eligible()) return;
      if (running) {
        rerun = true;
        return;
      }
      clearTimer();
      running = true;
      const myGeneration = ++generation;
      const batchController = new AbortController();
      controller = batchController;
      const timeout = setTimeout(() => batchController.abort(), AUTO_REFRESH_TIMEOUT_MS);
      try {
        await refreshRef.current({
          signal: batchController.signal,
          isCurrent: () => myGeneration === generation && eligible(),
          ...(requestedKeys ? { keys: requestedKeys } : {}),
        });
      } catch {
        // The provider reports failures in its background status.
      } finally {
        clearTimeout(timeout);
        if (myGeneration === generation) {
          controller = null;
          running = false;
          batchController.abort(); // release any request still outstanding
          if (rerun) {
            rerun = false;
            run();
          } else {
            schedule();
          }
        }
      }
    }

    function onVisibilityChange() {
      if (pageVisible()) run();
      else cancel();
    }

    function onOnline() { run(); }
    function onOffline() { cancel(); }
    function onSessionChange() {
      if (!sessionCurrent()) cancel();
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    window.addEventListener("capstone-auth-changed", onSessionChange);
    window.addEventListener("storage", onSessionChange);

    const age = Date.now() - (lastSyncRef.current?.(requestedKeys) || 0);
    if (age >= AUTO_REFRESH_RECENT_SYNC_MS) run();
    else schedule(AUTO_REFRESH_INTERVAL_MS - age);

    return () => {
      disposed = true;
      cancel();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("capstone-auth-changed", onSessionChange);
      window.removeEventListener("storage", onSessionChange);
    };
  }, [enabled, authenticated, available, keysKey]);
}
