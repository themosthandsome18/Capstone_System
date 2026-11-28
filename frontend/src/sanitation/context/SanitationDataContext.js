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

// The whole batch is rejected unless all three answers have the shape the
// screens rely on; a partial or malformed answer never replaces good data.
function validateCoreSnapshot(establishments, inspections, dashboardData) {
  if (!Array.isArray(establishments) || !establishments.every(hasSafeId)) {
    return "Incomplete establishment list received.";
  }
  if (!Array.isArray(inspections) || !inspections.every((item) =>
    hasSafeId(item) && Number.isSafeInteger(item.establishment) &&
    typeof item.is_draft === "boolean" && Array.isArray(item.checklist_items))) {
    return "Incomplete inspection list received.";
  }
  if (!isPlainObject(dashboardData) || !isPlainObject(dashboardData.summary)) {
    return "Incomplete dashboard data received.";
  }
  return "";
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
  const publishedTicket = useRef({ establishments: 0, inspections: 0, dashboardData: 0 });
  const bootstrapsInFlight = useRef(0);
  const lastCoreSyncAt = useRef(0);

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

  // A completed local save is newer than any read already in flight.
  const markLocalWrite = useCallback((keys = CORE_KEYS) => {
    markPublished(++ticketRef.current, keys);
  }, [markPublished]);

  // One coherent background batch of the three existing GET endpoints. The
  // bootstrap loader is never used here. Callers pass an abort signal and an
  // isCurrent() check owned by the scheduler.
  const refreshCoreInBackground = useCallback(async ({ signal, isCurrent } = {}) => {
    const current = () => !isCurrent || isCurrent();
    if (!aliveRef.current || !current()) return { status: "cancelled" };
    if (bootstrapsInFlight.current > 0) return { status: "skipped" };
    const read = beginRead();
    if (!read.token) return { status: "skipped" };
    const options = signal ? { signal } : undefined;

    try {
      const [establishments, inspections, dashboardData] = await Promise.all([
        fetchSanitationEstablishments(options),
        fetchSanitationInspections(options),
        fetchSanitationDashboard(options),
      ]);
      if (!current() || !sameSession(read)) return { status: "cancelled" };
      const invalid = validateCoreSnapshot(establishments, inspections, dashboardData);
      if (invalid) throw new Error(invalid);
      if (!isNewest(read, CORE_KEYS)) return { status: "stale" };

      markPublished(read.ticket, CORE_KEYS);
      const now = Date.now();
      lastCoreSyncAt.current = now;
      setState((state) => ({
        ...state,
        establishments: reuseIfEqual(state.establishments, establishments),
        inspections: reuseIfEqual(state.inspections, inspections),
        dashboardData: reuseIfEqual(state.dashboardData, dashboardData),
      }));
      setBackgroundRefresh({ status: "idle", lastSuccessAt: now, error: "" });
      return { status: "published" };
    } catch (requestError) {
      if (!current() || !sameSession(read)) return { status: "cancelled" };
      const message = requestError?.message || "Background refresh failed.";
      setBackgroundRefresh((state) => ({ ...state, status: "error", error: message }));
      return { status: "failed", error: requestError };
    }
  }, [beginRead, isNewest, markPublished, sameSession]);

  const getLastCoreSyncAt = useCallback(() => lastCoreSyncAt.current, []);

  // A complete snapshot owns readiness. Keep the last good snapshot while
  // reloading, but never let consumers treat stale or unavailable data as ready.
  const reloadHouseholds = useCallback(async () => {
    const requestId = ++householdRequest.current;
    setState((current) => requestId === householdRequest.current ? {
      ...current, householdStatus: "loading", householdError: "",
    } : current);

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

  const loadSanitationData = useCallback(async (options = {}) => {
    const { includeHouseholds = true, background = false, savedRecordLabel = "Establishment" } = options;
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
          lastCoreSyncAt.current = Date.now();
        }
        setState((current) => ({
          ...current,
          businessTypes: data.businessTypes || [],
          ...(coreIsNewest ? {
            establishments: data.establishments || [],
            inspections: data.inspections || [],
            dashboardData: data.dashboardData || null,
          } : {}),
          permitData: data.permitData || null,
          renewalData: data.renewalData || null,
          complaintData: data.complaintData || null,
          submissionData: data.submissionData || null,
          reportData: data.reportData || null,
        }));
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
      // Preload reportData in background so "Report & Analytics" page loads instantly
      fetchSanitationReports()
        .then((reportData) => {
          setState((current) => ({
            ...current,
            reportData,
          }));
        })
        .catch(() => {});
    }
  }, [beginRead, isNewest, markPublished, reloadHouseholds, sameSession]);

  useEffect(() => {
    loadSanitationData();
  }, [loadSanitationData]);

  async function loadHouseholdData() {
    setLoading(true);
    setError("");

    try {
      const [, reportData] = await Promise.all([
        reloadHouseholds(),
        fetchSanitationReports(),
      ]);

      setState((current) => ({
        ...current,
        reportData,
      }));
    } catch (requestError) {
      setError(requestError.message || "Unable to load household data.");
    } finally {
      setLoading(false);
    }
  }

  // Manual reads return what the server sent, but only publish it when no
  // newer read or completed save has already replaced that list.
  async function refreshCoreKey(key, fetcher) {
    const read = beginRead();
    const value = await fetcher();
    if (sameSession(read) && isNewest(read, [key])) {
      markPublished(read.ticket, [key]);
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

  async function refreshRenewalData(params = {}) {
    const renewalData = await fetchSanitationRenewals(params);

    setState((current) => ({
      ...current,
      renewalData,
    }));

    return renewalData;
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

  async function refreshReportData(params = {}) {
    const reportData = await fetchSanitationReports(params);

    setState((current) => ({
      ...current,
      reportData,
    }));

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
    setState((current) => ({
      ...current,
      establishments: current.establishments.map((item) =>
        item.id === id ? { ...item, ...updated } : item
      ),
    }));
    await loadSanitationData({ includeHouseholds: false, background: true });
    return updated;
  }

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

  async function createInspection(payload) {
    setActionLoading(true);
    try {
      const created = await createSanitationInspection(payload);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false, background: true, savedRecordLabel: "Inspection" });
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateInspection(id, payload) {
    setActionLoading(true);
    try {
      const updated = await updateSanitationInspection(id, payload);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false, background: true, savedRecordLabel: "Inspection" });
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

  async function createRenewal(payload) {
    setActionLoading(true);
    try {
      const created = await createSanitationRenewal(payload);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false });
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateRenewal(id, payload) {
    setActionLoading(true);
    try {
      const updated = await updateSanitationRenewal(id, payload);
      markLocalWrite();
      await loadSanitationData({ includeHouseholds: false });
      return updated;
    } finally {
      setActionLoading(false);
    }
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

  async function createHousehold(payload) {
    setActionLoading(true);
    try {
      const created = await createHouseholdRecord(payload);
      await loadHouseholdData();
      return created;
    } finally {
      setActionLoading(false);
    }
  }

  async function updateHousehold(id, payload) {
    setActionLoading(true);
    try {
      const updated = await updateHouseholdRecord(id, payload);
      await loadHouseholdData();
      return updated;
    } finally {
      setActionLoading(false);
    }
  }

  async function deleteHousehold(id) {
    setActionLoading(true);
    try {
      await deleteHouseholdRecord(id);
      await loadHouseholdData();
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
    deleteEstablishment,

    createInspection,
    updateInspection,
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
