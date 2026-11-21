import React from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { QRCodeSVG } from "qrcode.react";
import { escapeSlipText } from "./escapeSlipText";

/**
 * The owner's private tracking code on the establishment printout (SAN-25b).
 * The code is fetched only when staff print or reset, goes straight into the
 * print window's HTML and is kept nowhere on the page: not in React state,
 * storage, the URL, logs or a window title.
 */

const MANILA_DATE = new Intl.DateTimeFormat("en-PH", {
  timeZone: "Asia/Manila",
  year: "numeric",
  month: "long",
  day: "numeric",
});

const MANILA_DATE_TIME = new Intl.DateTimeFormat("en-PH", {
  timeZone: "Asia/Manila",
  year: "numeric",
  month: "long",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

export function formatManilaDate(value) {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? MANILA_DATE.format(date) : "";
}

export function formatManilaDateTime(value) {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? MANILA_DATE_TIME.format(date) : "";
}

/** The slip status shown on the establishment record. */
export function ownerSlipStatusText(establishment) {
  if (!establishment?.tracking_code_issued_at) {
    return "No Owner's Slip yet";
  }
  const date = formatManilaDate(establishment.tracking_code_issued_at);
  const staff = establishment.tracking_code_issued_by_name;
  return staff
    ? `Owner's Slip issued on ${date} by ${staff}`
    : `Owner's Slip issued on ${date}`;
}

/** The mobile screen owners use (mobile/lib/sanitation_public/owner_portal_view.dart). */
export const OWNER_APP_INSTRUCTIONS =
  "Open the Mauban Sanitary app → Establishment Portal (“Check your sanitary permit status”), " +
  "then scan this QR or type the tracking code.";

export const PRIVATE_WARNING =
  "This code is PRIVATE. Do not post it. It is different from the permit number.";

export const TRACKING_CODE_NOT_INCLUDED = "Tracking code not included";

/** Shown in the print window while the code is being fetched. */
export function printPreparingHtml() {
  return `<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Preparing printout</title></head>
<body style="font-family: Arial, sans-serif; padding: 24px;">
  <p>Preparing the printout…</p>
</body>
</html>`;
}

/**
 * The QR as SVG markup whose payload is exactly the plain code (no URL).
 * Rendered into a detached element that is discarded at once.
 */
export function trackingCodeQrSvg(code) {
  const container = document.createElement("div");
  const root = createRoot(container);
  flushSync(() => {
    root.render(
      <QRCodeSVG
        value={code}
        size={168}
        level="M"
        includeMargin={true}
        role="img"
        aria-label="Tracking code QR"
      />
    );
  });
  const markup = container.innerHTML;
  root.unmount();
  return markup;
}

/**
 * The tracking-code block of the printout. `slip` is the tracking-code answer
 * ({tracking_code, issued_at, issued_by}) or null when the code could not be
 * included (then a visible note says so and no code or QR is printed).
 */
export function trackingCodeSectionHtml(slip, { businessName, permitNumberText }) {
  const permitLine = `<div class="print-qr-permit">Permit Number: <strong>${escapeSlipText(
    permitNumberText
  )}</strong></div>`;

  if (!slip?.tracking_code) {
    return `
        <div class="print-qr-banner print-tracking-missing">
          <div class="print-qr-details">
            <div class="print-qr-tag">Owner's Tracking Code</div>
            <div class="print-qr-title">${escapeSlipText(businessName)}</div>
            ${permitLine}
            <p class="print-tracking-note"><strong>${TRACKING_CODE_NOT_INCLUDED}.</strong>
              Print again once the tracking code is available.</p>
          </div>
        </div>`;
  }

  const issuedAt = formatManilaDateTime(slip.issued_at);
  const issuedBy = slip.issued_by || "";
  return `
        <div class="print-qr-banner print-tracking">
          <div class="print-qr-code">${trackingCodeQrSvg(slip.tracking_code)}</div>
          <div class="print-qr-details">
            <div class="print-qr-tag">Owner's Tracking Code (private)</div>
            <div class="print-qr-title">${escapeSlipText(businessName)}</div>
            ${permitLine}
            <div class="print-tracking-code">${escapeSlipText(slip.tracking_code)}</div>
            <p class="print-tracking-steps">${escapeSlipText(OWNER_APP_INSTRUCTIONS)}</p>
            ${issuedAt ? `<p class="print-tracking-issued">Code issued: ${escapeSlipText(issuedAt)}${
              issuedBy ? ` by ${escapeSlipText(issuedBy)}` : ""
            }</p>` : ""}
          </div>
        </div>
        <div class="print-private">${escapeSlipText(PRIVATE_WARNING)}
          Lost this printout? Visit the Sanitary Office for a new copy.</div>`;
}
