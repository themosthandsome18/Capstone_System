import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  MapContainer,
  TileLayer,
  useMap,
  Marker,
  Popup,
  GeoJSON,
} from "react-leaflet";
import { FiLayers, FiMapPin, FiRefreshCw } from "react-icons/fi";
import { useSanitationData } from "../context/SanitationDataContext";
import useSanitationAutoRefresh from "../context/useSanitationAutoRefresh";
import { fetchHouseholdRecords } from "../services/sanitationApi";
import { isArchived } from "../utils/establishmentArchive";
import { HOUSE_DOOR, HOUSE_PATH, HOUSE_VIEW_BOX, houseIconSpec, houseMarkerHtml } from "../utils/houseMarker";
import { MARKER_SHAPES, MARKER_VIEW_BOX, markerHtml, markerIconSpec } from "../utils/markerShapes";
import { guardRemovedMapZoomEnd } from "../utils/leafletSafety";
import {
  HOUSEHOLD_BAND_COLORS, bandStops, gradientVector, householdBarangayShares, largestStatuses, normalizeBarangayName,
} from "../utils/householdBands";
import maubanBarangaysGeoJSON from "../assets/mauban_barangays.json";
import "leaflet/dist/leaflet.css";
import L from "leaflet";

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
  iconRetinaUrl:
    "https://unpkg.com/leaflet@1.7.1/dist/images/marker-icon-2x.png",
  iconUrl: "https://unpkg.com/leaflet@1.7.1/dist/images/marker-icon.png",
  shadowUrl: "https://unpkg.com/leaflet@1.7.1/dist/images/marker-shadow.png",
});

const maubanCenter = [14.185, 121.731];

// Establishment mode (Phase C1): an open popup auto-pans once when the user
// opens it, but never when refreshed data moves its marker or changes its
// content, so a data refresh never moves the map.
const KEEP_MAP_STILL_ON_UPDATE = {
  add: (event) => { event.target.options.autoPan = false; },
  remove: (event) => { event.target.options.autoPan = true; },
};

const tileLayers = {
  street: {
    attribution:
      '&copy; <a href="https://maps.google.com">Google Maps</a>',
    url: "https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}",
  },
  satellite: {
    attribution:
      '&copy; <a href="https://maps.google.com">Google Maps Satellite</a>',
    url: "https://mt0.google.com/vt/lyrs=y&hl=en&x={x}&y={y}&z={z}",
  },
};

export const MAUBAN_BARANGAY_CENTERS = {
  "Abo-abo": [14.225, 121.670],
  "Alitap": [14.140, 121.715],
  "Baao": [14.160, 121.680],
  "Bagong Bayan": [14.185, 121.731],
  "Balaybalay": [14.110, 121.660],
  "Bato": [14.200, 121.680],
  "Cagbalete I": [14.230, 121.820],
  "Cagbalete II": [14.220, 121.830],
  "Cagsiay I": [14.260, 121.710],
  "Cagsiay II": [14.250, 121.715],
  "Cagsiay III": [14.240, 121.720],
  "Concepcion": [14.190, 121.690],
  "Daungan": [14.187, 121.735],
  "Liwayway": [14.140, 121.690],
  "Lual": [14.190, 121.728],
  "Lual Rural": [14.195, 121.725],
  "Lucutan": [14.175, 121.670],
  "Luya-luya": [14.130, 121.680],
  "Mabato": [14.080, 121.630],
  "Macasin": [14.180, 121.680],
  "Polo": [14.175, 121.730],
  "Remedios I": [14.230, 121.660],
  "Remedios II": [14.235, 121.650],
  "Rizaliana": [14.184, 121.730],
  "Rosario": [14.183, 121.729],
  "Sadsaran": [14.186, 121.732],
  "San Gabriel": [14.100, 121.650],
  "San Isidro": [14.160, 121.725],
  "San Jose": [14.130, 121.710],
  "San Lorenzo": [14.210, 121.720],
  "San Miguel": [14.170, 121.690],
  "San Rafael": [14.090, 121.640],
  "San Roque": [14.240, 121.690],
  "San Vicente": [14.188, 121.733],
  "Santa Lucia": [14.182, 121.734],
  "Santol": [14.120, 121.670],
  "Santo Angel": [14.181, 121.735],
  "Santo Niño": [14.095, 121.800],
  "Soledad": [14.070, 121.620],
  "Tapucan": [14.150, 121.720],
};

const establishmentStatusFilters = [
  { value: "all", label: "All Establishments" },
  { value: "not_yet_inspected", label: "Not Yet Inspected" },
  { value: "good_standing", label: "Good Standing" },
  { value: "upcoming", label: "Upcoming" },
  { value: "for_completion", label: "For Completion" },
  { value: "violation", label: "Non-Compliant" },
  { value: "no_permit", label: "No Permit" },
];

function formatEstablishmentStatus(status) {
  return establishmentStatusFilters.slice(1).find((entry) => entry.value === status)?.label || "Unknown status";
}

const householdStatusFilters = [
  { value: "all", label: "All Households" },
  { value: "good_standing", label: "Good Standing" },
  { value: "for_completion", label: "For Compliance" },
  { value: "violation", label: "Needs Assistance" },
];

const communityReportStatusFilters = [
  { value: "all", label: "All Reports" },
  { value: "pending", label: "Pending" },
  { value: "investigating", label: "Under Investigation" },
  { value: "resolved", label: "Resolved" },
];

function getCategoryMeta(category) {
  const cat = (category || "").toLowerCase();
  if (cat.includes("garbage") || cat.includes("waste") || cat.includes("dump") || cat.includes("solid")) {
    return { icon: "🗑️", label: "Solid Waste", bg: "#fee2e2", color: "#991b1b" };
  }
  if (cat.includes("drain") || cat.includes("canal") || cat.includes("clog") || cat.includes("water") || cat.includes("flood")) {
    return { icon: "💧", label: "Drainage", bg: "#e0f2fe", color: "#0369a1" };
  }
  if (cat.includes("septic") || cat.includes("sewage") || cat.includes("toilet") || cat.includes("odor") || cat.includes("leak")) {
    return { icon: "⚠️", label: "Septic / Odor", bg: "#fef3c7", color: "#92400e" };
  }
  if (cat.includes("animal") || cat.includes("stray") || cat.includes("mosquito") || cat.includes("pest") || cat.includes("dengue")) {
    return { icon: "🦟", label: "Vector / Pest", bg: "#f3e8ff", color: "#6b21a8" };
  }
  if (cat.includes("food") || cat.includes("canteen") || cat.includes("restaurant") || cat.includes("hygiene")) {
    return { icon: "🍽️", label: "Food Hygiene", bg: "#dcfce7", color: "#166534" };
  }
  return { icon: "📢", label: category || "Concern", bg: "#f1f5f9", color: "#334155" };
}

function parseCoordinate(value) {
  if (value === null || value === undefined || typeof value === "boolean" || String(value).trim() === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function getHouseholdMapPosition(item) {
  // Prefer the complete persisted pair. Never assemble a location from mixed pairs.
  const hasFlatCoordinates = item.latitude != null || item.longitude != null;
  const values = hasFlatCoordinates
    ? [item.latitude, item.longitude]
    : [item.coordinates?.lat, item.coordinates?.lng];
  if (values.some((value) => typeof value !== "number" && typeof value !== "string")) return null;
  const [lat, lng] = values.map(parseCoordinate);
  if (lat === null || lng === null || lat < -90 || lat > 90 || lng < -180 || lng > 180) return null;
  // The legacy zero/zero sentinel is not a usable household location.
  if (lat === 0 && lng === 0) return null;
  return [lat, lng];
}

function getComplaintMapPosition(item) {
  if (item.map_location_eligible !== true ||
      !["reporter_provided", "staff_provided"].includes(item.location_source)) return null;

  const { latitude, longitude } = item;
  // Match the backend's usable-coordinate rule using the persisted pair only.
  if (typeof latitude !== "number" || typeof longitude !== "number" ||
      !Number.isFinite(latitude) || !Number.isFinite(longitude) ||
      Math.abs(latitude) < 0.001 || Math.abs(latitude) > 90 ||
      Math.abs(longitude) < 0.001 || Math.abs(longitude) > 180) return null;

  return [latitude, longitude];
}

function getMapPosition(item) {
  const lat =
    parseCoordinate(item.latitude) ?? parseCoordinate(item.coordinates?.lat);
  const lng =
    parseCoordinate(item.longitude) ?? parseCoordinate(item.coordinates?.lng);

  if (lat !== null && lng !== null && Math.abs(lat) > 0.001 && Math.abs(lng) > 0.001) {
    if (lat >= 13.9 && lat <= 14.5 && lng >= 121.55 && lng <= 122.0) {
      return [lat, lng];
    }
  }

  return null;
}

function getPinColor(item, mapMode) {
  if (mapMode === "community_reports") {
    if (item.status === "resolved") return "#16a34a"; // Green
    if (item.priority === "high" || item.status === "pending") return "#dc2626"; // Red
    if (item.priority === "medium" || item.status === "investigating") return "#f59e0b"; // Amber
    return "#16a34a"; // Green
  }

  if (mapMode === "households") {
    if (item.status === "violation") return "#dc2626"; // Red
    if (item.status === "for_completion") return "#f59e0b"; // Amber
    if (item.status === "good_standing") return "#16a34a"; // Green
    return "#64748b"; // Unknown household status
  }

  // Establishments. An archived (closed) establishment is grey, whatever its last status.
  if (isArchived(item)) return "#9ca3af";
  const status = item.compliance_status || "";
  // Never inspected has no finding, so it gets a neutral slate marker.
  if (status === "not_yet_inspected") return "#64748b"; // Slate
  if (status === "good_standing") return "#16a34a"; // Green
  if (status === "upcoming") return "#f59e0b"; // Amber / Yellow
  if (status === "for_completion") return "#ea580c"; // Orange
  if (status === "violation") return "#dc2626"; // Red
  if (status === "no_permit") return "#991b1b"; // Dark Red
  return "#0f766e"; // Default
}

/** An establishment is a small building and a community report a small megaphone. */
function createSiteIcon(kind, color, label, isSelected = false) {
  const { width, height, anchor, popupAnchor } = markerIconSpec(isSelected);
  return L.divIcon({
    className: `gis-pin-marker gis-site-marker gis-${kind}-marker ${isSelected ? "selected" : ""}`,
    html: markerHtml(MARKER_SHAPES[kind], { color, selected: isSelected, label }),
    iconSize: [width, height],
    iconAnchor: anchor,
    popupAnchor,
  });
}

/** A household is a small house (establishments and community reports keep the round pin). */
function createHouseIcon(color, label, isSelected = false) {
  const { width, height, anchor, popupAnchor } = houseIconSpec(isSelected);
  return L.divIcon({
    className: `gis-pin-marker gis-house-marker ${isSelected ? "selected" : ""}`,
    html: houseMarkerHtml({ color, selected: isSelected, label }),
    iconSize: [width, height],
    iconAnchor: anchor,
    popupAnchor,
  });
}

/** The building or the megaphone, small, for the legend. */
function MarkerGlyph({ kind, color }) {
  const shape = MARKER_SHAPES[kind];
  return (
    <svg className={`gis-marker-glyph gis-${kind}-glyph`} width="22" height="18" viewBox={MARKER_VIEW_BOX} aria-hidden="true" focusable="false">
      <path d={shape.path} fill={color} stroke="white" strokeWidth="2.5" strokeLinejoin="round" />
      {shape.details.map(({ tag: Tag, attrs }, index) => {
        const props = Object.fromEntries(Object.entries(attrs).map(([name, value]) => [
          name.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase()), value]));
        return <Tag key={index} {...props} />;
      })}
    </svg>
  );
}

/** The same house, small, for the legend. */
function HouseGlyph({ color }) {
  return (
    <svg className="gis-house-glyph" width="22" height="18" viewBox={HOUSE_VIEW_BOX} aria-hidden="true" focusable="false">
      <path d={HOUSE_PATH} fill={color} stroke="white" strokeWidth="2.5" strokeLinejoin="round" />
      <rect x={HOUSE_DOOR.x} y={HOUSE_DOOR.y} width={HOUSE_DOOR.width} height={HOUSE_DOOR.height} rx={HOUSE_DOOR.rx} fill="white" opacity="0.95" />
    </svg>
  );
}

function formatHouseholdStatus(status) {
  return householdStatusFilters.slice(1).find((entry) => entry.value === status)?.label || "Unknown status";
}

// The SVG gradient the selected barangay is filled with (see utils/householdBands.js).
const HOUSEHOLD_BANDS_ID = "gis-household-bands";

const bandStatusLabels = {
  violation: "Needs Assistance",
  for_completion: "For Compliance",
  good_standing: "Good Standing",
  unknown: "Unknown status",
};

function joinNames(names) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
}

function formatReportStatus(status) {
  if (status === "pending") return "Pending";
  if (status === "investigating") return "Under Investigation";
  if (status === "resolved") return "Resolved";
  return status || "Pending";
}

function statusClass(status = "") {
  return String(status || "").toLowerCase().replace(/[\s_]+/g, "-");
}

function SanitaryGISMap() {
  const location = useLocation();
  const navigate = useNavigate();
  const {
    establishments,
    complaintData,
    loading,
    error,
    refreshComplaintData,
    householdRecords,
    householdStatus,
  } = useSanitationData();

  const [mapMode, setMapMode] = useState(location.state?.mode || "establishments");
  const [mapLayer, setMapLayer] = useState("street");
  const [statusFilter, setStatusFilter] = useState("all");
  // Archived establishments are hidden unless this optional layer is on.
  const [showArchived, setShowArchived] = useState(false);
  const [barangayFilter, setBarangayFilter] = useState("All Barangays");
  const [selectedItemId, setSelectedItemId] = useState(location.state?.reportId || null);
  // Opened from a "locate" action: only that record is shown, until "Show all" or any filter change.
  const [focus, setFocus] = useState(() => (location.state?.reportId ? { id: location.state.reportId } : null));
  const focusMarkerRef = useRef(null);
  const listRef = useRef(null);
  const [resetKey, setResetKey] = useState(0);
  // Two ways a barangay becomes the chosen one. `barangayFitKey` counts the Barangay DROPDOWN choices
  // (the map fits to that barangay once). `quietKey` counts the choices made ON the map (a polygon
  // click, a click on empty map, Clear selection): they select or deselect and never move the map.
  const [barangayFitKey, setBarangayFitKey] = useState(0);
  const [quietKey, setQuietKey] = useState(0);
  const [householdRequestKey, setHouseholdRequestKey] = useState(0);
  const [householdGis, setHouseholdGis] = useState({ rows: [], loading: true, error: "" });

  function handleResetView() {
    setFocus(null);
    setSelectedItemId(null);
    setBarangayFilter("All Barangays");
    setStatusFilter("all");
    setResetKey((prev) => prev + 1);
  }

  useEffect(() => {
    if (location.state?.mode) {
      setMapMode(location.state.mode);
      if (location.state.reportId) {
        setSelectedItemId(location.state.reportId);
        setFocus({ id: location.state.reportId });
      }
    }
  }, [location.state]);

  const isHouseholdMode = mapMode === "households";
  const isCommunityMode = mapMode === "community_reports";
  const isEstablishmentMode = !isHouseholdMode && !isCommunityMode;
  const householdSnapshotFailed = householdStatus === "error";

  // Phase C1: this page runs its own background refresh (the shell's is off
  // on this route), establishments only, and only in establishment mode.
  useSanitationAutoRefresh(isEstablishmentMode && !loading && !error, { keys: ["establishments"] });

  useEffect(() => {
    if (!isHouseholdMode) return undefined;
    let active = true;
    let pending = false;
    // Each effect owns one generation. Provider invalidation supersedes even an
    // in-flight activation request; old responses cannot restore stale rows.
    const refresh = async () => {
      if (!active || pending) return;
      pending = true;
      setHouseholdGis({ rows: [], loading: true, error: "" });
      try {
        const rows = await fetchHouseholdRecords();
        if (!Array.isArray(rows)) throw new Error("Unexpected household records response.");
        if (active) setHouseholdGis({ rows, loading: false, error: "" });
      } catch (requestError) {
        if (active) setHouseholdGis({ rows: [], loading: false, error: requestError?.message || "Unable to load household records." });
      } finally {
        pending = false;
      }
    };
    // Coalesce focus + visibilitychange from the same activation, without polling.
    let activationTimer;
    const activate = () => {
      if (document.visibilityState === "hidden" || pending || activationTimer !== undefined) return;
      activationTimer = setTimeout(() => {
        activationTimer = undefined;
        refresh();
      }, 0);
    };
    refresh();
    window.addEventListener("focus", activate);
    document.addEventListener("visibilitychange", activate);
    return () => {
      active = false;
      clearTimeout(activationTimer);
      window.removeEventListener("focus", activate);
      document.removeEventListener("visibilitychange", activate);
    };
    // Provider records are an invalidation signal only, never the GIS dataset.
  }, [isHouseholdMode, householdRequestKey, householdRecords, householdSnapshotFailed]);

  useEffect(() => {
    if (isCommunityMode && !complaintData) {
      refreshComplaintData();
    }
  }, [isCommunityMode, complaintData, refreshComplaintData]);

  // Source items mapped with position
  const sourceItems = useMemo(() => {
    let source = showArchived ? establishments : establishments.filter((item) => !isArchived(item));
    if (isHouseholdMode) source = householdGis.rows;
    if (isCommunityMode) {
      source = complaintData?.rows || [];
    }

    return source.map((item) => ({
      ...item,
      position: isHouseholdMode ? getHouseholdMapPosition(item)
        : isCommunityMode ? getComplaintMapPosition(item) : getMapPosition(item),
    }));
  }, [establishments, showArchived, householdGis.rows, complaintData, isHouseholdMode, isCommunityMode]);

  // Guaranteed all Mauban barangays in selector
  const barangays = useMemo(() => {
    const geoBarangays = (maubanBarangaysGeoJSON?.features || [])
      .map((f) => f.properties?.NAME_3)
      .filter(Boolean);
    const sourceBarangays = sourceItems.map((item) => item.barangay).filter(Boolean);
    const set = new Set([...geoBarangays, ...sourceBarangays]);
    const sorted = Array.from(set).sort((a, b) => a.localeCompare(b));
    return ["All Barangays", ...sorted];
  }, [sourceItems]);

  // Strict status & barangay filtering
  const filteredSourceItems = useMemo(() => {
    return sourceItems.filter((item) => {
      let statusValue = item.compliance_status;
      if (isHouseholdMode) statusValue = item.status;
      if (isCommunityMode) statusValue = item.status;

      const matchesStatus =
        statusFilter === "all" || statusValue === statusFilter;

      const matchesBarangay =
        barangayFilter === "All Barangays" ||
        (item.barangay &&
          item.barangay.toLowerCase().trim() === barangayFilter.toLowerCase().trim());

      return matchesStatus && matchesBarangay;
    });
  }, [sourceItems, statusFilter, barangayFilter, isHouseholdMode, isCommunityMode]);

  // Priority & Date sorting
  const sortedItems = useMemo(() => {
    return [...filteredSourceItems].sort((a, b) => {
      if (isCommunityMode) {
        const priorityWeight = { high: 3, medium: 2, low: 1 };
        const statusWeight = { pending: 3, investigating: 2, resolved: 1 };
        const pDiff = (priorityWeight[b.priority] || 1) - (priorityWeight[a.priority] || 1);
        if (pDiff !== 0) return pDiff;
        const sDiff = (statusWeight[b.status] || 1) - (statusWeight[a.status] || 1);
        if (sDiff !== 0) return sDiff;
        return (
          new Date(b.reported_date || b.created_at || 0) -
          new Date(a.reported_date || a.created_at || 0)
        );
      }
      return (a.business_name || a.household_head || "").localeCompare(
        b.business_name || b.household_head || ""
      );
    });
  }, [filteredSourceItems, isCommunityMode]);

  const filteredItems = useMemo(
    () => sortedItems.filter((item) => item.position),
    [sortedItems]
  );

  const tileLayer = tileLayers[mapLayer] || tileLayers.street;

  // Focus mode: the one record asked for, found among ALL records of its kind (an archived
  // establishment included), with or without a usable location.
  const focusItem = useMemo(() => {
    if (!focus) return null;
    const source = isHouseholdMode ? householdGis.rows : isCommunityMode ? complaintData?.rows || [] : establishments;
    const found = source.find((item) => String(item.id) === String(focus.id));
    if (!found) return null;
    return { ...found, position: isHouseholdMode ? getHouseholdMapPosition(found)
      : isCommunityMode ? getComplaintMapPosition(found) : getMapPosition(found) };
  }, [focus, householdGis.rows, complaintData, establishments, isHouseholdMode, isCommunityMode]);
  const focusLoading = Boolean(focus) && isHouseholdMode && householdGis.loading;
  const focusName = focusItem
    ? (isHouseholdMode ? focusItem.household_head : isCommunityMode ? focusItem.complaint_id || focusItem.category || "this report" : focusItem.business_name)
    : "this record";
  const markerItems = focus ? (focusItem?.position ? [focusItem] : []) : filteredItems;
  const openLabel = isHouseholdMode ? "Open profile" : "Open details";
  // Each record's own page, with that record opened.
  function openRecord(item) {
    navigate(isHouseholdMode ? `/sanitation/households?household=${item.id}`
      : isCommunityMode ? `/sanitation/community-report?report=${item.id}`
      : `/sanitation/establishments?establishment=${item.id}`);
  }

  // The card opens by itself on arrival.
  const focusedMarkerShown = Boolean(focus && focusItem?.position && !focusLoading);
  useEffect(() => {
    if (!focusedMarkerShown) return undefined;
    const timer = setTimeout(() => focusMarkerRef.current?.openPopup?.(), 0);
    return () => clearTimeout(timer);
  }, [focusedMarkerShown, focus?.id]);

  const visibleListItems = focus ? (focusItem ? [focusItem] : []) : sortedItems;
  // In establishment mode a chosen establishment stays chosen by ID: when it
  // no longer matches the filters a notice is shown instead of another record,
  // and it returns when it matches again.
  const chosenItem = visibleListItems.find((item) => item.id === selectedItemId);
  const selectionDropped = !focus && isEstablishmentMode && selectedItemId != null && !chosenItem;
  const selectedItem = focus
    ? focusItem
    : isEstablishmentMode && selectedItemId != null
    ? chosenItem || null
    : chosenItem || visibleListItems[0];

  // The chosen record's row comes into view in the panel's own scroll (a pin click, a refresh). Only
  // the panel scrolls: element.scrollIntoView would also scroll the WINDOW to bring the row on screen,
  // which threw the page back up whenever a barangay was clicked on the map.
  const selectedRecordId = selectedItem?.id;
  useEffect(() => {
    const row = listRef.current?.querySelector('[aria-current="true"]');
    const panel = listRef.current?.closest(".gis-side");
    if (row && panel) revealRowInPanel(row, panel);
  }, [selectedRecordId, mapMode]);

  function handleModeChange(nextMode) {
    if (nextMode === "households" && isHouseholdMode) return;
    if (nextMode === "households") setHouseholdGis({ rows: [], loading: true, error: "" });
    setFocus(null);
    setMapMode(nextMode);
    setStatusFilter("all");
    setBarangayFilter("All Barangays");
    setSelectedItemId(null);
  }

  const normalizeBgy = (name) => (name || "").toLowerCase().trim();

  // Aggregate stats per barangay for tooltips
  const barangayAggregates = useMemo(() => {
    const aggregates = {};

    if (maubanBarangaysGeoJSON?.features) {
      maubanBarangaysGeoJSON.features.forEach((feature) => {
        aggregates[normalizeBgy(feature.properties.NAME_3)] = {
          total: 0,
          high: 0,
          medium: 0,
          low: 0,
        };
      });
    }

    const aggregateItems = isCommunityMode ? sourceItems : filteredSourceItems;
    aggregateItems.forEach((item) => {
      const bgy = normalizeBgy(item.barangay);
      if (!aggregates[bgy]) aggregates[bgy] = { total: 0, high: 0, medium: 0, low: 0 };

      aggregates[bgy].total += 1;
      const status = isHouseholdMode ? item.status : item.compliance_status;
      aggregates[bgy].statuses ||= {};
      aggregates[bgy].statuses[status] = (aggregates[bgy].statuses[status] || 0) + 1;

      let risk = "low";
      if (isHouseholdMode) {
        if (item.status === "violation") risk = "high";
        else if (item.status === "for_completion") risk = "medium";
      } else if (isCommunityMode) {
        if (item.priority === "high" || item.status === "pending") risk = "high";
        else if (item.priority === "medium" || item.status === "investigating") risk = "medium";
      } else {
        if (item.compliance_status === "violation" || item.compliance_status === "no_permit")
          risk = "high";
        else if (
          item.compliance_status === "upcoming" ||
          item.compliance_status === "for_completion"
        )
          risk = "medium";
      }

      aggregates[bgy][risk] += 1;
    });

    return aggregates;
  }, [filteredSourceItems, sourceItems, isHouseholdMode, isCommunityMode]);

  // Households map: the selected barangay is filled in bands of the statuses of ALL its households
  // (not just the filtered or the mapped ones), as on the mobile app.
  const selectedBarangayName = isHouseholdMode && !focus && barangayFilter !== "All Barangays" ? barangayFilter : null;
  const householdShares = useMemo(
    () => (selectedBarangayName ? householdBarangayShares(householdGis.rows, selectedBarangayName) : null),
    [selectedBarangayName, householdGis.rows]
  );
  const bandedFeature = useMemo(() => (
    householdShares?.total
      ? maubanBarangaysGeoJSON.features.find((feature) => normalizeBarangayName(feature.properties?.NAME_3)
        === normalizeBarangayName(selectedBarangayName))
      : null
  ), [householdShares, selectedBarangayName]);
  const bandsKey = bandedFeature ? Object.values(householdShares.counts).join("-") : "";

  // GeoJSON boundary styles: prominent line and subtle tint when selected
  const geoJsonStyle = (feature) => {
    if (bandedFeature && feature === bandedFeature) {
      // noClip keeps the whole outline in the path, so the bands do not move as the map is panned.
      return {
        fillColor: `url(#${HOUSEHOLD_BANDS_ID})`,
        fillOpacity: 0.6,
        weight: 3.5,
        opacity: 1,
        color: "#0f172a",
        dashArray: "",
        noClip: true,
      };
    }
    const bgyName = normalizeBgy(feature.properties?.NAME_3);
    const isSelected =
      barangayFilter !== "All Barangays" &&
      normalizeBgy(barangayFilter) === bgyName;
    const isDimmed = barangayFilter !== "All Barangays" && !isSelected;

    if (isSelected) {
      let strokeColor = "#0f766e";
      let fillColor = "#0ea5e9";
      if (statusFilter === "violation" || statusFilter === "no_permit") {
        strokeColor = "#dc2626";
        fillColor = "#ef4444";
      } else if (statusFilter === "good_standing") {
        strokeColor = "#16a34a";
        fillColor = "#22c55e";
      } else if (
        statusFilter === "upcoming" ||
        statusFilter === "for_completion" ||
        statusFilter === "investigating"
      ) {
        strokeColor = "#d97706";
        fillColor = "#f59e0b";
      }

      return {
        fillColor,
        fillOpacity: 0.16,
        weight: 3.5,
        opacity: 1,
        color: strokeColor,
        dashArray: "",
      };
    }

    return {
      fillColor: "transparent",
      fillOpacity: 0.02,
      weight: 1.2,
      opacity: isDimmed ? 0.25 : 0.65,
      color: isDimmed ? "#cbd5e1" : "#64748b",
      dashArray: "3 3",
    };
  };

  const tooltipFor = (bgyName) => {
    const agg = barangayAggregates[normalizeBgy(bgyName)];

    let tooltipContent = `<strong>Brgy. ${bgyName}</strong><br/>`;
    if (agg && agg.total > 0) {
      tooltipContent += `Total Records: ${agg.total}<br/>`;
      if (isHouseholdMode) {
        tooltipContent += householdStatusFilters.slice(1).map(({ value, label }) => `${label}: ${agg.statuses?.[value] || 0}`).join(" • ");
      } else if (isCommunityMode) {
        tooltipContent += `Pending: ${agg.high} • In Review: ${agg.medium}`;
      } else {
        tooltipContent += establishmentStatusFilters.slice(1).map(({ value, label }) => `${label}: ${agg.statuses?.[value] || 0}`).join(" • ");
      }
    } else {
      tooltipContent += `Click to isolate Brgy. ${bgyName}`;
    }
    return tooltipContent;
  };

  // A choice made on the map: the barangay is selected (band fill, summary, list filter) and the map
  // stays exactly where the user has put it.
  const handleBarangayClick = (bgyName) => {
    setFocus(null);
    const matchingOption = barangays.find(
      (b) => normalizeBgy(b) === normalizeBgy(bgyName)
    );
    if (matchingOption) {
      setQuietKey((key) => key + 1);
      setBarangayFilter(matchingOption);
      if (isHouseholdMode) setSelectedItemId(null);
    }
  };
  // Clear selection, or a click on empty map while a barangay is selected: deselect, map unmoved.
  const clearBarangayQuietly = () => {
    setQuietKey((key) => key + 1);
    setBarangayFilter("All Barangays");
    setSelectedItemId(null);
  };
  const emptyMapClickRef = useRef(null);
  emptyMapClickRef.current = () => {
    if (!focus && barangayFilter !== "All Barangays") clearBarangayQuietly();
  };
  // Bound boundary layers keep working with the latest data: in establishment
  // mode the layer is not rebuilt on refresh, so its tooltips update in place.
  const barangayClickRef = useRef(handleBarangayClick);
  barangayClickRef.current = handleBarangayClick;
  const boundaryLayers = useRef(new Map());
  const tooltipForRef = useRef(tooltipFor);
  tooltipForRef.current = tooltipFor;
  useEffect(() => {
    if (!isEstablishmentMode) return;
    boundaryLayers.current.forEach((layer, bgyName) => {
      layer.setTooltipContent?.(tooltipForRef.current(bgyName));
    });
  }, [barangayAggregates, isEstablishmentMode]);

  const onEachFeature = (feature, layer) => {
    if (feature.properties && feature.properties.NAME_3) {
      const bgyName = feature.properties.NAME_3;

      layer.bindTooltip(tooltipFor(bgyName), { sticky: true });
      boundaryLayers.current.set(bgyName, layer);

      layer.on({
        click: (event) => {
          // Leaflet lets a layer click reach the map too: stop it, or the map would read it as a click on empty map.
          if (event) L.DomEvent.stopPropagation(event);
          barangayClickRef.current(bgyName);
        },
      });
    }
  };

  const itemName = (item) => isHouseholdMode
    ? item.household_head
    : isCommunityMode
    ? item.complainant_name || "Anonymous Citizen"
    : item.business_name;
  const itemStatusLabel = (item) => isHouseholdMode
    ? formatHouseholdStatus(item.status)
    : isCommunityMode
    ? formatReportStatus(item.status)
    : formatEstablishmentStatus(item.compliance_status);

  // One row per record. The chosen record is this row (highlighted, with its own action): there is no
  // separate detail card above the list, so nothing is shown twice and nothing can overlap.
  const renderGisItem = (item) => {
    const pinColor = getPinColor(item, mapMode);
    const isSelected = selectedItem?.id === item.id;

    return (
      <div key={`${mapMode}-list-${item.id}`} className={`gis-row ${isSelected ? "selected" : ""}`}>
        <button
          type="button"
          className={`gis-item ${isSelected ? "active" : ""}`}
          aria-current={isSelected ? "true" : undefined}
          onClick={() => setSelectedItemId(item.id)}
        >
          <span className="dot" style={{ background: pinColor }} />

          <span className="gis-item-text">
            <strong className="gis-item-name">{itemName(item)}</strong>
            <span className="gis-item-sub">
              <small className="gis-item-meta">
                {isHouseholdMode
                  ? `${item.household_code} · Brgy. ${item.barangay}`
                  : isCommunityMode
                  ? `${item.complaint_id} · Brgy. ${item.barangay}`
                  : `${item.business_type_name || "Establishment"} · Brgy. ${item.barangay}`}
              </small>
              <span className={`status-pill gis-item-pill ${statusClass(itemStatusLabel(item))}`}>
                {itemStatusLabel(item)}
              </span>
            </span>
            {!item.position ? (
              <small className="gis-item-note">
                {isCommunityMode ? "Location unavailable for mapping" : "Missing or unusable coordinates — not mapped"}
              </small>
            ) : null}
          </span>
        </button>
        {isSelected && !focus ? (
          <button type="button" className="gis-row-open" onClick={() => openRecord(item)}>
            {openLabel}
          </button>
        ) : null}
      </div>
    );
  };

  const householdUnavailable = isHouseholdMode && (householdGis.loading || Boolean(householdGis.error));

  if (loading) {
    return <div className="sanitary-gis-page" role="status">Loading Sanitary GIS map...</div>;
  }

  if (error) return <div className="sanitary-gis-page" role="alert">Unable to load Sanitary GIS map: {error}</div>;

  return (
    <div className="sanitary-gis-page">
      <div className="sanitary-page-header">
        <h2>Sanitary GIS Map</h2>
        <p>
          Accurate geographic visualization of establishments, households, and
          community concerns across Mauban
        </p>
      </div>

      <div className="gis-mode-toggle">
        <button
          type="button"
          className={mapMode === "establishments" ? "active" : ""}
          onClick={() => handleModeChange("establishments")}
        >
          Establishments
        </button>

        <button
          type="button"
          className={mapMode === "households" ? "active" : ""}
          onClick={() => handleModeChange("households")}
        >
          Households
        </button>

        <button
          type="button"
          className={mapMode === "community_reports" ? "active" : ""}
          onClick={() => handleModeChange("community_reports")}
        >
          Community Reports
        </button>
      </div>

      {!isHouseholdMode && !isCommunityMode ? (
        <label className="gis-show-archived">
          <input
            type="checkbox"
            checked={showArchived}
            onChange={(event) => setShowArchived(event.target.checked)}
          />
          Show archived establishments (grey)
        </label>
      ) : null}

      {isHouseholdMode && householdGis.loading ? <p role="status">Loading household GIS records...</p> : null}
      {isHouseholdMode && householdGis.error ? (
        <div role="alert">
          Unable to load household GIS records: {householdGis.error}
          <button type="button" onClick={() => {
            setHouseholdGis({ rows: [], loading: true, error: "" });
            setHouseholdRequestKey((key) => key + 1);
          }}>Retry household GIS</button>
        </div>
      ) : null}

      {isHouseholdMode ? <p>Markers use stored household coordinates. Location accuracy and GPS provenance are not verified.</p> : null}

      <div className="gis-toolbar">
        <div className="gis-left-controls">
          <label htmlFor="gis-status">Status:</label>

          <select
            id="gis-status"
            value={statusFilter}
            onChange={(event) => {
              setFocus(null);
              setStatusFilter(event.target.value);
              if (isHouseholdMode) setSelectedItemId(null);
            }}
          >
            {(isCommunityMode
              ? communityReportStatusFilters
              : isHouseholdMode
              ? householdStatusFilters
              : establishmentStatusFilters
            ).map((status) => (
              <option key={status.value} value={status.value}>
                {status.label}
              </option>
            ))}
          </select>

          <label htmlFor="gis-barangay">Barangay:</label>

          <select
            id="gis-barangay"
            value={barangayFilter}
            onChange={(event) => {
              setFocus(null);
              setBarangayFitKey((key) => key + 1);
              setBarangayFilter(event.target.value);
              if (isHouseholdMode) setSelectedItemId(null);
            }}
          >
            {barangays.map((b) => (
              <option key={b} value={b}>
                {b === "All Barangays" ? "All Mauban Barangays" : `Brgy. ${b}`}
              </option>
            ))}
          </select>
        </div>

        <div className="gis-layer-toggle">
          <button
            type="button"
            className="gis-reset-btn"
            title="Reset filters and map view"
            onClick={handleResetView}
          >
            <FiRefreshCw style={{ marginRight: "4px" }} /> Reset View
          </button>

          <button
            type="button"
            className={mapLayer === "street" ? "active" : ""}
            onClick={() => setMapLayer("street")}
          >
            Street
          </button>

          <button
            type="button"
            className={mapLayer === "satellite" ? "active" : ""}
            onClick={() => setMapLayer("satellite")}
          >
            Satellite
          </button>
        </div>

        {/* Dynamic Legend */}
        <div className="gis-legend">
          {isCommunityMode ? (
            <>
              <span><MarkerGlyph kind="megaphone" color="#dc2626" /> Pending</span>
              <span><MarkerGlyph kind="megaphone" color="#f59e0b" /> Under Investigation</span>
              <span><MarkerGlyph kind="megaphone" color="#16a34a" /> Resolved</span>
            </>
          ) : isHouseholdMode ? (
            <>
              {householdStatusFilters.slice(1).map(({ value, label }) => (
                <span key={value}><HouseGlyph color={getPinColor({ status: value }, "households")} />{label}</span>
              ))}
              <span><HouseGlyph color={getPinColor({ status: "" }, "households")} />Unknown status</span>
            </>
          ) : (
            <>
              {establishmentStatusFilters.slice(1).map(({ value, label }) => (
                <span key={value}><MarkerGlyph kind="building" color={getPinColor({ compliance_status: value }, "establishments")} />{label}</span>
              ))}
              <span><MarkerGlyph kind="building" color="#0f766e" />Unknown status</span>
            </>
          )}
        </div>
      </div>

      {/* Summary Counters */}
      {!householdUnavailable ? <div
        className="gis-map-summary-row"
        style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}
      >
        {isCommunityMode ? (
          <>
            <MapSummaryCard label="Total Reports" value={sortedItems.length} color="#3b82f6" />
            <MapSummaryCard
              label="Pending"
              value={sortedItems.filter((i) => i.status === "pending").length}
              color="#dc2626"
            />
            <MapSummaryCard
              label="Under Investigation"
              value={sortedItems.filter((i) => i.status === "investigating").length}
              color="#f59e0b"
            />
            <MapSummaryCard
              label="Resolved"
              value={sortedItems.filter((i) => i.status === "resolved").length}
              color="#16a34a"
            />
          </>
        ) : isHouseholdMode ? (
          <>
            <MapSummaryCard label="Total Households" value={sortedItems.length} color="#3b82f6" />
            <MapSummaryCard label="Mapped" value={filteredItems.length} />
            <MapSummaryCard label="Missing or unusable coordinates" value={sortedItems.length - filteredItems.length} />
            {householdStatusFilters.slice(1).map(({ value, label }) => (
              <MapSummaryCard key={value} label={label} value={sortedItems.filter((item) => item.status === value).length}
                color={getPinColor({ status: value }, "households")} />
            ))}
            <MapSummaryCard label="Unknown status" value={sortedItems.filter((item) => !householdStatusFilters.slice(1).some((entry) => entry.value === item.status)).length} color="#64748b" />
          </>
        ) : (
          <>
            <MapSummaryCard label="Total Establishments" value={sortedItems.length} color="#3b82f6" />
            <MapSummaryCard label="Mapped" value={filteredItems.length} />
            <MapSummaryCard label="Missing or unusable coordinates" value={sortedItems.length - filteredItems.length} />
            {establishmentStatusFilters.slice(1).map(({ value, label }) => (
              <MapSummaryCard key={value} label={label} value={sortedItems.filter((i) => i.compliance_status === value).length}
                color={getPinColor({ compliance_status: value }, "establishments")} />
            ))}
            <MapSummaryCard label="Unknown status" value={sortedItems.filter((i) => !establishmentStatusFilters.slice(1).some((s) => s.value === i.compliance_status)).length} color="#0f766e" />
          </>
        )}
      </div> : null}

      {focus && !householdUnavailable ? (
        <div className="gis-focus-banner" role="status" aria-label="Map focus">
          <span>Showing only: <strong>{focusItem ? focusName : "record not found"}</strong></span>
          <button type="button" onClick={() => setFocus(null)}>Show all</button>
        </div>
      ) : null}

      <div className="gis-layout">
        <div className="gis-map">
          {bandedFeature ? <HouseholdBandsDefs shares={householdShares} feature={bandedFeature} /> : null}
          <MapContainer
            center={maubanCenter}
            zoom={14}
            style={{ height: "100%", width: "100%" }}
            zoomControl
          >
            <TileLayer attribution={tileLayer.attribution} url={tileLayer.url} />

            <RemovedMapGuard />
            <EmptyMapClick onEmptyClick={() => emptyMapClickRef.current?.()} />

            <FitMapToItems
              items={markerItems}
              focusId={focus?.id ?? null}
              selectedItemId={selectedItemId}
              barangayFilter={barangayFilter}
              resetKey={resetKey}
              barangayFitKey={barangayFitKey}
              quietKey={quietKey}
              preferItemBounds={isHouseholdMode}
              ready={!householdUnavailable}
              fitOnIntentOnly={isEstablishmentMode}
              intentKey={`${mapMode}|${statusFilter}`}
            />

            {/* GeoJSON Boundary Layer across all modes */}
            <GeoJSON
              key={`geojson-${mapMode}-${barangayFilter}-${statusFilter}${isEstablishmentMode ? "" : `-${JSON.stringify(barangayAggregates)}`}${bandsKey ? `-bands-${bandsKey}` : ""}`}
              data={maubanBarangaysGeoJSON}
              style={geoJsonStyle}
              onEachFeature={onEachFeature}
            />

            {/* Color-Coded Map Markers across all modes */}
            {markerItems.map((item) => {
              const isSelected = selectedItem?.id === item.id;
              const pinColor = getPinColor(item, mapMode);
              // Named by what it is and its status; a report never carries the reporter's name or phone number.
              const markerName = isHouseholdMode
                ? `${item.household_head} — ${formatHouseholdStatus(item.status)}`
                : isCommunityMode
                ? `${item.complaint_id || item.category || "Report"} — ${formatReportStatus(item.status)}`
                : `${item.business_name} — ${formatEstablishmentStatus(item.compliance_status)}`;
              const pinIcon = isHouseholdMode
                ? createHouseIcon(pinColor, markerName, isSelected)
                : createSiteIcon(isCommunityMode ? "megaphone" : "building", pinColor, markerName, isSelected);
              const catMeta = isCommunityMode ? getCategoryMeta(item.category) : null;

              return (
                <Marker
                  key={`${mapMode}-marker-${item.id}`}
                  ref={focus && focusItem?.id === item.id ? focusMarkerRef : undefined}
                  title={markerName}
                  position={item.position}
                  icon={pinIcon}
                  eventHandlers={{
                    click: () => setSelectedItemId(item.id),
                  }}
                >
                  <Popup eventHandlers={isEstablishmentMode ? KEEP_MAP_STILL_ON_UPDATE : undefined}>
                   <div className="gis-popup-open-area" onClick={() => openRecord(item)}>
                    {isCommunityMode ? (
                      <div className="gis-popup-card">
                        <div className="gis-popup-header">
                          <span
                            style={{
                              fontSize: "11px",
                              fontWeight: "800",
                              padding: "3px 8px",
                              borderRadius: "999px",
                              background: catMeta.bg,
                              color: catMeta.color,
                            }}
                          >
                            {catMeta.icon} {catMeta.label}
                          </span>
                          <span className={`status-pill ${statusClass(item.status)}`}>
                            {formatReportStatus(item.status)}
                          </span>
                        </div>
                        <h4 className="gis-popup-title">
                          {item.complainant_name || "Anonymous Citizen"}
                        </h4>
                        <p className="gis-popup-meta">
                          {item.complaint_id} • Brgy. {item.barangay}
                        </p>
                        {item.description ? (
                          <p className="gis-popup-desc">
                            "{item.description.length > 85
                              ? item.description.substring(0, 85) + "..."
                              : item.description}"
                          </p>
                        ) : null}
                        {item.inspection_scheduled_date ? (
                          <div className="gis-popup-scheduled">
                            <span>
                              Inspection: <strong>{item.inspection_scheduled_date}</strong>
                            </span>
                            {item.assigned_inspector ? (
                              <span>
                                Inspector: <strong>{item.assigned_inspector}</strong>
                              </span>
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    ) : isHouseholdMode ? (
                      <div className="gis-popup-card">
                        <div className="gis-popup-header">
                          <span className={`status-pill ${statusClass(item.status)}`}>
                            {formatHouseholdStatus(item.status)}
                          </span>
                          <span className="gis-popup-code">{item.household_code}</span>
                        </div>
                        <h4 className="gis-popup-title">{item.household_head}</h4>
                        <p className="gis-popup-meta">
                          Brgy. {item.barangay} •{" "}
                          {item.total_members || item.male_count + item.female_count} Members
                        </p>
                        <p className="gis-popup-address">
                          {item.address || `Brgy. ${item.barangay}, Mauban, Quezon`}
                        </p>
                        <div className="gis-popup-details">
                          <div>
                            <span>Toilet:</span>{" "}
                            <strong>{item.toilet_type_label || item.toilet_type}</strong>
                          </div>
                          <div>
                            <span>Water Access:</span>{" "}
                            <strong>{item.water_level_label || item.water_level}</strong>
                          </div>
                          <div>
                            <span>Waste Disposal:</span>{" "}
                            <strong>{item.waste_disposal_label || item.waste_disposal}</strong>
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="gis-popup-card">
                        <div className="gis-popup-header">
                          <span
                            className={`status-pill ${statusClass(
                              formatEstablishmentStatus(item.compliance_status)
                            )}`}
                          >
                            {formatEstablishmentStatus(item.compliance_status)}
                          </span>
                          <span className="gis-popup-code">
                            {item.permit_number || "NO PERMIT"}
                          </span>
                        </div>
                        <h4 className="gis-popup-title">{item.business_name}</h4>
                        <p className="gis-popup-meta">
                          {item.business_type_name || "Commercial"} • Brgy. {item.barangay}
                        </p>
                        <p className="gis-popup-address">{item.address}</p>
                        <div className="gis-popup-details">
                          <div>
                            <span>Owner:</span> <strong>{item.owner_name}</strong>
                          </div>
                          <div>
                            <span>Permit Status:</span>{" "}
                            <strong>{item.permit_status_label || item.permit_status}</strong>
                          </div>
                          {item.permit_expiry_date ? (
                            <div>
                              <span>Valid Until:</span>{" "}
                              <strong>{item.permit_expiry_date}</strong>
                            </div>
                          ) : null}
                        </div>
                      </div>
                    )}
                    <button
                      type="button"
                      className="gis-popup-open"
                      onClick={(event) => { event.stopPropagation(); openRecord(item); }}
                    >
                      {openLabel}
                    </button>
                   </div>
                  </Popup>
                </Marker>
              );
            })}
          </MapContainer>

          {focus && !focusLoading && !householdUnavailable && !focusedMarkerShown ? (
            <div className="gis-map-empty-overlay gis-focus-message">
              <FiMapPin style={{ marginRight: "6px" }} />
              {focusItem ? (
                <>
                  <span>No location recorded for {focusName}</span>
                  <button type="button" className="gis-popup-open" onClick={() => openRecord(focusItem)}>{openLabel}</button>
                </>
              ) : (
                <span>That record could not be found.</span>
              )}
            </div>
          ) : null}

          {!focus && !filteredItems.length && !householdUnavailable ? (
            <div className="gis-map-empty-overlay" role="status">
              <FiMapPin style={{ marginRight: "6px" }} />
              {sortedItems.length
                ? isCommunityMode ? "Matching reports have no map-eligible location; no markers can be shown." : "Matching records have missing or unusable coordinates; no markers can be shown."
                : "No records match the current status and barangay filters."}
            </div>
          ) : null}

          <button
            type="button"
            className="gis-layer-btn"
            aria-label="Toggle map layer"
            title="Toggle map layer"
            onClick={() =>
              setMapLayer((current) =>
                current === "street" ? "satellite" : "street"
              )
            }
          >
            <FiLayers />
          </button>
        </div>

        <aside className="gis-side">
          <h3 className="gis-side-title">
            {isHouseholdMode
              ? "Household Records"
              : isCommunityMode
              ? "Community Reports"
              : "Establishment Records"}
            {householdUnavailable ? null : <span className="gis-side-count">{visibleListItems.length}</span>}
          </h3>

          {selectedBarangayName && !householdUnavailable ? (
            <HouseholdBarangaySummary
              name={selectedBarangayName}
              shares={householdShares}
              onClear={clearBarangayQuietly}
            />
          ) : null}

          {selectionDropped ? (
            <p className="gis-empty" role="status" aria-label="Selected establishment">
              The selected establishment no longer matches the current filters.
            </p>
          ) : null}

          <div className="gis-list" ref={listRef}>
            {householdUnavailable ? (
              <p className="gis-empty">{householdGis.loading ? "Household records are loading." : "Household records unavailable."}</p>
            ) : visibleListItems.length ? (
              visibleListItems.map(renderGisItem)
            ) : (
              <p className="gis-empty">
                No records found matching the active filters.
              </p>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}

/** The gradient itself. Its own zero-size SVG, so it does not depend on Leaflet's renderer. */
function HouseholdBandsDefs({ shares, feature }) {
  const { x2, y2 } = gradientVector(feature);
  return (
    <svg width="0" height="0" aria-hidden="true" focusable="false" style={{ position: "absolute" }}>
      <defs>
        <linearGradient id={HOUSEHOLD_BANDS_ID} x1="0" y1="0" x2={x2} y2={y2}>
          {bandStops(shares).map((stop, index) => (
            <stop key={index} offset={stop.offset} stopColor={stop.color} />
          ))}
        </linearGradient>
      </defs>
    </svg>
  );
}

function HouseholdBarangaySummary({ name, shares, onClear }) {
  const { total, counts } = shares;
  const percent = (count) => Math.round((100 * count) / total);
  const largest = largestStatuses(counts);
  const rows = ["violation", "for_completion", "good_standing", ...(counts.unknown ? ["unknown"] : [])];
  return (
    <section className="gis-barangay-summary" aria-label="Household status of the selected barangay">
      <div className="gis-barangay-summary-head">
        <h4>Brgy. {name}</h4>
        <button type="button" className="gis-ghost-button" onClick={onClear}>Clear selection</button>
      </div>
      {total === 0 ? (
        <p>No surveyed households</p>
      ) : (
        <>
          <div className="gis-band-bar" aria-hidden="true">
            {["violation", "for_completion", "good_standing"].map((status) => {
              const count = status === "good_standing" ? counts.good_standing + counts.unknown : counts[status];
              return count ? <i key={status} style={{ width: `${(100 * count) / total}%`, background: HOUSEHOLD_BAND_COLORS[status] }} /> : null;
            })}
          </div>
          <ul>
            {rows.map((status) => (
              <li key={status} className={largest.includes(status) ? "largest" : ""}>
                <i style={{ background: status === "unknown" ? HOUSEHOLD_BAND_COLORS.good_standing : HOUSEHOLD_BAND_COLORS[status] }} />
                <span>{bandStatusLabels[status]}</span>
                <strong>{counts[status]}</strong>{" "}
                <span className="gis-band-percent">({percent(counts[status])}%)</span>
              </li>
            ))}
          </ul>
          <p>Total: {total} {total === 1 ? "household" : "households"}</p>
          <p className="gis-band-largest">
            {largest.length === 1
              ? `${bandStatusLabels[largest[0]]} is the largest: ${counts[largest[0]]} of ${total} (${percent(counts[largest[0]])}%)`
              : `${joinNames(largest.map((status) => bandStatusLabels[status]))} are tied as the largest: ${counts[largest[0]]} of ${total} (${percent(counts[largest[0]])}%) each`}
          </p>
          {counts.unknown ? (
            <p className="gis-band-note">Households with an unknown status are shown with the green band, as on the mobile app.</p>
          ) : null}
        </>
      )}
    </section>
  );
}

function MapSummaryCard({ label, value, color }) {
  return (
    <div className="gis-map-summary-card">
      <span style={color ? { color } : undefined}>{label}</span>
      <strong style={color ? { color } : undefined}>{value}</strong>
    </div>
  );
}

/** Leaflet's zoom timer must not run on a map that has been removed (see utils/leafletSafety.js). It
 * comes before the components that move the map, so it is in place before the first animation. */
function RemovedMapGuard() {
  const map = useMap();
  useEffect(() => guardRemovedMapZoomEnd(map), [map]);
  return null;
}

/** Scrolls ONLY the side panel so [row] shows in it. Never the window. */
function revealRowInPanel(row, panel) {
  const rowBox = row.getBoundingClientRect();
  const panelBox = panel.getBoundingClientRect();
  if (rowBox.top < panelBox.top) panel.scrollTop -= panelBox.top - rowBox.top;
  else if (rowBox.bottom > panelBox.bottom) panel.scrollTop += rowBox.bottom - panelBox.bottom;
}

/** A click on empty map (polygon clicks are stopped before they get here). */
function EmptyMapClick({ onEmptyClick }) {
  const map = useMap();
  useEffect(() => {
    if (typeof map.on !== "function") return undefined;
    const handler = () => onEmptyClick();
    map.on("click", handler);
    return () => map.off?.("click", handler);
  }, [map, onEmptyClick]);
  return null;
}

function FitMapToItems({ items, focusId = null, selectedItemId, barangayFilter, resetKey, barangayFitKey = 0, quietKey = 0, preferItemBounds, ready, fitOnIntentOnly = false, intentKey = "" }) {
  const map = useMap();
  const fittedHouseholdView = useRef(null);
  // Establishment mode: the view only moves for a user intent (selection,
  // barangay, status, mode, reset) or the first fit with records, never for a
  // data refresh, including changed coordinates (markers move, the map does not).
  const fittedIntent = useRef(null);
  // Leaving focus mode ("Show all") shows every marker again without moving the map.
  const lastFocusId = useRef(focusId);
  // A barangay chosen on the map moves nothing; one chosen from the dropdown fits the map to it once.
  const lastQuietKey = useRef(quietKey);
  const lastBarangayFitKey = useRef(barangayFitKey);

  useEffect(() => {
    const quiet = quietKey !== lastQuietKey.current;
    lastQuietKey.current = quietKey;
    const dropdownChoice = barangayFitKey !== lastBarangayFitKey.current;
    lastBarangayFitKey.current = barangayFitKey;
    if (!ready) return undefined;
    if (fitOnIntentOnly) {
      const intent = JSON.stringify([intentKey, selectedItemId, barangayFilter, resetKey]);
      if (fittedIntent.current && fittedIntent.current.intent === intent &&
          (fittedIntent.current.hadItems || !items.length)) return undefined;
      fittedIntent.current = { intent, hadItems: items.length > 0 };
    } else {
      fittedIntent.current = null;
    }
    const viewKey = JSON.stringify([items.map(({ id, position }) => [id, position]), selectedItemId, barangayFilter, resetKey]);
    const leavingFocus = lastFocusId.current != null && focusId == null;
    lastFocusId.current = focusId;
    if (quiet) {
      // Selected on the map: the new list of markers is shown, the view stays.
      fittedHouseholdView.current = preferItemBounds ? viewKey : null;
      return undefined;
    }
    if (leavingFocus) {
      fittedHouseholdView.current = preferItemBounds ? viewKey : null;
      return undefined;
    }
    if (preferItemBounds && fittedHouseholdView.current === viewKey) return undefined;
    const fitView = () => {
      fittedHouseholdView.current = preferItemBounds ? viewKey : null;
      // The Barangay dropdown: fit the whole barangay, with room around it and never closer than
      // needed to show it (maxZoom 15), animated once.
      if (dropdownChoice && barangayFilter && barangayFilter !== "All Barangays") {
        const chosen = maubanBarangaysGeoJSON?.features?.find(
          (f) => f.properties?.NAME_3?.toLowerCase().trim() === barangayFilter.toLowerCase().trim()
        );
        if (chosen) {
          try {
            const bounds = L.geoJSON(chosen).getBounds();
            if (bounds.isValid()) {
              map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
              return;
            }
          } catch (e) {
            // fall through to the usual fit
          }
        }
      }
      if (selectedItemId) {
        const selected = items.find((i) => i.id === selectedItemId);
        if (selected && selected.position) {
          if (preferItemBounds) map.setView(selected.position, 16, { animate: false });
          else map.flyTo(selected.position, 16, { duration: 0.5 });
          return;
        }
      }

      // Auto-fit to selected barangay polygon
      if ((!preferItemBounds || !items.length) && barangayFilter && barangayFilter !== "All Barangays") {
        const feature = maubanBarangaysGeoJSON?.features?.find(
          (f) =>
            f.properties?.NAME_3?.toLowerCase().trim() ===
            barangayFilter.toLowerCase().trim()
        );
        if (feature) {
          try {
            const geoJsonLayer = L.geoJSON(feature);
            const bounds = geoJsonLayer.getBounds();
            if (bounds.isValid()) {
              map.fitBounds(bounds, { padding: [40, 40], maxZoom: 16 });
              return;
            }
          } catch (e) {
            // fallback to items bounds
          }
        }
      }

      if (!items.length) {
        map.setView(maubanCenter, 13.5, preferItemBounds ? { animate: false } : undefined);
        return;
      }

      if (items.length === 1) {
        map.setView(items[0].position, 15, preferItemBounds ? { animate: false } : undefined);
        return;
      }

      const bounds = items.map((item) => item.position);
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 16, ...(preferItemBounds ? { animate: false } : {}) });
    };
    if (preferItemBounds) {
      // Let a prior Leaflet CSS zoom finish before fitting rapidly changed household filters.
      map.stop();
      const timer = setTimeout(fitView, 300);
      return () => clearTimeout(timer);
    }
    fitView();
    return undefined;
  }, [items, map, focusId, selectedItemId, barangayFilter, resetKey, barangayFitKey, quietKey, preferItemBounds, ready, fitOnIntentOnly, intentKey]);

  return null;
}

export default SanitaryGISMap;
