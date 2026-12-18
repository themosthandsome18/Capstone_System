import RecordedLocation from "../components/RecordedLocation";
// Sitio is no longer asked (finding #5). The forms carry no Sitio, so no request sends one: an
// edit keeps the stored Sitio and a Barangay change makes the server clear it. A stored Sitio
// is still shown read-only where it was shown before.
import { applySitioPayload, useRecordSession } from "../components/SitioField";
import { useEffect, useMemo, useRef, useState } from "react";
import { requestedRecordId } from "../utils/requestedRecord";
import { useNavigate } from "react-router-dom";
import {
  FiAlertTriangle,
  FiDownload,
  FiDroplet,
  FiEdit2,
  FiEye,
  FiFilter,
  FiHome,
  FiMapPin,
  FiPlus,
  FiPrinter,
  FiSearch,
  FiShield,
  FiX,
} from "react-icons/fi";
import { datedCsvFilename, exportCsv } from "../../shared/csvExport";
import { useSanitationData } from "../context/SanitationDataContext";
import HouseholdFrontPhoto from "../components/HouseholdFrontPhoto";
import { ActivityPager } from "../../shared/pages/ActivityLogsPage";
import {
  BarangayPager,
  NoSurveyBarangays,
  OFF_PAGE_CLASS,
  useBarangayPage,
} from "../components/BarangayListControls";
import {
  STATUS_SEGMENTS,
  countStatusesByBarangay,
  needsAssistanceLabel,
  rankBarangaysByNeedsAssistance,
} from "../utils/householdRiskShare";
import "./HouseholdRecords.css";

export const OFFICIAL_MAUBAN_BARANGAYS = [
  "Abo-abo",
  "Alitap",
  "Baao",
  "Bagong Bayan",
  "Balaybalay",
  "Bato",
  "Cagbalete I",
  "Cagbalete II",
  "Cagsiay I",
  "Cagsiay II",
  "Cagsiay III",
  "Concepcion",
  "Daungan",
  "Liwayway",
  "Lual",
  "Lual Rural",
  "Lucutan",
  "Luya-luya",
  "Mabato",
  "Macasin",
  "Polo",
  "Remedios I",
  "Remedios II",
  "Rizaliana",
  "Rosario",
  "Sadsaran",
  "San Gabriel",
  "San Isidro",
  "San Jose",
  "San Lorenzo",
  "San Miguel",
  "San Rafael",
  "San Roque",
  "San Vicente",
  "Santa Lucia",
  "Santo Angel",
  "Santo Niño",
  "Santol",
  "Soledad",
  "Tapucan",
];

function toTitleCase(str) {
  if (!str) return "";
  return str.replace(/\b\w/g, (char) => char.toUpperCase());
}

function escapeHtml(value = "") {
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" };
  return String(value ?? "").replace(/[&<>"']/g, (character) => entities[character]);
}

export function printHouseholdProfile(record) {
  if (!record) return;

  const printedAt = new Intl.DateTimeFormat("en-PH", {
    year: "numeric",
    month: "long",
    day: "2-digit",
  }).format(new Date());

  const printWindow = window.open("", "_blank", "width=750,height=850");
  if (!printWindow) return;

  printWindow.document.write(`
    <!doctype html>
    <html>
      <head>
        <title>Household Sanitation Survey Profile - ${record.household_code}</title>
        <style>
          body { font-family: Arial, sans-serif; margin: 32px; color: #0f172a; line-height: 1.4; }
          .header { text-align: center; border-bottom: 2px solid #047857; padding-bottom: 12px; margin-bottom: 20px; }
          .header p { margin: 2px 0; font-size: 12px; color: #475569; }
          .header h1 { margin: 4px 0 2px; font-size: 19px; text-transform: uppercase; color: #065f46; letter-spacing: 0.5px; }
          .header h2 { margin: 2px 0 0; font-size: 13px; font-weight: 700; color: #1e293b; }
          .title-strip { background: #f0fdf4; border: 1px solid #bbf7d0; padding: 10px 14px; border-radius: 6px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; }
          .title-strip strong { font-size: 15px; color: #065f46; }
          .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px; }
          .box { border: 1px solid #cbd5e1; border-radius: 6px; padding: 10px; background: #fafafa; }
          .box span { display: block; font-size: 10px; font-weight: 800; text-transform: uppercase; color: #64748b; margin-bottom: 4px; }
          .box strong { font-size: 13px; color: #0f172a; }
          .section { border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px; margin-bottom: 16px; }
          .section h3 { margin: 0 0 6px; font-size: 12px; text-transform: uppercase; color: #475569; letter-spacing: 0.5px; }
          .signatures { display: grid; grid-template-columns: 1fr 1fr; gap: 60px; margin-top: 60px; }
          .sig-line { border-top: 1px solid #0f172a; text-align: center; padding-top: 6px; font-size: 12px; }
          .sig-line small { display: block; font-size: 10px; color: #64748b; margin-top: 2px; }
          @media print { body { margin: 16px; } }
        </style>
      </head>
      <body>
        <div class="header">
          <p>Republic of the Philippines • Province of Quezon</p>
          <h1>Municipality of Mauban</h1>
          <h2>Municipal Health Office — Sanitation Section</h2>
          <p style="margin-top: 4px; font-size: 11px;">Document Generated: ${printedAt}</p>
        </div>

        <div class="title-strip">
          <strong>HOUSEHOLD ENVIRONMENTAL SANITATION & WATER PROFILE</strong>
          <span>ID: ${record.household_code || "N/A"}</span>
        </div>

        <div class="grid">
          <div class="box">
            <span>Household Head</span>
            <strong>${record.household_head}</strong>
          </div>
          <div class="box">
            <span>House Number</span><strong>${record.house_number || "Not recorded"}</strong>
            ${record.sitio ? `<span>Sitio</span><strong>${escapeHtml(record.sitio)}</strong>` : ""}
            <span>Barangay & Existing combined address</span>
            <strong>Brgy. ${record.barangay} ${record.address ? "• " + record.address : ""}</strong>
          </div>
          <div class="box">
            <span>Total Family Members</span>
            <strong>${record.total_members} (Male: ${record.male_count}, Female: ${record.female_count})</strong>
          </div>
          <div class="box">
            <span>Toilet Facility (ZOD Standard)</span>
            <strong>${record.toilet_type_label || record.toilet_type}</strong>
          </div>
          <div class="box">
            <span>Water Access Level</span>
            <strong>${record.water_level_label || record.water_level}</strong>
          </div>
          <div class="box">
            <span>Water Sources</span>
            <strong>${record.water_source || "None recorded"}</strong>
          </div>
          <div class="box">
            <span>Waste Disposal System</span>
            <strong>${record.waste_disposal_label || record.waste_disposal}</strong>
          </div>
          <div class="box">
            <span>Compliance Classification</span>
            <strong>${record.status_label || record.status}</strong>
          </div>
        </div>

        <div class="section">
          <h3>Sanitary Inspector Survey & Assessment Remarks</h3>
          <p style="white-space: pre-wrap;">${record.remarks ? escapeHtml(record.remarks) : "Standard residential sanitation survey profile recorded under DOH and LGU Mauban Zero Open Defecation guidelines."}</p>
        </div>

        <div class="signatures">
          <div class="sig-line">
            <strong>Sanitary Inspector / Barangay Health Worker</strong>
            <small>Field Surveyor</small>
          </div>
          <div class="sig-line">
            <strong>Municipal Health Officer (MHO)</strong>
            <small>Attested & Verified</small>
          </div>
        </div>
      </body>
    </html>
  `);
  printWindow.document.close();
  printWindow.focus();
}

const statusOptions = [
  { value: "all", label: "All Status" },
  { value: "good_standing", label: "Good Standing" },
  { value: "for_completion", label: "For Compliance" },
  { value: "violation", label: "Needs Assistance" },
];

const toiletOptions = [
  { value: "water_sealed", label: "Water-Sealed" },
  { value: "pour_flush", label: "Pour Flush" },
  { value: "pit_latrine", label: "Pit Latrine" },
  { value: "none", label: "None" },
];

const septicTankOptions = [
  { value: "bottomless", label: "Bottomless" },
  { value: "vault_sealed", label: "Vault-sealed" },
];

function isSepticApplicable(toiletType) {
  return toiletType === "water_sealed" || toiletType === "pour_flush";
}

function isMissingSepticValue(value) {
  return value === null || value === undefined || value === "";
}

function isUnsupportedSepticValue(value) {
  return (
    !isMissingSepticValue(value) &&
    value !== "septic_tank" &&
    !septicTankOptions.some((option) => option.value === value)
  );
}

const waterLevelOptions = [
  { value: "level_1", label: "Level 1" },
  { value: "level_2", label: "Level 2" },
  { value: "level_3", label: "Level 3" },
];

const WATER_SOURCE_OPTIONS = [
  "Deep well", "Poso-shallow well", "Spring", "Barangay water system", "Other",
].map((value) => ({ value, label: value }));

const wasteOptions = [
  { value: "collected", label: "Collected by LGU" },
  { value: "composted", label: "Composted" },
  { value: "burned", label: "Burned" },
  { value: "dumped", label: "Dumped" },
];

// The household status is AUTOMATIC (owner decision before the defense): the server computes it on
// every save (compute_household_status) and ignores any status sent. The form previews it with the
// SAME rule; householdStatusRule.fixture.json is the shared table both sides are tested against.
const TOILET_SCORE = { water_sealed: 3, pour_flush: 2, pit_latrine: 1 };
const WATER_SCORE = { level_3: 3, level_2: 2, level_1: 1 };
const WASTE_SCORE = { collected: 3, composted: 2, burned: 1 };
const scoreOf = (table, value) => (Object.prototype.hasOwnProperty.call(table, value) ? table[value] : null);

/** The status the server will store for these answers, or null while they are not all chosen. */
export function computeHouseholdStatus({ toilet_type: toilet, water_level: water, waste_disposal: waste }) {
  if (toilet === "none" || waste === "dumped" || water === "none") return "violation";
  const parts = [scoreOf(TOILET_SCORE, toilet), scoreOf(WATER_SCORE, water), scoreOf(WASTE_SCORE, waste)];
  if (parts.includes(null)) return null;
  const score = parts.reduce((sum, part) => sum + part, 0);
  if (score >= 7) return toilet === "pit_latrine" ? "for_completion" : "good_standing";
  if (score >= 4) return "for_completion";
  return "violation";
}

export const HOUSEHOLD_PAGE_SIZES = [10, 25, 50];

const emptyForm = {
  first_name: "",
  last_name: "",
  household_head: "",
  barangay: "",
  address: "",
  house_number: "",
  male_count: 0,
  female_count: 0,
  toilet_type: "none",
  septic_tank_type: null,
  water_level: "",
  water_source: "",
  waste_disposal: "collected",
  last_survey_date: new Date().toISOString().slice(0, 10),
  remarks: "",
};

const EDITABLE_HOUSEHOLD_FIELDS = [
  "household_head",
  "barangay",
  "address",
  "house_number",
  "sitio",
  "sitio_reference",
  "male_count",
  "female_count",
  "toilet_type",
  "septic_tank_type",
  "water_source",
  "water_level",
  "waste_disposal",
  "remarks",
  "latitude",
  "longitude",
  "last_survey_date",
];

// The backend stores these as PositiveIntegerField (not PositiveBigIntegerField).
const MAX_MEMBER_COUNT = 2147483647;
const MEMBER_COUNT_ERROR = "Enter a whole number from 0 to 2147483647.";
// The arrows and spinner stop at 99 (same as the staff app); typing keeps the limit above.
const MEMBER_STEP_MAX = 99;

function parseMemberCount(value) {
  if ((typeof value !== "string" && typeof value !== "number") || !/^[0-9]+$/.test(String(value))) {
    return null;
  }
  const count = Number(value);
  return Number.isSafeInteger(count) && count <= MAX_MEMBER_COUNT ? count : null;
}

function hasInvalidMemberCounts(form) {
  return parseMemberCount(form.male_count) === null || parseMemberCount(form.female_count) === null;
}

export function buildHouseholdEditPayload(form, snapshot) {
  const payload = {};
  for (const field of EDITABLE_HOUSEHOLD_FIELDS) {
    // Coordinates are intentionally not represented by this form. Omitting them
    // from PATCH preserves the stored values under the backend partial-update contract.
    if (!(field in form)) continue;
    let current = form[field];
    let original = snapshot[field];
    if (field === "house_number" || field === "sitio") {
      // Optional fields may be absent in older payloads; compare text exactly.
      if ((current ?? "") !== (original ?? "")) payload[field] = current;
      continue;
    }
    if (field === "male_count" || field === "female_count") {
      current = Number(current) || 0;
      original = Number(original) || 0;
    }
    if (
      field === "septic_tank_type" &&
      isMissingSepticValue(current) &&
      isMissingSepticValue(original)
    ) {
      continue;
    }
    if (field === "last_survey_date" && (current === "" || current === null) && (original === "" || original === null || original === undefined)) {
      continue;
    }
    // Only member counts above are numeric. Preserve exact text, including
    // leading zeros and whitespace, while retaining null/undefined equivalence.
    if ((current ?? null) !== (original ?? null)) {
      payload[field] = field === "last_survey_date" && current === "" ? null : current;
    }
  }
  return payload;
}

function HouseholdRecords() {
  const navigate = useNavigate();
  const { barangays, householdRecords, householdDashboardData, householdStatus, householdReady,
    householdHasData, householdError, reloadHouseholds, error, createHousehold, updateHousehold } =
    useSanitationData();
  const householdPending = householdStatus === "idle" || householdStatus === "loading";

  const [barangayFilter, setBarangayFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  // Paging of the list (all rows are in the browser): a filter or search change goes back to page 1;
  // a refresh keeps the page while it still exists (the page is clamped to the last one).
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(HOUSEHOLD_PAGE_SIZES[0]);

  // Modal states
  const [viewRecord, setViewRecord] = useState(null);

  // The GIS map's card links here with ?household=<id>: open that household's details once.
  const requestedHouseholdId = requestedRecordId("household");
  const openedRequestedHousehold = useRef(null);
  useEffect(() => {
    if (!requestedHouseholdId || openedRequestedHousehold.current === requestedHouseholdId) return;
    const requested = (householdRecords || []).find((item) => String(item.id) === requestedHouseholdId);
    if (requested) {
      openedRequestedHousehold.current = requestedHouseholdId;
      setViewRecord(requested);
    }
  }, [householdRecords, requestedHouseholdId]);
  const [editRecord, setEditRecord] = useState(null);
  const [editSnapshot, setEditSnapshot] = useState(null);
  const [isAddOpen, setIsAddOpen] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  const sessionCurrent = useRecordSession(isAddOpen || Boolean(editRecord), () => {
    closeModals(); setForm(emptyForm); setSaving(false);
  });
  const barangayOptions = useMemo(() => {
    const officialBarangays = (barangays || [])
      .map((item) => item.name || item)
      .filter(Boolean);
    const set = new Set([
      ...OFFICIAL_MAUBAN_BARANGAYS,
      ...officialBarangays,
      ...householdRecords.map((item) => item.barangay).filter(Boolean),
    ]);
    const sorted = Array.from(set).sort((a, b) => a.localeCompare(b));
    return ["all", ...sorted];
  }, [barangays, householdRecords]);

  const barangayRecords = useMemo(() => {
    if (barangayFilter === "all") {
      return householdRecords;
    }

    return householdRecords.filter((item) => item.barangay === barangayFilter);
  }, [householdRecords, barangayFilter]);

  const summary = useMemo(() => {
    const total = barangayRecords.length;
    const withSanitaryFacility = barangayRecords.filter(
      (item) => item.toilet_type && item.toilet_type !== "none"
    ).length;
    const withWaterAccess = barangayRecords.filter((item) =>
      ["level_2", "level_3"].includes(item.water_level)
    ).length;
    const atRiskHouseholds = barangayRecords.filter(
      (item) => item.status === "violation"
    ).length;

    // Fallback to pre-aggregated dashboard data if "all" is active and records aren't loaded yet
    if (barangayFilter === "all" && householdDashboardData?.summary && !total) {
      return householdDashboardData.summary;
    }

    return {
      totalHouseholds: total,
      withSanitaryFacility,
      sanitaryFacilityCoverage: total
        ? Math.round((withSanitaryFacility / total) * 100)
        : 0,
      withWaterAccess,
      waterAccessCoverage: total
        ? Math.round((withWaterAccess / total) * 100)
        : 0,
      atRiskHouseholds,
    };
  }, [barangayFilter, householdDashboardData, barangayRecords]);

  // All barangays: Needs Assistance as a share of each barangay's own surveyed households,
  // highest first, then the barangays with no survey yet (see utils/householdRiskShare.js).
  // Counted from the loaded records (kept current after a save); the server's per-barangay
  // counts are used only while no record is loaded, like the summary above.
  const riskShareByBarangay = useMemo(() => {
    const counts = householdRecords.length
      ? countStatusesByBarangay(householdRecords)
      : householdDashboardData?.riskByBarangay || [];
    return rankBarangaysByNeedsAssistance(counts, barangayOptions.filter((name) => name !== "all"));
  }, [householdRecords, householdDashboardData, barangayOptions]);

  const toiletDistribution = useMemo(() => {
    let waterSealed = 0;
    let pourFlush = 0;
    let pitLatrine = 0;
    let none = 0;

    barangayRecords.forEach((item) => {
      if (item.toilet_type === "water_sealed") waterSealed++;
      else if (item.toilet_type === "pour_flush") pourFlush++;
      else if (item.toilet_type === "pit_latrine") pitLatrine++;
      else if (item.toilet_type === "none") none++;
    });

    return { waterSealed, pourFlush, pitLatrine, none };
  }, [barangayRecords]);

  const wasteDistribution = useMemo(() => {
    let collected = 0;
    let composted = 0;
    let burned = 0;
    let dumped = 0;

    barangayRecords.forEach((item) => {
      if (item.waste_disposal === "collected") collected++;
      else if (item.waste_disposal === "composted") composted++;
      else if (item.waste_disposal === "burned") burned++;
      else if (item.waste_disposal === "dumped") dumped++;
    });

    return { collected, composted, burned, dumped };
  }, [barangayRecords]);

  const waterDistribution = useMemo(() => {
    let level1 = 0;
    let level2 = 0;
    let level3 = 0;

    barangayRecords.forEach((item) => {
      if (item.water_level === "level_1") level1++;
      else if (item.water_level === "level_2") level2++;
      else if (item.water_level === "level_3") level3++;
    });

    return { level1, level2, level3 };
  }, [barangayRecords]);

  const filteredHouseholds = useMemo(() => {
    const keyword = search.trim().toLowerCase();

    return barangayRecords
      .filter((item) => {
        const searchText = [
          item.household_code,
          item.household_head,
          item.barangay,
          item.address,
          item.house_number,
          item.sitio,
          item.toilet_type_label,
          item.water_level_label,
          item.water_source,
          item.waste_disposal_label,
          item.status_label,
        ]
          .join(" ")
          .toLowerCase();

        const matchesSearch = searchText.includes(keyword);
        const matchesStatus =
          statusFilter === "all" || item.status === statusFilter;

        return matchesSearch && matchesStatus;
      })
      .sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at));
  }, [barangayRecords, search, statusFilter]);

  const lastPage = Math.max(1, Math.ceil(filteredHouseholds.length / pageSize));
  const currentPage = Math.min(Math.max(1, page), lastPage);
  const pagedHouseholds = filteredHouseholds.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  // One barangay: what its households' status and answers say (the bars by barangay are for All).
  const barangayBreakdown = useMemo(() => {
    const count = (test) => barangayRecords.filter(test).length;
    return {
      total: barangayRecords.length,
      status: [
        { key: "good_standing", label: "Good Standing", tone: "green", value: count((item) => item.status === "good_standing") },
        { key: "for_completion", label: "For Compliance", tone: "amber", value: count((item) => item.status === "for_completion") },
        { key: "violation", label: "Needs Assistance", tone: "red", value: count((item) => item.status === "violation") },
      ],
      risks: [
        { key: "no_toilet", label: "No toilet (None)", tone: "red", value: count((item) => item.toilet_type === "none") },
        { key: "dumped_or_burned", label: "Waste dumped or burned", tone: "amber",
          value: count((item) => item.waste_disposal === "dumped" || item.waste_disposal === "burned") },
        { key: "level_1", label: "Level I water", tone: "amber", value: count((item) => item.water_level === "level_1") },
      ],
    };
  }, [barangayRecords]);

  // Priority Area: the top-ranked barangay, out of its own households (never the municipal total).
  const highestRiskBarangay = riskShareByBarangay.surveyed[0]?.atRisk > 0
    ? riskShareByBarangay.surveyed[0]
    : null;

  const maxToiletValue = Math.max(
    toiletDistribution.waterSealed || 0,
    toiletDistribution.pourFlush || 0,
    toiletDistribution.pitLatrine || 0,
    toiletDistribution.none || 0,
    1
  );

  const maxWasteValue = Math.max(
    wasteDistribution.collected || 0,
    wasteDistribution.composted || 0,
    wasteDistribution.burned || 0,
    wasteDistribution.dumped || 0,
    1
  );

  function handleExport() {
    if (!householdReady) return;
    const headers = [
      "Household Code",
      "Household Head",
      "Barangay",
      "Existing combined address",
      "House Number",
      "Sitio",
      "Male Count",
      "Female Count",
      "Total Members",
      "Toilet Type",
      "Water Level",
      "Water Source",
      "Waste Disposal",
      "Status",
      "Last Survey Date",
      "Remarks",
    ];
    const rows = filteredHouseholds.map((item) => [
      item.household_code,
      item.household_head,
      item.barangay,
      item.address,
      item.house_number,
      item.sitio,
      item.male_count,
      item.female_count,
      item.total_members,
      item.toilet_type_label,
      item.water_level_label,
      item.water_source,
      item.waste_disposal_label,
      item.status_label,
      item.last_survey_date,
      item.remarks,
    ]);

    exportCsv(datedCsvFilename("household-records"), headers, rows);
  }

  function openAdd() {
    if (!householdReady) return;
    setForm(emptyForm);
    setEditSnapshot(null);
    setFormError("");
    setIsAddOpen(true);
  }

  function openEdit(record) {
    if (!householdReady) return;
    let firstName = "";
    let lastName = "";
    if (record.household_head) {
      if (record.household_head.includes(",")) {
        const parts = record.household_head.split(",");
        lastName = parts[0].trim();
        firstName = parts[1].trim();
      } else {
        const parts = record.household_head.trim().split(" ");
        if (parts.length > 1) {
          lastName = parts.pop();
          firstName = parts.join(" ");
        } else {
          firstName = record.household_head;
        }
      }
    }

    setForm({
      first_name: firstName,
      last_name: lastName,
      household_head: record.household_head || "",
      barangay: record.barangay || "",
      address: record.address || "",
      house_number: record.house_number ?? "",
      male_count: record.male_count ?? 0,
      female_count: record.female_count ?? 0,
      toilet_type: record.toilet_type || "none",
      septic_tank_type: record.septic_tank_type ?? "",
      water_level: record.water_level,
      water_source: record.water_source,
      waste_disposal: record.waste_disposal || "collected",
      last_survey_date: record.last_survey_date || "",
      remarks: record.remarks || "",
    });
    setEditSnapshot({
      ...record,
      first_name: firstName,
      last_name: lastName,
    });
    setFormError("");
    setEditRecord(record);
  }

  function closeModals() {
    setIsAddOpen(false);
    setEditRecord(null);
    setEditSnapshot(null);
    setViewRecord(null);
    setSaving(false);
    setFormError("");
  }

  function updateField(field, value) {
    setForm((prev) => {
      if (field === "toilet_type" && (
        !isSepticApplicable(value) ||
        (value !== prev.toilet_type && prev.septic_tank_type === "septic_tank")
      )) {
        return { ...prev, toilet_type: value, septic_tank_type: null };
      }
      return { ...prev, [field]: value };
    });
  }

  async function handleSaveAdd() {
    const requestCurrent = sessionCurrent.checkpoint();
    if (saving || !requestCurrent()) return;
    if (!householdReady) {
      setFormError("Household data is unverified. Retry loading before saving; your draft is retained.");
      return;
    }
    if (hasInvalidMemberCounts(form)) {
      setFormError("Check the household member counts.");
      return;
    }
    let finalHead = form.household_head.trim();
    if (form.last_name.trim() && form.first_name.trim()) {
      finalHead = `${form.last_name.trim()}, ${form.first_name.trim()}`;
    } else if (form.last_name.trim() || form.first_name.trim()) {
      finalHead = (form.last_name.trim() + " " + form.first_name.trim()).trim();
    }

    if (!finalHead) {
      setFormError("Household Head Last name or First name is required.");
      return;
    }
    if (!form.barangay.trim()) {
      setFormError("Barangay is required.");
      return;
    }
    if (isSepticApplicable(form.toilet_type) && isMissingSepticValue(form.septic_tank_type)) {
      setFormError("Septic tank type is required.");
      return;
    }
    if (!WATER_SOURCE_OPTIONS.some((option) => option.value === form.water_source)) {
      setFormError("Select a water source.");
      return;
    }
    if (!waterLevelOptions.some((option) => option.value === form.water_level)) {
      setFormError("Select a water level.");
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      const payload = {
        ...form,
        household_head: finalHead,
        male_count: parseMemberCount(form.male_count),
        female_count: parseMemberCount(form.female_count),
        last_survey_date: form.last_survey_date || null,
      };
      if (!isSepticApplicable(form.toilet_type)) {
        delete payload.septic_tank_type;
      }
      delete payload.sitio_source;
      await createHousehold(applySitioPayload(payload, form));
      if (!requestCurrent()) return;
      closeModals();
    } catch (err) {
      if (!requestCurrent()) return;
      setFormError(err?.message || "Failed to save household record.");
    } finally {
      if (requestCurrent()) setSaving(false);
    }
  }

  async function handleSaveEdit() {
    const requestCurrent = sessionCurrent.checkpoint();
    if (saving || !requestCurrent()) return;
    if (!householdReady) {
      setFormError("Household data is unverified. Retry loading before saving; your draft is retained.");
      return;
    }
    if (hasInvalidMemberCounts(form)) {
      setFormError("Check the household member counts.");
      return;
    }
    let finalHead = form.household_head.trim();
    if (form.last_name.trim() && form.first_name.trim()) {
      finalHead = `${form.last_name.trim()}, ${form.first_name.trim()}`;
    } else if (form.last_name.trim() || form.first_name.trim()) {
      finalHead = (form.last_name.trim() + " " + form.first_name.trim()).trim();
    }

    if (!finalHead) {
      setFormError("Household Head is required.");
      return;
    }
    if (!editRecord || !editSnapshot) {
      setFormError("This household record cannot be edited safely because its original values are unavailable.");
      return;
    }
    if (isUnsupportedSepticValue(editSnapshot.septic_tank_type)) {
      setFormError(
        `This record uses an unsupported legacy septic tank type (${editSnapshot.septic_tank_type}). It cannot be edited safely in this form.`
      );
      return;
    }
    const preservesLegacyMissingSeptic =
      isSepticApplicable(editSnapshot.toilet_type) &&
      form.toilet_type === editSnapshot.toilet_type &&
      isMissingSepticValue(editSnapshot.septic_tank_type) &&
      isMissingSepticValue(form.septic_tank_type);
    if (
      isSepticApplicable(form.toilet_type) &&
      isMissingSepticValue(form.septic_tank_type) &&
      !preservesLegacyMissingSeptic
    ) {
      setFormError("Septic tank type is required.");
      return;
    }
    const nextForm = {
      ...form,
      household_head:
        form.first_name === editSnapshot.first_name && form.last_name === editSnapshot.last_name
          ? editSnapshot.household_head ?? ""
          : finalHead,
    };
    const currentRecord = householdRecords.find((record) => String(record.id) === String(editRecord.id));
    if (!currentRecord) {
      setFormError("This household is no longer in the current data. Review the latest records before saving; your draft is retained.");
      return;
    }
    const draftChanges = buildHouseholdEditPayload(nextForm, editSnapshot);
    const refreshedChanges = buildHouseholdEditPayload(currentRecord, editSnapshot);
    const payload = applySitioPayload(buildHouseholdEditPayload(draftChanges, currentRecord), form);
    const conflicts = Object.keys(payload).filter((field) => Object.prototype.hasOwnProperty.call(refreshedChanges, field));
    if (conflicts.length) {
      setFormError(`This household has changed in ${conflicts.join(", ")}. Review the latest record before saving; your draft is retained.`);
      return;
    }
    if (!Object.keys(payload).length) {
      closeModals();
      return;
    }
    if (Object.prototype.hasOwnProperty.call(payload, "remarks")) {
      // The server refuses the edit (409 remarks_changed) if the remarks were changed
      // elsewhere (for example in the staff app) after this form was opened.
      payload.expected_remarks = editSnapshot.remarks ?? "";
    }
    setSaving(true);
    setFormError("");
    try {
      await updateHousehold(editRecord.id, applySitioPayload(payload, form));
      if (!requestCurrent()) return;
      closeModals();
    } catch (err) {
      if (!requestCurrent()) return;
      if (err?.status === 409 && err?.details?.code === "remarks_changed") {
        // Nothing was saved. Keep the form open with everything typed, say what happened
        // and show the latest remarks; refresh the list so reopening shows them.
        const latest = typeof err.details.remarks === "string" ? err.details.remarks : "";
        setFormError(
          "Not saved: someone else changed the remarks after you opened this household. "
          + `Latest remarks: "${latest || "(empty)"}". Everything you typed is still in this form; `
          + "copy what you need, then close and reopen the household to edit the latest remarks."
        );
        reloadHouseholds();
        return;
      }
      setFormError(err?.message || "Failed to update household record.");
    } finally {
      if (requestCurrent()) setSaving(false);
    }
  }

  const householdNotice = !householdReady ? (
    <div role={householdPending ? "status" : "alert"}>
      <p>{householdPending
        ? householdHasData ? "Refreshing household records... Last successful snapshot is stale and unverified." : "Loading household records..."
        : `${householdError || "Household data is unavailable."}${householdHasData ? " Showing the last successful snapshot; it is stale and unverified." : ""}`}</p>
      <button type="button" onClick={() => reloadHouseholds()} disabled={householdPending}>
        Retry household data
      </button>
    </div>
  ) : null;
  const householdRefresh = householdReady ? (
    <button type="button" className="hh-btn-cancel" style={{ marginBottom: "12px" }} onClick={() => reloadHouseholds()}>Refresh household data</button>
  ) : null;

  if (!householdHasData && !householdReady) {
    return <div className="household-page"><h1>Household Records</h1>{householdNotice}</div>;
  }

  return (
    <div className="household-page">
      <div className="household-header sanitation-split-header">
        <div>
          <h1>Household Records</h1>
          <p>Monitor household sanitation profiles and risk indicators</p>
        </div>

        <div style={{ display: "flex", gap: "10px", alignItems: "center" }}>
          <button
            type="button"
            className="sanitation-export-btn"
            onClick={handleExport}
            disabled={!householdReady}
          >
            <FiDownload /> Export CSV
          </button>
          <button
            type="button"
            className="sanitation-export-btn"
            style={{ background: "#16a34a", color: "white", borderColor: "#16a34a" }}
            onClick={openAdd}
            disabled={!householdReady}
          >
            <FiPlus /> Add Household
          </button>
        </div>
      </div>

      {error ? <p className="sanitation-error-text">{error}</p> : null}
      {householdNotice}
      {householdRefresh}

      {/* ── Barangay Filter Selector Toolbar ── */}
      <div className="household-barangay-filter-bar">
        <div className="hh-filter-left">
          <label htmlFor="hh-top-barangay-select">
            <FiFilter /> Filter by Barangay:
          </label>
          <select
            id="hh-top-barangay-select"
            value={barangayFilter}
            onChange={(event) => setBarangayFilter(event.target.value)}
          >
            {barangayOptions.map((barangay) => (
              <option key={barangay} value={barangay}>
                {barangay === "all"
                  ? "All Mauban Barangays (Municipal Total)"
                  : `Brgy. ${barangay}`}
              </option>
            ))}
          </select>
        </div>

        {barangayFilter !== "all" ? (
          <div className="hh-filter-badge">
            <FiMapPin /> Showing data strictly for <strong>Brgy. {barangayFilter}</strong> ({barangayRecords.length} households)
          </div>
        ) : (
          <div className="hh-filter-badge municipal">
            <FiShield /> Showing consolidated data across <strong>{barangayOptions.length > 1 ? barangayOptions.length - 1 : 0} Barangays</strong> ({householdRecords.length} total households)
          </div>
        )}
      </div>

      <div className="household-stat-grid">
        <HouseholdStat
          title={barangayFilter !== "all" ? `Total Households (Brgy. ${barangayFilter})` : "Total Households"}
          value={summary.totalHouseholds || 0}
          icon={<FiHome />}
          color="green"
        />

        <HouseholdStat
          title={barangayFilter !== "all" ? `With Sanitary Facility (Brgy. ${barangayFilter})` : "With Sanitary Facility"}
          value={summary.withSanitaryFacility || 0}
          desc={`${summary.sanitaryFacilityCoverage || 0}% coverage`}
          icon={<FiHome />}
          color="dark"
        />

        <HouseholdStat
          title={barangayFilter !== "all" ? `With Water Access (Brgy. ${barangayFilter})` : "With Water Access"}
          value={summary.withWaterAccess || 0}
          desc={`${summary.waterAccessCoverage || 0}% level II & III`}
          icon={<FiDroplet />}
          color="blue"
        />

        <HouseholdStat
          title={barangayFilter !== "all" ? `At-Risk Households (Brgy. ${barangayFilter})` : "At-Risk Households"}
          value={summary.atRiskHouseholds || 0}
          icon={<FiAlertTriangle />}
          color="red"
        />
      </div>

      <div className="household-chart-grid">
        <section className="household-chart-card">
          <div className="household-chart-title">
            <div>
              <h3>High Risk Households {barangayFilter !== "all" ? `(Brgy. ${barangayFilter})` : "by Barangay"}</h3>
              <p>{barangayFilter !== "all" ? `Brgy. ${barangayFilter} - status and risk indicators` : "Share of each barangay's surveyed households needing assistance, highest first"}</p>
            </div>

            {barangayFilter === "all" && highestRiskBarangay ? (
              <div className="risk-badge">
                <span>Priority Area</span>
                <strong>Brgy. {highestRiskBarangay.barangay}</strong>
                <small>
                  {highestRiskBarangay.percent.needsAssistance}% · {highestRiskBarangay.atRisk} of {highestRiskBarangay.total}
                </small>
              </div>
            ) : null}
          </div>

          {barangayFilter !== "all" ? (
            <HouseholdBarangayBreakdown barangay={barangayFilter} breakdown={barangayBreakdown} />
          ) : (
            <HouseholdRiskShareList ranked={riskShareByBarangay} resetKey={barangayFilter}
              onSelectBarangay={setBarangayFilter} />
          )}
        </section>

        <section className="household-chart-card">
          <div className="household-chart-title">
            <div>
              <h3>Toilet Type Distribution {barangayFilter !== "all" ? `(Brgy. ${barangayFilter})` : ""}</h3>
              <p>
                {summary.totalHouseholds || 0} households
                {barangayFilter !== "all" ? ` in Brgy. ${barangayFilter}` : ""}
              </p>
            </div>
          </div>

          <div className="household-bar-chart">
            <div className="household-y-axis">
              <span>{maxToiletValue}</span>
              <span>{Math.round(maxToiletValue * 0.75)}</span>
              <span>{Math.round(maxToiletValue * 0.5)}</span>
              <span>{Math.round(maxToiletValue * 0.25)}</span>
              <span>0</span>
            </div>
            <MockBar
              label="Water-Sealed"
              value={toiletDistribution.waterSealed || 0}
              maxValue={maxToiletValue}
              color="green"
            />
            <MockBar
              label="Pour-Flush"
              value={toiletDistribution.pourFlush || 0}
              maxValue={maxToiletValue}
              color="dark"
            />
            <MockBar
              label="Pit Latrine"
              value={toiletDistribution.pitLatrine || 0}
              maxValue={maxToiletValue}
              color="yellow"
            />
            <MockBar
              label="None / OD"
              value={toiletDistribution.none || 0}
              maxValue={maxToiletValue}
              color="red"
            />
          </div>
        </section>

        <section className="household-chart-card">
          <div className="household-chart-title">
            <div>
              <h3>Waste Disposal Methods {barangayFilter !== "all" ? `(Brgy. ${barangayFilter})` : ""}</h3>
              <p>
                {summary.totalHouseholds || 0} households
                {barangayFilter !== "all" ? ` in Brgy. ${barangayFilter}` : ""}
              </p>
            </div>
          </div>

          <div className="household-bar-chart">
            <div className="household-y-axis">
              <span>{maxWasteValue}</span>
              <span>{Math.round(maxWasteValue * 0.75)}</span>
              <span>{Math.round(maxWasteValue * 0.5)}</span>
              <span>{Math.round(maxWasteValue * 0.25)}</span>
              <span>0</span>
            </div>
            <MockBar
              label="Collected"
              value={wasteDistribution.collected || 0}
              maxValue={maxWasteValue}
              color="green"
            />
            <MockBar
              label="Composted"
              value={wasteDistribution.composted || 0}
              maxValue={maxWasteValue}
              color="dark"
            />
            <MockBar
              label="Burned"
              value={wasteDistribution.burned || 0}
              maxValue={maxWasteValue}
              color="yellow"
            />
            <MockBar
              label="Dumped"
              value={wasteDistribution.dumped || 0}
              maxValue={maxWasteValue}
              color="red"
            />
          </div>
        </section>

        <section className="household-chart-card">
          <div className="household-chart-title">
            <div>
              <h3>Water Access Levels {barangayFilter !== "all" ? `(Brgy. ${barangayFilter})` : ""}</h3>
              <p>
                {summary.totalHouseholds || 0} total households
                {barangayFilter !== "all" ? ` in Brgy. ${barangayFilter}` : ""}
              </p>
            </div>
          </div>

          <div className="water-donut-wrap">
            <div
              className="water-donut"
              style={{
                background: buildWaterGradient(waterDistribution),
              }}
            />
            <div className="water-donut-center-stat">
              <strong>{summary.totalHouseholds || 0}</strong>
              <small>Households</small>
            </div>
          </div>

          <div className="household-legend">
            <div className="legend-item yellow">
              <span className="legend-dot" />
              <span>Level I ({waterDistribution.level1 || 0})</span>
            </div>
            <div className="legend-item green">
              <span className="legend-dot" />
              <span>Level II ({waterDistribution.level2 || 0})</span>
            </div>
            <div className="legend-item dark">
              <span className="legend-dot" />
              <span>Level III ({waterDistribution.level3 || 0})</span>
            </div>
          </div>
        </section>
      </div>

      <section className="household-table-card">
        <div className="household-table-tools">
          <select
            aria-label="Barangay filter"
            value={barangayFilter}
            onChange={(event) => { setBarangayFilter(event.target.value); setPage(1); }}
          >
            {barangayOptions.map((barangay) => (
              <option key={barangay} value={barangay}>
                {barangay === "all"
                  ? "All Mauban Barangays (Municipal Total)"
                  : `Brgy. ${barangay}`}
              </option>
            ))}
          </select>

          <div className="household-right-tools">
            <div className="household-search">
              <FiSearch />
              <input
                placeholder="Search households..."
                value={search}
                onChange={(event) => { setSearch(event.target.value); setPage(1); }}
              />
            </div>

            <select
              aria-label="Status filter"
              value={statusFilter}
              onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }}
            >
              {statusOptions.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="household-table-wrap">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Household Head</th>
                <th>House No.</th>
                <th>Members</th>
                <th>Toilet Type</th>
                <th>Water Source</th>
                <th>Waste Disposal</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {pagedHouseholds.length ? (
                pagedHouseholds.map((row) => (
                  <tr key={row.id}>
                    <td>{row.household_code}</td>

                    <td>
                      <strong>{row.household_head}</strong>
                      <small>{row.barangay}</small>
                    </td>

                    <td>{row.house_number ? row.house_number : "—"}</td>
                    <td>{row.total_members}</td>
                    <td>{row.toilet_type_label}</td>
                    <td>
                      {row.water_level_label}
                      {row.water_source ? ` (${row.water_source})` : ""}
                    </td>
                    <td>{row.waste_disposal_label}</td>
                    <td>
                      <span
                        className={`status-pill ${statusClass(
                          row.status || row.status_label
                        )}`}
                      >
                        {formatHouseholdStatus(row.status || row.status_label)}
                      </span>
                    </td>
                    <td>
                      <div className="establishment-action-buttons">
                        <button
                          type="button"
                          className="establishment-icon-btn locate"
                          title="Locate on GIS Map"
                          onClick={() =>
                            navigate("/sanitation/gis-map", {
                              state: { mode: "households", reportId: row.id },
                            })
                          }
                        >
                          <FiMapPin />
                        </button>
                        <button
                          type="button"
                          className="establishment-icon-btn view"
                          title="View Household Details"
                          onClick={() => setViewRecord(row)}
                        >
                          <FiEye />
                        </button>
                        <button
                          type="button"
                          className="establishment-icon-btn edit"
                          title="Edit Household Record"
                          onClick={() => openEdit(row)}
                          disabled={!householdReady}
                        >
                          <FiEdit2 />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan="9" className="household-empty">
                    {householdReady ? "No household records found." : "The last successful snapshot has no matching records; current household data is unverified."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="hh-pager">
          <ActivityPager
            ariaLabel="Household pages"
            page={currentPage}
            lastPage={lastPage}
            pageSize={pageSize}
            count={filteredHouseholds.length}
            onPage={setPage}
            onPageSize={(size) => { setPageSize(size); setPage(1); }}
          />
        </div>
      </section>

      {/* ── VIEW MODAL ── */}
      {viewRecord && (
        <div className="hh-modal-overlay" onClick={closeModals}>
          <div className="hh-modal" onClick={(e) => e.stopPropagation()}>
            <div className="hh-modal-header">
              <div>
                <h2>{viewRecord.household_head}</h2>
                <span className={`status-pill ${statusClass(viewRecord.status || viewRecord.status_label)}`}>
                  {formatHouseholdStatus(viewRecord.status || viewRecord.status_label)}
                </span>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                <button
                  type="button"
                  className="hh-modal-close"
                  style={{ color: "#065f46" }}
                  onClick={() => { if (householdReady) printHouseholdProfile(viewRecord); }}
                  disabled={!householdReady}
                  title="Print Household Sanitation Profile Slip"
                >
                  <FiPrinter />
                </button>
                <button type="button" className="hh-modal-close" onClick={closeModals}>
                  <FiX />
                </button>
              </div>
            </div>

            <div className="hh-modal-body">
              {householdNotice}
              {householdRefresh}
              <div className="hh-detail-grid">
                <HouseholdFrontPhoto key={viewRecord.id} householdId={viewRecord.id} snapshot={householdRecords} />
                <HHDetailItem label="Household Code" value={viewRecord.household_code} />
                <HHDetailItem label="Barangay" value={viewRecord.barangay} />
                <HHDetailItem label="House Number" value={viewRecord.house_number || "Not recorded"} />
                {viewRecord.sitio && <HHDetailItem label="Sitio" value={viewRecord.sitio} />}
                {viewRecord.address && <HHDetailItem label="Existing combined address" value={viewRecord.address} />}
                <HHDetailItem label="Male Members" value={viewRecord.male_count} />
                <HHDetailItem label="Female Members" value={viewRecord.female_count} />
                <HHDetailItem label="Total Members" value={viewRecord.total_members} />
                <HHDetailItem label="Toilet Type" value={viewRecord.toilet_type_label} />
                <HHDetailItem label="Water Level" value={viewRecord.water_level_label} />
                <HHDetailItem label="Water Source" value={viewRecord.water_source || "—"} />
                <HHDetailItem label="Waste Disposal" value={viewRecord.waste_disposal_label} />
                <HHDetailItem label="Last Survey Date" value={viewRecord.last_survey_date || "—"} />
                <HHDetailItem label="Remarks" value={viewRecord.remarks || "—"} fullWidth preserveWhitespace />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── ADD MODAL ── */}
      {isAddOpen && (
        <div className="hh-modal-overlay" onClick={closeModals}>
          <div className="hh-modal hh-modal-form" onClick={(e) => e.stopPropagation()}>
            <div className="hh-modal-header">
              <div>
                <h2>Add Household Record</h2>
                <p style={{ margin: "2px 0 0", fontSize: "13px", color: "#64748b" }}>
                  Sanitation and water access profile for the household survey.
                </p>
              </div>
              <button type="button" className="hh-modal-close" onClick={closeModals}>
                <FiX />
              </button>
            </div>

            <div className="hh-modal-body">
              {householdNotice}
              {householdRefresh}
              <HouseholdForm
                form={form}
                barangays={barangays}
                updateField={updateField}
                formError={formError}
              />
            </div>

            <div className="hh-modal-footer">
              <button type="button" className="hh-btn-cancel" onClick={closeModals} disabled={saving}>
                Cancel
              </button>
              <button type="button" className="hh-btn-save" onClick={handleSaveAdd} disabled={saving || !householdReady}>
                {saving ? "Saving..." : "Save Household"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── EDIT MODAL ── */}
      {editRecord && (
        <div className="hh-modal-overlay" onClick={closeModals}>
          <div className="hh-modal hh-modal-form" onClick={(e) => e.stopPropagation()}>
            <div className="hh-modal-header">
              <div>
                <h2>Edit Household</h2>
                <small style={{ color: "#6b7280" }}>{editRecord.household_code}</small>
              </div>
              <button type="button" className="hh-modal-close" onClick={closeModals}>
                <FiX />
              </button>
            </div>

            <div className="hh-modal-body">
              {householdNotice}
              {householdRefresh}
              <HouseholdForm
                form={form}
                barangays={barangays}
                updateField={updateField}
                formError={formError}
                isEditing
                record={editRecord}
              />
            </div>

            <div className="hh-modal-footer">
              <button type="button" className="hh-btn-cancel" onClick={closeModals} disabled={saving}>
                Cancel
              </button>
              <button type="button" className="hh-btn-save" onClick={handleSaveEdit} disabled={saving || !householdReady}>
                {saving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── Reusable form matching groupmate's exact UI design ── */
function HouseholdForm({ form, updateField, formError, barangays, record, isEditing = false }) {
  const maleCount = parseMemberCount(form.male_count);
  const femaleCount = parseMemberCount(form.female_count);
  return (
    <div className="hh-form-grid">
      {formError && <p className="hh-form-error">{formError}</p>}

      {/* Row 1: Household Head Last Name & First Name */}
      <div className="hh-form-group">
        <label>Household Head Last name *</label>
        <input
          type="text"
          value={form.last_name}
          onChange={(e) => {
            const val = toTitleCase(e.target.value);
            updateField("last_name", val);
            updateField(
              "household_head",
              form.first_name ? `${val}, ${form.first_name}` : val
            );
          }}
          placeholder="Last name"
        />
      </div>

      <div className="hh-form-group">
        <label>Household Head First name *</label>
        <input
          type="text"
          value={form.first_name}
          onChange={(e) => {
            const val = toTitleCase(e.target.value);
            updateField("first_name", val);
            updateField(
              "household_head",
              form.last_name ? `${form.last_name}, ${val}` : val
            );
          }}
          placeholder="First name"
        />
      </div>

      <div className="hh-form-group">
        <label htmlFor="hh-house-number">House Number</label>
        <input id="hh-house-number" type="text" maxLength={120}
          value={form.house_number}
          onChange={(e) => updateField("house_number", e.target.value)} />
      </div>
      <div className="hh-form-group">
        <label htmlFor="hh-barangay">Barangay *</label>
        <select id="hh-barangay"
          value={form.barangay}
          onChange={(e) => updateField("barangay", e.target.value)}
        >
          <option value="">Select barangay...</option>
          {OFFICIAL_MAUBAN_BARANGAYS.map((bgy) => (
            <option key={bgy} value={bgy}>
              {bgy}
            </option>
          ))}
        </select>
      </div>

      <RecordedLocation record={record} />
      <div className="hh-form-group">
        <label htmlFor="hh-combined-address">{isEditing ? "Existing combined address" : "Combined address (optional)"}</label>
        <input id="hh-combined-address"
          type="text"
          value={form.address}
          onChange={(e) => updateField("address", e.target.value)}
          placeholder="House no., Street, sitio"
        />
      </div>

      <fieldset className="hh-members-row" aria-label="Household Members">
        <legend>Household Members</legend>
        {[["male", "Male", maleCount], ["female", "Female", femaleCount]].map(([key, label, count]) => (
          <div className="hh-form-group" key={key}>
            <label htmlFor={`hh-${key}`}>{label}</label>
            {/* Native number input: the browser spinner and ArrowUp/ArrowDown step within
                0..99. Typed values keep the existing validation (MEMBER_COUNT_ERROR). */}
            <input id={`hh-${key}`} type="number" min="0" max={MEMBER_STEP_MAX} step="1" inputMode="numeric"
              value={form[`${key}_count`]}
              aria-invalid={count === null}
              aria-describedby={count === null ? `hh-${key}-error` : undefined}
              // Selecting on focus lets typing replace the 0.
              onFocus={(e) => e.target.select()}
              onKeyDown={(e) => {
                if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
                // Handled here so the step is the same in every browser; never below 0 or past 99.
                e.preventDefault();
                if (count === null) return;
                const next = e.key === "ArrowUp" ? count + 1 : count - 1;
                if (next >= 0 && next <= MEMBER_STEP_MAX) updateField(`${key}_count`, String(next));
              }}
              onChange={(e) => updateField(`${key}_count`, e.target.value)} />
            {count === null && <p id={`hh-${key}-error`} className="hh-form-error">{MEMBER_COUNT_ERROR}</p>}
          </div>
        ))}
        <div className="hh-form-group">
          <label htmlFor="hh-total">Total</label>
          <output id="hh-total" htmlFor="hh-male hh-female" aria-live="polite">
            {maleCount === null || femaleCount === null ? "—" : maleCount + femaleCount}
          </output>
        </div>
      </fieldset>

      <HouseholdChoices label="Toilet Type *" name="toilet_type" value={form.toilet_type}
        options={toiletOptions} onChange={updateField} />
      {isSepticApplicable(form.toilet_type) && (
        <div className="hh-form-group hh-full">
          {form.septic_tank_type === "septic_tank" && (
            <p className="hh-legacy-value">Legacy value: Septic tank - no longer available.
              Kept unless you replace it or change the toilet configuration.</p>
          )}
          <HouseholdChoices label="Septic Tank Type *" name="septic_tank_type"
            value={form.septic_tank_type} options={septicTankOptions} onChange={updateField} />
        </div>
      )}
      <HouseholdChoices label="Waste Disposal*" name="waste_disposal" value={form.waste_disposal}
        options={wasteOptions} onChange={updateField} />
      <div className="hh-form-group hh-full">
        {!WATER_SOURCE_OPTIONS.some((option) => option.value === form.water_source) && (isEditing || form.water_source !== "") && (
          <p className="hh-legacy-value">Legacy water source: "{form.water_source ?? "(missing)"}" - unavailable.
            Kept unless you select an approved replacement.</p>
        )}
        <HouseholdChoices label="Water Source *" name="water_source" value={form.water_source}
          options={WATER_SOURCE_OPTIONS} onChange={updateField} />
      </div>
      <div className="hh-form-group hh-full">
        {!waterLevelOptions.some((option) => option.value === form.water_level) && (isEditing || form.water_level !== "") && (
          <p className="hh-legacy-value">Legacy water level: {form.water_level ?? "(missing)"} - unavailable.
            Kept unless you select a replacement.</p>
        )}
        <HouseholdChoices label="Water Level *" name="water_level" value={form.water_level}
          options={waterLevelOptions} onChange={updateField} />
      </div>

      {/* Row 7: Survey Date (left) & Status (right; computed from the answers, read-only) */}
      <div className="hh-form-group">
        <label htmlFor="hh-survey-date">Survey Date</label>
        <input
          id="hh-survey-date"
          type="date"
          value={form.last_survey_date}
          onChange={(e) => updateField("last_survey_date", e.target.value)}
        />
      </div>

      <HouseholdStatusPreview form={form} />

      {/* Row 8: Remarks */}
      <div className="hh-form-group hh-full">
        <label htmlFor="hh-remarks">Remarks</label>
        <textarea
          id="hh-remarks"
          rows={4}
          value={form.remarks}
          onChange={(e) => updateField("remarks", e.target.value)}
          placeholder="Additional notes..."
        />
      </div>
    </div>
  );
}

function HouseholdStatusPreview({ form }) {
  const status = computeHouseholdStatus(form);
  return (
    <div className="hh-form-group hh-status-preview">
      <span className="hh-status-preview-label" id="hh-status-label">Status</span>
      <div className="hh-status-preview-value" role="status" aria-live="polite" aria-labelledby="hh-status-label"
        data-testid="household-status-preview">
        {status ? (
          <span className={`status-pill ${statusClass(status)}`}>{formatHouseholdStatus(status)}</span>
        ) : (
          <span className="hh-status-preview-empty">—</span>
        )}
      </div>
    </div>
  );
}

// All barangays: one row per barangay with its Needs Assistance share and a thin bar split into
// Needs Assistance / For Compliance / Good Standing (exact widths), 10 per page, then one
// collapsed block for the barangays with no survey yet (R1b). Print shows every row.
function HouseholdRiskShareList({ ranked, resetKey, onSelectBarangay }) {
  const { surveyed, noSurvey } = ranked;
  const pager = useBarangayPage(surveyed.length, resetKey);
  if (!surveyed.length && !noSurvey.length) {
    return <p className="household-empty-text">No barangay risk data found.</p>;
  }
  return (
    <div className="hh-risk-share">
      <div className="hh-risk-share-legend" data-legend>
        {STATUS_SEGMENTS.map((segment) => (
          <span key={segment.key} className={`hh-risk-share-key ${segment.tone}`}>
            <i aria-hidden="true" />
            <span>{segment.label}</span>
          </span>
        ))}
      </div>
      <div className="hh-risk-share-scroll">
      {surveyed.length ? (
      <ol className="hh-risk-share-list" aria-label="High risk households by barangay">
        {surveyed.map((row, index) => (
          <li className={`hh-risk-share-row${pager.isOnPage(index) ? "" : ` ${OFF_PAGE_CLASS}`}`}
            key={row.barangay}>
            <div className="hh-risk-share-line">
              <span data-barangay-name>{row.barangay}</span>
              <strong>{needsAssistanceLabel(row)}</strong>
            </div>
            <div className="hh-risk-share-bar" role="img"
              aria-label={STATUS_SEGMENTS.map((segment) =>
                `${segment.label} ${row.percent[segment.key]}%`).join(", ")}>
              {STATUS_SEGMENTS.map((segment) => (
                <span key={segment.key} data-segment={segment.tone} className={segment.tone}
                  style={{ width: `${row.width[segment.key]}%` }}
                  title={`${segment.label}: ${row.percent[segment.key]}% (${row[segment.count] || 0} of ${row.total})`} />
              ))}
            </div>
          </li>
        ))}
      </ol>
      ) : (
        <p className="household-empty-text">No surveyed barangay yet.</p>
      )}
      <NoSurveyBarangays names={noSurvey} onSelect={onSelectBarangay} />
      </div>
      <BarangayPager pager={pager} label="High risk barangay" />
    </div>
  );
}

function HouseholdBarangayBreakdown({ barangay, breakdown }) {
  if (!breakdown.total) {
    return <p className="household-empty-text">No households recorded in Brgy. {barangay} yet.</p>;
  }
  const rows = (items) => items.map((item) => (
    <div className={`hh-breakdown-row ${item.tone}`} key={item.key}>
      <div className="hh-breakdown-line">
        <span>{item.label}</span>
        <strong data-count={item.key}>{item.value}</strong>
      </div>
      <div className="risk-track">
        <b style={{ width: item.value ? `${Math.max(4, Math.round((item.value / breakdown.total) * 100))}%` : "0%" }} />
      </div>
    </div>
  ));
  return (
    <div className="hh-breakdown">
      <div className="hh-breakdown-group">
        <h4>Status breakdown</h4>
        {rows(breakdown.status)}
      </div>
      <div className="hh-breakdown-group">
        <h4>Risk indicators</h4>
        {rows(breakdown.risks)}
      </div>
      <small className="hh-breakdown-note">Out of {breakdown.total} households in Brgy. {barangay}.</small>
    </div>
  );
}

function HouseholdChoices({ label, name, value, options, onChange }) {
  return (
    <fieldset className="hh-choice-group" role="radiogroup" aria-label={label}>
      <legend>{label}</legend>
      <div className="hh-choice-options">
        {options.map((option) => (
          <label key={option.value}
            className={`hh-choice-card${value === option.value ? " is-selected" : ""}`}>
            <input type="radio" name={name} value={option.value} checked={value === option.value}
              onChange={() => onChange(name, option.value)} />
            <span>{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function HHDetailItem({ label, value, fullWidth, preserveWhitespace }) {
  return (
    <div className={`hh-detail-item${fullWidth ? " hh-full" : ""}`}>
      <span className="hh-detail-label">{label}</span>
      <span className="hh-detail-value" style={preserveWhitespace ? { whiteSpace: "pre-wrap" } : undefined}>{value}</span>
    </div>
  );
}

function HouseholdStat({ title, value, desc, icon, color }) {
  return (
    <div className="household-stat-card">
      <div>
        <p>{title}</p>
        <h2>{value}</h2>
        {desc ? <span>{desc}</span> : null}
      </div>

      <div className={`household-stat-icon ${color}`}>{icon}</div>
    </div>
  );
}

function MockBar({ label, value, maxValue, color }) {
  const height = value ? Math.max(24, Math.round((value / maxValue) * 165)) : 0;

  return (
    <div className="household-bar-item">
      <div className="household-bar-area">
        <span className={color} style={{ height: `${height}px` }}>
          {value > 0 && <div className="bar-value">{value}</div>}
        </span>
      </div>

      <small>{label}</small>
    </div>
  );
}

function buildWaterGradient(distribution) {
  const level1 = distribution.level1 || 0;
  const level2 = distribution.level2 || 0;
  const level3 = distribution.level3 || 0;
  const total = level1 + level2 + level3;

  if (!total) {
    return "conic-gradient(#d1d5db 0 100%)";
  }

  const level1End = (level1 / total) * 100;
  const level2End = level1End + (level2 / total) * 100;

  return `conic-gradient(
    #f7c318 0 ${level1End}%,
    #27a56a ${level1End}% ${level2End}%,
    #1f7655 ${level2End}% 100%
  )`;
}

// Unknown or missing values are shown as unknown, never guessed (same as the GIS map).
function formatHouseholdStatus(status) {
  const s = String(status || "").toLowerCase().replace(/[\s-]+/g, "_");
  if (s.includes("completion") || s.includes("compliance")) return "For Compliance";
  if (s.includes("violation") || s.includes("assistance")) return "Needs Assistance";
  if (s.includes("upcoming")) return "Upcoming";
  if (s.includes("good_standing")) return "Good Standing";
  return "Unknown status";
}

function statusClass(status = "") {
  const s = String(status || "").toLowerCase().replace(/[\s-]+/g, "_");
  if (s.includes("completion") || s.includes("compliance")) return "for-compliance";
  if (s.includes("violation") || s.includes("assistance")) return "needs-assistance";
  if (s.includes("upcoming")) return "upcoming";
  if (s.includes("good_standing")) return "good-standing";
  return "unknown-status";
}

export default HouseholdRecords;
