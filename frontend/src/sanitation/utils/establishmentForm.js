// Shared establishment form helpers (moved unchanged from pages/EstablishmentRecords.js).
// Used by the Establishment Records register/edit modal.
import { applySitioPayload } from "../components/SitioField";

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

export function generatePermitNumber(establishments = [], permitSize = "sp") {
  const currentYear = new Date().getFullYear();
  const prefix = (permitSize || "").toLowerCase() === "large" ? "LG" : "SP";
  const regex = new RegExp(`^${prefix}-${currentYear}-(\\d+)$`, "i");
  let maxSeq = 0;

  (establishments || []).forEach((est) => {
    const match = String(est.permit_number || "").match(regex);
    if (match) {
      const seq = parseInt(match[1], 10);
      if (seq > maxSeq) maxSeq = seq;
    }
  });

  const nextSeq = String(maxSeq + 1).padStart(3, "0");
  return `${prefix}-${currentYear}-${nextSeq}`;
}

export const initialForm = {
  business_name: "",
  owner_name: "",
  business_type: "",
  permit_size: "sp",
  barangay: "",
  address: "",
  contact_number: "",
  has_permit: true,
  permit_number: "",
  permit_issued_date: "",
  permit_expiry_date: "",
  compliance_status: "not_yet_inspected",
  permit_status: "active",
  latitude: "",
  longitude: "",
  remarks: "",
};

export const statusOptions = [
  { value: "not_yet_inspected", label: "Not Yet Inspected" },
  { value: "good_standing", label: "Good Standing" },
  { value: "upcoming", label: "Upcoming" },
  { value: "for_completion", label: "For Completion" },
  { value: "violation", label: "Non-Compliant" },
  { value: "no_permit", label: "No Permit" },
];

export const permitStatusOptions = [
  { value: "active", label: "Active" },
  { value: "renewal_due", label: "Active - Renewal Due" },
  { value: "conditional", label: "Conditional" },
  { value: "suspended", label: "Suspended" },
  { value: "no_permit", label: "No Permit" },
];

// Lifting a Suspension from the edit form (the server enforces the same rules).
const REINSTATEMENT_STATUSES = ["active", "renewal_due", "conditional"];
export const REINSTATEMENT_REASON_MAX = 150;
export const REINSPECTION_NEEDED_MESSAGE = "Needs a passing re-inspection first.";

export function isReinstatement(establishment, permitStatus) {
  return establishment?.enforcement_stage === "suspension"
    && permitStatus !== establishment.permit_status
    && REINSTATEMENT_STATUSES.includes(permitStatus);
}

export function reinstatementError(form, establishment) {
  if (!isReinstatement(establishment, form.permit_status)) return "";
  if (establishment.compliance_status !== "good_standing") return REINSPECTION_NEEDED_MESSAGE;
  if (!trimmedText(form.reinstatement_reason)) return "Enter a reason for reinstatement.";
  return "";
}

/**
 * Registering an establishment does not issue a sanitary permit, so a new
 * record starts with no permit on record rather than an invented permit
 * number, invented dates or an unearned "Good Standing".
 */
const NEW_ESTABLISHMENT_PERMIT_STATE = {
  has_permit: false,
  permit_number: "",
  permit_issued_date: null,
  permit_expiry_date: null,
  compliance_status: "not_yet_inspected",
  permit_status: "no_permit",
};

function trimmedText(value) {
  return String(value ?? "").trim();
}

export function optionalNumber(value) {
  if (value === "" || value === null || value === undefined) {
    return null;
  }

  const number = Number(value);
  return Number.isNaN(number) ? null : number;
}

/**
 * Normalises form state or a stored record into the values the API stores,
 * so the two can be compared field by field.
 */
export function toApiValues(values) {
  return {
    business_name: trimmedText(values.business_name),
    owner_name: trimmedText(values.owner_name),
    business_type: optionalNumber(values.business_type),
    permit_size: values.permit_size ?? "",
    barangay: trimmedText(values.barangay),
    address: trimmedText(values.address),
    contact_number: trimmedText(values.contact_number),
    has_permit: Boolean(values.has_permit),
    permit_number: trimmedText(values.permit_number),
    permit_issued_date: values.permit_issued_date || null,
    permit_expiry_date: values.permit_expiry_date || null,
    compliance_status: values.compliance_status ?? "",
    permit_status: values.permit_status ?? "",
    latitude: optionalNumber(values.latitude),
    longitude: optionalNumber(values.longitude),
    remarks: trimmedText(values.remarks),
  };
}

/** A sanitary permit is valid for one year (29 February becomes 28 February). */
export function addOneYear(isoDate) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate || "");
  if (!match) {
    return "";
  }

  const [, year, month, day] = match;
  const nextDay = month === "02" && day === "29" ? "28" : day;
  return `${Number(year) + 1}-${month}-${nextDay}`;
}

function localToday() {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

/**
 * The permit fields of a new record. Without a permit number nothing is
 * recorded. With one, the permit is active until it expires; an already
 * expired permit is recorded as renewal due, the same way the permit importer
 * records expired permits. Compliance stays "not yet inspected" either way,
 * because holding a permit is not an inspection result.
 */
function buildNewPermitState(values) {
  if (!values.permit_number) {
    return NEW_ESTABLISHMENT_PERMIT_STATE;
  }

  return {
    has_permit: true,
    permit_number: values.permit_number,
    permit_issued_date: values.permit_issued_date,
    permit_expiry_date: values.permit_expiry_date,
    compliance_status: "not_yet_inspected",
    permit_status:
      values.permit_expiry_date >= localToday() ? "active" : "renewal_due",
  };
}

export function buildCreatePayload(values) {
  // Permit coverage (SP / Large) and remarks are not asked for at registration;
  // the backend model defaults apply ("sp" and "").
  return {
    business_name: values.business_name,
    owner_name: values.owner_name,
    business_type: values.business_type,
    barangay: values.barangay,
    address: values.address,
    contact_number: values.contact_number,
    latitude: values.latitude,
    longitude: values.longitude,
    ...buildNewPermitState(values),
  };
}

// Moved from inside EstablishmentRecords(); editingEstablishment is now a
// parameter instead of the page's state variable of the same name.
export function validatePayload(payload, editingEstablishment) {
  if (!payload.business_name) {
    return "Business name is required.";
  }

  if (!payload.owner_name) {
    return "Owner / proprietor is required.";
  }

  if (!payload.business_type) {
    return "Business type is required.";
  }

  if (!payload.barangay) {
    return "Barangay is required.";
  }

  if (!payload.address) {
    return "Address is required.";
  }

  if (!editingEstablishment) {
    return validateNewPermit(payload);
  }

  return "";
}

function validateNewPermit(payload) {
  const hasDates = payload.permit_issued_date || payload.permit_expiry_date;

  if (!payload.permit_number) {
    return hasDates
      ? "Enter the sanitary permit number, or clear the permit dates."
      : "";
  }

  if (!payload.permit_issued_date) {
    return "Enter the date the sanitary permit was issued.";
  }

  if (!payload.permit_expiry_date) {
    return "Enter the sanitary permit expiry date.";
  }

  if (payload.permit_expiry_date <= payload.permit_issued_date) {
    return "The expiry date must be after the date issued.";
  }

  return "";
}

// The Sitio check that EstablishmentRecords' handleSubmit ran before validation.
export function sitioSelectionError(form) {
  if (form._sitioChanged && (!form._sitioValid || form._sitioBarangay !== form.barangay)) {
    return "Choose a Sitio belonging to the selected Barangay, or use manual entry.";
  }
  return "";
}

// The next form state for one field change (the former updateField branches).
export function nextEstablishmentForm(current, field, value) {
  if (field === "sitioSelection") { return { ...current, ...value }; }
  // Sitio is no longer asked (finding #5): a Barangay change sends no Sitio; the server clears it.
  return {
    ...current,
    [field]: value,
  };
}

// Creates a new establishment exactly as the Register New form did and
// returns the created record (callers may ignore it).
export function submitNewEstablishment(form, createEstablishment) {
  const values = toApiValues(form);
  return createEstablishment(applySitioPayload({ ...buildCreatePayload(values),
    ...(values.latitude !== null && values.longitude !== null ? { location_capture: { method: "manual" } } : {}) }, form));
}
