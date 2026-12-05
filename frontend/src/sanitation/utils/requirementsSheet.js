import { escapeSlipText } from "./escapeSlipText";

/**
 * The printable requirements sheet of one business type: A4 portrait, black and white, in its own
 * print window (no app chrome). The office header is the one the inspection report and the
 * establishment record print. The caller passes the very lists the page shows.
 */

function requirementList(heading, requirements, emptyText) {
  const body = requirements.length
    ? `<ol>${requirements
        .map((item) => `<li><span class="box" aria-hidden="true">&#9744;</span> <span class="name">${escapeSlipText(item.requirement_name)}</span></li>`)
        .join("")}</ol>`
    : `<p>${escapeSlipText(emptyText)}</p>`;
  return `<section><h4>${escapeSlipText(heading)}</h4>${body}</section>`;
}

export function requirementsSheetHtml({ typeName, frequency, standard, additional, printedAt }) {
  const additionalSection = additional.length
    ? requirementList(`Additional Requirements for ${typeName}`, additional, "")
    : "";
  return `<!doctype html>
<html>
  <head>
    <meta charset="utf-8">
    <title>Sanitary Permit Requirements - ${escapeSlipText(typeName)}</title>
    <style>
      @page { size: A4 portrait; margin: 16mm; }
      body { font-family: Arial, sans-serif; color: #111827; background: #fff; margin: 32px; }
      .office { text-align: center; border-bottom: 2px solid #111827; padding-bottom: 14px; margin-bottom: 22px; }
      .office h1 { margin: 6px 0 2px; font-size: 20px; text-transform: uppercase; }
      .office p { margin: 2px 0; font-size: 12px; }
      h2 { margin: 0 0 6px; font-size: 18px; text-align: center; }
      h3 { margin: 0 0 4px; font-size: 16px; text-align: center; }
      .frequency { margin: 0 0 20px; font-size: 13px; text-align: center; }
      h4 { margin: 18px 0 8px; font-size: 14px; border-bottom: 1px solid #111827; padding-bottom: 4px; break-after: avoid; }
      ol { margin: 0; padding-left: 26px; }
      li { font-size: 13px; line-height: 1.5; margin-bottom: 7px; break-inside: avoid; }
      .box { font-size: 17px; margin-right: 6px; }
      footer { margin-top: 28px; border-top: 1px solid #111827; padding-top: 8px; font-size: 11px; }
      @media print { body { margin: 0; } }
    </style>
  </head>
  <body>
    <div class="office">
      <p>Republic of the Philippines</p>
      <p>Province of Quezon</p>
      <h1>Mauban Municipal Health Office</h1>
      <p>Sanitary Section</p>
    </div>
    <h2>Sanitary Permit Requirements</h2>
    <h3>${escapeSlipText(typeName)}</h3>
    <p class="frequency">Inspection frequency: ${escapeSlipText(frequency)}</p>
    ${requirementList("Standard Requirements", standard, "No requirements found for this business type.")}
    ${additionalSection}
    <footer>Printed ${escapeSlipText(printedAt)}</footer>
  </body>
</html>`;
}

/** Opens the sheet and the print dialog. Returns false when the browser blocked the window. */
export function printRequirementsSheet(details) {
  const printWindow = window.open("", "_blank", "width=720,height=860");
  if (!printWindow) return false;
  const printedAt = new Intl.DateTimeFormat("en-PH", {
    year: "numeric",
    month: "long",
    day: "2-digit",
  }).format(new Date());
  printWindow.document.open?.();
  printWindow.document.write(requirementsSheetHtml({ ...details, printedAt }));
  printWindow.document.close();
  printWindow.focus?.();
  printWindow.print?.();
  return true;
}
