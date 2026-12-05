import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  createSanitationEstablishment,
  createSanitationInspection,
  createSanitationComplaint,
  createSanitationRenewal,
  deleteSanitationEstablishment,
  deleteSanitationInspection,
  deleteSanitationComplaint,
  deleteSanitationRenewal,
  fetchSanitationBootstrap,
  fetchSanitationDashboard,
  fetchSanitationEstablishments,
  fetchSanitationInspections,
  fetchSanitationComplaints,
  fetchSanitationPermits,
  fetchSanitationRenewals,
  fetchSanitationReports,
  fetchSanitationSubmissions,
  updateSanitationEstablishment,
  archiveSanitationEstablishment,
  unarchiveSanitationEstablishment,
  updateSanitationInspection,
  updateSanitationComplaint,
  updateSanitationRenewal,
  fetchHouseholdBootstrap,
  fetchHouseholdRecords,
  createHouseholdRecord,
  updateHouseholdRecord,
  deleteHouseholdRecord,
} from "../services/sanitationApi";
import { getStoredAuthToken } from "../../shared/apiClient";
import { reportParamsKey } from "./reportParams";

const SanitationDataContext = createContext(null);

// The three lists the background refresh owns. Every read of them and every
// local save takes a ticket from one counter; a response may only replace a
// key whose current value came from an older ticket. So a read that started
// before a save, a newer read, or another session can never roll data back.
const CORE_KEYS = ["establishments", "inspections", "dashboardData"];

function isPlainObject(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function hasSafeId(item) {
  return isPlainObject(item) && Number.isSafeInteger(item.id);
}

// Reports share the ticket counter, so saves and newer reads also win there.
const REPORT_KEY = "reportData";
const SAVE_KEYS = [...CORE_KEYS, REPORT_KEY];

const CORE_FETCHERS = {
  establishments: fetchSanitationEstablishments,
  inspections: fetchSanitationInspections,
  dashboardData: fetchSanitationDashboard,
};

// The whole batch is rejected unless every requested answer has the shape the
// screens rely on; a partial or malformed answer never replaces good data.
const CORE_VALIDATORS = {
  establishments: (value) => (Array.isArray(value) && value.every(hasSafeId)
    ? "" : "Incomplete establishment list received."),
  inspections: (value) => (Array.isArray(value) && value.every((item) =>
    hasSafeId(item) && Number.isSafeInteger(item.establishment) &&
    typeof item.is_draft === "boolean" && Array.isArray(item.checklist_items))
    ? "" : "Incomplete inspection list received."),
  dashboardData: (value) => (isPlainObject(value) && isPlainObject(value.summary)
    ? "" : "Incomplete dashboard data received."),
};

function validateReport(value) {
  return isPlainObject(value) && isPlainObject(value.summary) &&
    Array.isArray(value.byType) && Array.isArray(value.questionAnswers)
    ? "" : "Incomplete report data received.";
}

// Keep the existing reference when nothing changed, so memoized screens do
// not recompute every cycle.
function reuseIfEqual(current, next) {
  if (current === next) return current;
  try {
    return JSON.stringify(current) === JSON.stringify(next) ? current : next;
  } catch {
    return next;
  }
}

const initialBackgroundRefresh = { status: "idle", lastSuccessAt: null, error: "" };

const initialState = {
  businessTypes: [],
  establishments: [],
  inspections: [],
  dashboardData: null,
  permitData: null,
  renewalData: null,
  complaintData: null,
  submissionData: null,
  reportData: null,
  householdRecords: [],
  barangays: [],
  householdDashboardData: null,
  householdStatus: "idle",
  householdError: "",
  householdHasData: false,
};

// The list with this renewal replaced, or added where the server would order it.
function withRenewal(rows, record) {
  if (rows.some((row) => row.id === record.id)) {
    return rows.map((row) => (row.id === record.id ? { ...row, ...record } : row));
  }
  const order = (row) => `${row.expiration_date || ""} ${row.renewal_id || ""}`;
  return [...rows, record].sort((a, b) => order(a).localeCompare(order(b)));
}

export function SanitationDataProvider({ children }) {
  const [state, setState] = useState(initialState);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState("");
  // Background refresh status is deliberately separate from loading,
  // actionLoading and error: a quiet refresh never shows overlays or banners.
  const [backgroundRefresh, setBackgroundRefresh] = useState(initialBackgroundRefresh);

  const householdRequest = useRef(0);
  const aliveRef = useRef(true);
  const ticketRef = useRef(0);
  const publishedTicket = useRef({ establishments: 0, inspections: 0, dashboardData: 0, reportData: 0 });
  const bootstrapsInFlight = useRef(0);
  // Per list: when it was last published from the server, and where its
  // current value came from ("bootstrap", "list" endpoint, or a "local" save).
  const lastSyncAt = useRef({ establishments: 0, inspections: 0, dashboardData: 0 });
  const listSource = useRef({
    establishments: { source: "none", at: 0 },
    inspections: { source: "none", at: 0 },
    dashboardData: { source: "none", at: 0 },
  });
  const participantsRef = useRef(new Set());
  // Renewal list: only the newest read may publish, and none that a completed save has overtaken.
  const renewalReads = useRef(0);
  const renewalWrites = useRef(0);
  const renewalsLoaded = useRef(false);
  // The Reports filters last applied by an explicit report read; null until one.
  const reportParamsRef = useRef(null);

  useEffect(() => {
    aliveRef.current = true;
    return () => { aliveRef.current = false; };
  }, []);

  const beginRead = useCallback(() => ({ ticket: ++ticketRef.current, token: getStoredAuthToken() }), []);

  const sameSession = useCallback((read) => aliveRef.current && getStoredAuthToken() === read.token, []);

  const isNewest = useCallback((read, keys) =>
    keys.every((key) => read.ticket > publishedTicket.current[key]), []);

  const markPublished = useCallback((ticket, keys) => {
    keys.forEach((key) => { publishedTicket.current[key] = ticket; });
  }, []);

  const markListSource = useCallback((keys, source, at = Date.now()) => {
    keys.forEach((key) => {
      if (key in listSource.current) listSource.current[key] = { source, at };
      if (source !== "local" && key in lastSyncAt.current) lastSyncAt.current[key] = at;
    });
  }, []);

  // A completed local save is newer than any read already in flight.
  const markLocalWrite = useCallback((keys = SAVE_KEYS) => {
    markPublished(++ticketRef.current, keys);
  }, [markPublished]);

  // Pages can add one extra read to each background batch (for example the
  // Reports figures). It gets the batch's abort signal and isCurrent check.
  const registerBackgroundParticipant = useCallback((participant) => {
    participantsRef.current.add(participant);
    return () => { participantsRef.current.delete(participant); };
  }, []);

  // One coherent background batch of the requested list endpoints (all three
  // by default) plus any registered participants. The bootstrap loader is
  // never used here. Callers pass an abort signal and an isCurrent() check
  // owned by the scheduler.
  const refreshCoreInBackground = useCallback(async ({ signal, isCurrent, keys = CORE_KEYS } = {}) => {
    const current = () => !isCurrent || isCurrent();
    if (!aliveRef.current || !current()) return { status: "cancelled" };
    if (bootstrapsInFlight.current > 0) return { status: "skipped" };
    const read = beginRead();
    if (!read.token) return { status: "skipped" };
    const options = signal ? { signal } : undefined;

    async function runCore() {
      try {
        const values = await Promise.all(keys.map((key) => CORE_FETCHERS[key](options)));
        if (!current() || !sameSession(read)) return { status: "cancelled" };
        const invalid = keys.map((key, index) => CORE_VALIDATORS[key](values[index])).find(Boolean);
        if (invalid) throw new Error(invalid);
        if (!isNewest(read, keys)) return { status: "stale" };

        markPublished(read.ticket, keys);
        markListSource(keys, "list");
        setState((state) => keys.reduce((next, key, index) => ({
          ...next, [key]: reuseIfEqual(state[key], values[index]),
        }), state));
        return { status: "published" };
      } catch (requestError) {
        if (!current() || !sameSession(read)) return { status: "cancelled" };
        return { status: "failed", error: requestError };
      }
    }

    const participantRuns = [...participantsRef.current].map((participant) =>
      Promise.resolve()
        .then(() => participant({ signal, isCurrent: current }))
        .catch((error) => ({ status: "failed", error })));
    const [core, ...participants] = await Promise.all([runCore(), ...participantRuns]);
    if (core.status === "cancelled" || !current() || !sameSession(read)) return { status: "cancelled" };

    const failure = [core, ...participants].find((result) => result?.status === "failed");
    if (failure) {
      const message = failure.error?.message || "Background refresh failed.";
      setBackgroundRefresh((state) => ({ ...state, status: "error", error: message }));
    } else if (core.status === "published") {
      setBackgroundRefresh({ status: "idle", lastSuccessAt: lastSyncAt.current[keys[0]], error: "" });
    }
    return core;
  }, [beginRead, isNewest, markListSource, markPublished, sameSession]);

  // The oldest server sync time among the given lists.
  const getLastCoreSyncAt = useCallback((keys = CORE_KEYS) =>
    Math.min(...keys.map((key) => lastSyncAt.current[key] || 0)), []);

  const getCoreListSource = useCallback((key) => ({ ...listSource.current[key] }), []);

  const getReportParams = useCallback(() => reportParamsRef.current, []);

  // Publish a report read only when no newer report read or save has landed,
  // it belongs to this session, and the applied filters have not changed.
  const publishReport = useCallback((read, paramsKey, value) => {
    if (!sameSession(read) || !isNewest(read, [REPORT_KEY])) return false;
    if (paramsKey !== null && reportParamsKey(reportParamsRef.current) !== paramsKey) return false;
    markPublished(read.ticket, [REPORT_KEY]);
    setState((state) => ({ ...state, reportData: value }));
    return true;
  }, [isNewest, markPublished, sameSession]);

  // Reports figures for the last applied filters, as a background participant.
  const refreshReportInBackground = useCallback(async ({ signal, isCurrent } = {}) => {
    const current = () => !isCurrent || isCurrent();
    const params = reportParamsRef.current;
    if (!params || !aliveRef.current || !current()) return { status: "skipped" };
    const read = beginRead();
    if (!read.token) return { status: "skipped" };
    const paramsKey = reportParamsKey(params);
    try {
      const value = await fetchSanitationReports(params, signal ? { signal } : undefined);
      if (!current() || !sameSession(read)) return { status: "cancelled" };
      const invalid = validateReport(value);
      if (invalid) throw new Error(invalid);
      return publishReport(read, paramsKey, value) ? { status: "published" } : { status: "stale" };
    } catch (requestError) {
      if (!current() || !sameSession(read)) return { status: "cancelled" };
      return { status: "failed", error: requestError };
    }
  }, [beginRead, publishReport, sameSession]);

  // Reports figures for the remembered applied filters (none: the server default).
  const reloadRememberedReport = useCallback(() => {
    const read = beginRead();
    const params = reportParamsRef.current;
    const paramsKey = reportParamsKey(params);
    const request = params ? fetchSanitationReports(params) : fetchSanitationReports();
    return request.then((value) => { publishReport(read, paramsKey, value); return value; });
  }, [beginRead, publishReport]);

  // A complete snapshot owns readiness. Keep the last good snapshot while
  // reloading, but never let consumers treat stale or unavailable data as ready.
  // `quiet`: a background refresh after a save. The household data stays "success" (no
  // "Refreshing..." notice, editing stays enabled) and a failure keeps what is shown.
  const reloadHouseholds = useCallback(async ({ quiet = false } = {}) => {
    const requestId = ++householdRequest.current;
    if (!quiet) {
      setState((current) => requestId === householdRequest.current ? {
        ...current, householdStatus: "loading", householdError: "",
      } : current);
    }

    try {
      const data = await fetchHouseholdBootstrap();
      if (requestId !== householdRequest.current) return null;
      if (!Array.isArray(data?.barangays) || !Array.isArray(data?.householdRecords) ||
          !data?.householdDashboardData || typeof data.householdDashboardData !== "object" ||
          Array.isArray(data.householdDashboardData)) {
        throw new Error("Incomplete household data received. Please retry.");
      }
      setState((current) => requestId === householdRequest.current ? {
        ...current,
        barangays: data.barangays,
        householdRecords: data.householdRecords,
        householdDashboardData: data.householdDashboardData,
        householdStatus: "success",
        householdError: "",
        householdHasData: true,
      } : current);
      return data;
    } catch (requestError) {
      if (requestId !== householdRequest.current) return null;
      if (quiet) return null;
      const detail = requestError?.details?.detail;
      const message = (typeof detail === "string" && detail) || requestError?.message ||
        "Unable to load household data. Please retry.";
      setState((current) => requestId === householdRequest.current ? {
        ...current, householdStatus: "error", householdError: message,
      } : current);
      return null;
    }
  }, []);

  useEffect(() => () => {
    // Ignore requests belonging to an unmounted or StrictMode-restarted provider.
    householdRequest.current += 1;
  }, []);

  const readRenewals = useCallback(async (params = {}) => {
    const read = ++renewalReads.current;
    const writes = renewalWrites.current;
    const renewalData = await fetchSanitationRenewals(params);
    if (read === renewalReads.current && writes === renewalWrites.current) {
      renewalsLoaded.current = true;
      setState((current) => ({ ...current, renewalData }));
    }
    return renewalData;
  }, []);

  // Puts the server's own answer to a save into the list at once.
  function showSavedRenewal(record) {
    if (!record?.id) return;
    renewalWrites.current += 1;
    setState((current) => (current.renewalData ? {
      ...current,
      renewalData: { ...current.renewalData, rows: withRenewal(current.renewalData.rows || [], record) },
    } : current));
  }

  const loadSanitationData = useCallback(async (options = {}) => {
    const { includeHouseholds = true, background = false, savedRecordLabel = "Establishment",
      refreshRenewals = true } = options;
    if (!background) setLoading(true);
    setError("");
    const read = beginRead();
    bootstrapsInFlight.current += 1;

    try {
      const sanitationPromise = fetchSanitationBootstrap();
      if (includeHouseholds) reloadHouseholds();

      // Await core sanitation data first to display dashboard/establishments quickly
      const data = await sanitationPromise;

      // A response from another session is dropped entirely. One older than a
      // newer read or a completed save keeps the newer establishment,
      // inspection and dashboard lists; the other sections still apply.
      if (sameSession(read)) {
        const coreIsNewest = isNewest(read, CORE_KEYS);
        if (coreIsNewest) {
          markPublished(read.ticket, CORE_KEYS);
          markListSource(CORE_KEYS, "bootstrap");
        }
        // The bootstrap carries no report (null): never clear the figures the
        // Reports page shows; the remembered-filter reload below replaces them.
        const bootstrapReport = data.reportData && isNewest(read, [REPORT_KEY]);
        if (bootstrapReport) markPublished(read.ticket, [REPORT_KEY]);
        setState((current) => ({
          ...current,
          businessTypes: data.businessTypes || [],
          ...(coreIsNewest ? {
            establishments: data.establishments || [],
            inspections: data.inspections || [],
            dashboardData: data.dashboardData || null,
          } : {}),
          permitData: data.permitData || null,
          // The bootstrap carries no renewals (null): never clear the list already shown.
          renewalData: data.renewalData || current.renewalData,
          complaintData: data.complaintData || null,
          submissionData: data.submissionData || null,
          ...(bootstrapReport ? { reportData: data.reportData } : {}),
        }));
      }

      // The kept renewal list may be older than this snapshot: bring it up to date quietly.
      if (refreshRenewals && renewalsLoaded.current && !data.renewalData && sameSession(read)) {
        readRenewals().catch(() => {});
      }

      // Release loading screen immediately so user can interact with the app right away
      if (!background) setLoading(false);
    } catch (requestError) {
      const message = requestError.message || "Unable to load sanitation data.";
      if (sameSession(read)) {
        setError(background
          ? `${savedRecordLabel} saved, but related data could not be refreshed. ${message}`
          : message);
      }
      if (!background) setLoading(false);
    } finally {
      bootstrapsInFlight.current -= 1;
      // Preload reportData in background so "Report & Analytics" page loads
      // instantly, for the filters the Reports page last applied.
      reloadRememberedReport().catch(() => {});
    }
  }, [beginRead, isNewest, markListSource, markPublished, readRenewals, reloadHouseholds, reloadRememberedReport, sameSession]);

  useEffect(() => {
    loadSanitationData();
  }, [loadSanitationData]);

  // Manual reads return what the server sent, but only publish it when no
  // newer read or completed save has already replaced that list.
  async function refreshCoreKey(key, fetcher) {
    const read = beginRead();
    const value = await fetcher();
    if (sameSession(read) && isNewest(read, [key])) {
      markPublished(read.ticket, [key]);
      markListSource([key], "list");
      setState((current) => ({ ...current, [key]: value }));
    }
    return value;
  }

  function refreshDashboardData() {
    return refreshCoreKey("dashboardData", fetchSanitationDashboard);
  }

  function refreshEstablishments() {
    return refreshCoreKey("establishments", fetchSanitationEstablishments);
  }

  function refreshInspections() {
    return refreshCoreKey("inspections", fetchSanitationInspections);
  }

  async function refreshPermitData(params = {}) {
    const permitData = await fetchSanitationPermits(params);

    setState((current) => ({
      ...current,
      permitData,
    }));

    return permitData;
  }

  function refreshRenewalData(params = {}) {
    return readRenewals(params);
  }

  async function refreshComplaintData(params = {}) {
    const complaintData = await fetchSanitationComplaints(params);

    setState((current) => ({
      ...current,
      complaintData,
    }));

    return complaintData;
  }

  async function refreshSubmissionData(params = {}) {
    const submissionData = await fetchSanitationSubmissions(params);

    setState((current) => ({
      ...current,
      submissionData,
    }));

    return submissionData;
  }

  // An explicit report read defines the applied filters that background and
  // post-save reloads reuse. Only the newest read is shown.
  async function refreshReportData(params = {}) {
    reportParamsRef.current = params;
    const read = beginRead();
    const reportData = await fetchSanitationReports(params);
    publishReport(read, null, reportData);
    return reportData;
  }

  // Legacy full-data refresh entry points share the same snapshot generation.
  async function refreshHouseholdDashboardData() {
    const data = await reloadHouseholds();
    return data?.householdDashboardData ?? null;
  }

  async function refreshHouseholdBarangays() {
    const data = await reloadHouseholds();
    return data?.barangays ?? null;
  }

  async function refreshHouseholdRecords(params = {}) {
    if (Object.values(params).some((value) => value !== undefined && value !== null && value !== "")) {
      // A filtered result is a query result, not the complete report dataset.
      return fetchHouseholdRecords(params);
    }
    const data = await reloadHouseholds();
    return data?.householdRecords ?? null;
  }

  // Establishment forms own their pending state. A post-save refresh must not
  // unmount the modal or activate the shell's connection/loading screens.
  async function createEstablishment(payload) {
    const created = await createSanitationEstablishment(payload);
    markLocalWrite();
    markListSource(["establishments"], "local");
    setState((current) => ({
      ...current,
      establishments: [...current.establishments, created],
    }));
    await loadSanitationData({ includeHouseholds: false, background: true });
    return created;
  }

  async function updateEstablishment(id, payload) {
    const updated = await updateSanitationEstablishment(id, payload);
    markLocalWrite();
    markListSource(["establishments"], "local");
    setState((current) => ({
      ...current,
      establishments: current.establishments.map((item) =>
        item.id === id ? { ...item, ...updated } : item
      ),
    }));
    await loadSanitationData({ includeHouseholds: false, background: true });
    return updated;
  }

  // Archive / restore: the answer replaces the row at once, the rest follows from one quiet reload.
  async function setEstablishmentArchived(id, archived, reason = "") {
    const updated = archived
      ? await archiveSanitationEstablishment(id, reason)
      : await unarchiveSanitationEstablishment(id);
    markLocalWrite();
    markListSource(["establishments"], "local");
    setState((current) => ({
      ...current,
      establishments: current.establishments.map((item) =>
        item.id === id ? { ...item, ...updated } : item
      ),
    }));
    await loadSanitationData({ includeHouseholds: false, background: true });
    return updated;
  }

  const archiveEstablishment = (id, reason) => setEstablishmentArchived(id, true, reason);
  const restoreEstablishment = (id) => setEstablishmentArchived(id, false);

  async function deleteEstablishment(id) {
    setActionLoading(true);
    try {
      await deleteSanitationEstablishment(id);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false });
    } finally {
      setActionLoading(false);
    }
  }

  // The saved inspection is shown at once (local, newer than any read in flight);
  // establishment compliance, dashboard and reports follow from one quiet reload.
  function showSavedInspection(saved) {
    markLocalWrite();
    if (!saved || saved.id == null) return;
    markListSource(["inspections"], "local");
    setState((current) => ({
      ...current,
      inspections: current.inspections.some((item) => item.id === saved.id)
        ? current.inspections.map((item) => (item.id === saved.id ? saved : item))
        : [saved, ...current.inspections],
    }));
  }

  // Quiet reload after an inspection save. Not awaited: the overlay covers only
  // the save. The ticket rules keep an older response from overwriting newer data;
  // a failure shows "Inspection saved, but related data could not be refreshed".
  const refreshAfterInspectionSave = useCallback(() => {
    loadSanitationData({ includeHouseholds: false, background: true, savedRecordLabel: "Inspection" })
      .catch(() => {});
  }, [loadSanitationData]);

  // `refresh: false` when another save follows at once (the form's draft before
  // finalizing), so two full reloads never compete for the server.
  async function createInspection(payload, { refresh = true, photo } = {}) {
    setActionLoading(true);
    try {
      const created = await (photo ? createSanitationInspection(payload, photo) : createSanitationInspection(payload));
      showSavedInspection(created);
      if (refresh) refreshAfterInspectionSave();
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateInspection(id, payload, { refresh = true } = {}) {
    setActionLoading(true);
    try {
      const updated = await updateSanitationInspection(id, payload);
      showSavedInspection(updated);
      if (refresh) refreshAfterInspectionSave();
      return updated;
    } finally {
      setActionLoading(false);
    }
  }

  async function deleteInspection(id) {
    setActionLoading(true);
    try {
      await deleteSanitationInspection(id);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false });
    } finally {
      setActionLoading(false);
    }
  }

  // Quiet reload after a renewal save, like refreshAfterInspectionSave. The page refreshes the
  // renewal list itself, so that it can say when that fails.
  function refreshAfterRenewalSave() {
    loadSanitationData({ includeHouseholds: false, background: true, savedRecordLabel: "Renewal",
      refreshRenewals: false }).catch(() => {});
  }

  // Renewal saves never raise the app-wide overlay or reload the page.
  async function createRenewal(payload) {
    const created = await createSanitationRenewal(payload);
    markLocalWrite();
    showSavedRenewal(created);
    refreshAfterRenewalSave();
    return created;
  }

  // A checklist tick changes the renewal only. A stage action can also change the permit.
  async function updateRenewal(id, payload) {
    const updated = await updateSanitationRenewal(id, payload);
    if (payload?.action) {
      markLocalWrite();
      // A released renewal shows the establishment's permit: have it before showing the release.
      if (updated?.stage === "released") await refreshEstablishments().catch(() => {});
    }
    showSavedRenewal(updated);
    if (payload?.action) refreshAfterRenewalSave();
    return updated;
  }

  async function deleteRenewal(id) {
    setActionLoading(true);
    try {
      await deleteSanitationRenewal(id);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false });
    } finally {
      setActionLoading(false);
    }
  }

  async function createComplaint(payload) {
    setActionLoading(true);
    try {
      const created = await createSanitationComplaint(payload);
      markLocalWrite();
      await refreshComplaintData();
      await refreshDashboardData();
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateComplaint(id, payload) {
    setActionLoading(true);
    try {
      const updated = await updateSanitationComplaint(id, payload);
      markLocalWrite();
      await refreshComplaintData();
      await refreshDashboardData();
      return updated;
    } finally {
      setActionLoading(false);
    }
  }

  async function deleteComplaint(id) {
    setActionLoading(true);
    try {
      await deleteSanitationComplaint(id);
      markLocalWrite();
      await refreshComplaintData();
      await refreshDashboardData();
    } finally {
      setActionLoading(false);
    }
  }

  // A household save shows ONE loader: the "Please wait..." overlay covers only the save
  // request. The saved household is shown from the response at once and the list,
  // dashboard and remembered report refresh quietly afterwards (never the full-screen
  // loader). Starting a new household read drops any older one still in flight, so an
  // older answer never overwrites a newer save (same approach as the inspection save).
  function showSavedHousehold(saved, removedId = null) {
    householdRequest.current += 1;
    setState((current) => {
      let rows = current.householdRecords || [];
      if (removedId != null) rows = rows.filter((item) => item.id !== removedId);
      if (saved && saved.id != null) {
        rows = rows.some((item) => item.id === saved.id)
          ? rows.map((item) => (item.id === saved.id ? saved : item))
          : [saved, ...rows];
      }
      return { ...current, householdRecords: rows };
    });
  }

  const refreshAfterHouseholdSave = useCallback(() => {
    reloadHouseholds({ quiet: true }).catch(() => {});
    reloadRememberedReport().catch(() => {});
  }, [reloadHouseholds, reloadRememberedReport]);

  async function createHousehold(payload) {
    setActionLoading(true);
    try {
      const created = await createHouseholdRecord(payload);
      showSavedHousehold(created);
      refreshAfterHouseholdSave();
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateHousehold(id, payload) {
    setActionLoading(true);
    try {
      const updated = await updateHouseholdRecord(id, payload);
      showSavedHousehold(updated);
      refreshAfterHouseholdSave();
      return updated;
    } finally {
      setActionLoading(false);
    }
  }

  async function deleteHousehold(id) {
    setActionLoading(true);
    try {
      await deleteHouseholdRecord(id);
      showSavedHousehold(null, id);
      refreshAfterHouseholdSave();
    } finally {
      setActionLoading(false);
    }
  }

  const value = {
    ...state,
    loading,
    actionLoading,
    householdReady: state.householdStatus === "success",
    reloadHouseholds,
    error,
    reload: loadSanitationData,

    backgroundRefresh,
    refreshCoreInBackground,
    getLastCoreSyncAt,
    getCoreListSource,
    registerBackgroundParticipant,
    refreshReportInBackground,
    getReportParams,

    refreshDashboardData,
    refreshEstablishments,
    refreshInspections,
    refreshPermitData,
    refreshRenewalData,
    refreshComplaintData,
    refreshSubmissionData,
    refreshReportData,

    refreshHouseholdDashboardData,
    refreshHouseholdBarangays,
    refreshHouseholdRecords,

    createEstablishment,
    updateEstablishment,
    archiveEstablishment,
    restoreEstablishment,
    deleteEstablishment,

    createInspection,
    updateInspection,
    refreshAfterInspectionSave,
    deleteInspection,

    createRenewal,
    updateRenewal,
    deleteRenewal,

    createComplaint,
    updateComplaint,
    deleteComplaint,

    createHousehold,
    updateHousehold,
    deleteHousehold,
  };

  return (
    <SanitationDataContext.Provider value={value}>
      {children}
    </SanitationDataContext.Provider>
  );
}

export function useSanitationData() {
  const context = useContext(SanitationDataContext);

  if (!context) {
    throw new Error(
      "useSanitationData must be used within a SanitationDataProvider."
    );
  }

  return context;
}
