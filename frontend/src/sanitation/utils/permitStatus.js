// Labels for Sanitation permit_status codes, matching the server's
// PERMIT_STATUS_CHOICES (backend/api/models.py). Used where an API returns the
// code only (e.g. the Tourism Resorts link summary).
export const PERMIT_STATUS_LABELS = {
  active: "Active",
  renewal_due: "Active - Renewal Due",
  conditional: "Conditional",
  suspended: "Suspended",
  no_permit: "No Permit",
};

export function permitStatusLabel(code) {
  return PERMIT_STATUS_LABELS[code] || code || "";
}

// The existing .permit-status.<class> chip styles (Sanitation_index.css).
const PERMIT_STATUS_CHIP_CLASSES = {
  active: "active",
  renewal_due: "active-renewal-due",
  conditional: "conditional",
  suspended: "suspended",
  no_permit: "no-permit",
};

export function permitStatusChipClass(code) {
  return PERMIT_STATUS_CHIP_CLASSES[code] || "";
}
