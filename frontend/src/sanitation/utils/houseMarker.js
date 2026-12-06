/**
 * The small house that marks a household on the GIS map. Inline SVG, so the map marker (an HTML
 * string for Leaflet) and the legend draw exactly the same shape. The viewBox ends just under the
 * house's base, so the bottom centre of the icon is the point on the ground.
 */

// Roof, then body: apex, right eave, right wall, base, left wall, left eave.
export const HOUSE_PATH = "M16 2 L30 15 H26 V28 H6 V15 H2 Z";
export const HOUSE_DOOR = { x: 13, y: 19, width: 6, height: 9, rx: 1 };
// Room around the shape for the white outline; the selected ring may spill a little below it.
export const HOUSE_VIEW_BOX = "-4 -4 40 33";

const SIZES = { normal: [30, 25], selected: [40, 33] };

export function houseIconSpec(selected = false) {
  const [width, height] = selected ? SIZES.selected : SIZES.normal;
  return { width, height, anchor: [width / 2, height], popupAnchor: [0, -height + 4] };
}

const escapeHtml = (text) => String(text ?? "")
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

/** The marker's HTML. `label` is the accessible name: "<household head> — <status>". */
export function houseMarkerHtml({ color, selected = false, label = "" }) {
  const { width, height } = houseIconSpec(selected);
  const { x, y, width: doorWidth, height: doorHeight, rx } = HOUSE_DOOR;
  return `<div role="img" aria-label="${escapeHtml(label)}" style="position: relative; width: ${width}px; height: ${height}px; cursor: pointer;">
  <svg width="${width}" height="${height}" viewBox="${HOUSE_VIEW_BOX}" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style="overflow: visible; filter: drop-shadow(0 3px 5px rgba(0,0,0,0.4)); transition: all 0.2s ease;">
    ${selected ? `<path d="${HOUSE_PATH}" fill="none" stroke="#0f172a" stroke-width="6" stroke-linejoin="round"/>` : ""}
    <path d="${HOUSE_PATH}" fill="${color}" stroke="white" stroke-width="2.5" stroke-linejoin="round"/>
    <rect x="${x}" y="${y}" width="${doorWidth}" height="${doorHeight}" rx="${rx}" fill="white" opacity="0.95"/>
  </svg>
</div>`;
}
