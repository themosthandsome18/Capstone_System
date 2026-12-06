/**
 * The map markers of the GIS page: one visual language for the house (a household), the building
 * (an establishment) and the megaphone (a community report). Inline SVG, so the Leaflet marker (an
 * HTML string) and the legend draw exactly the same shape. Every shape has the same footprint, a
 * white outline, a soft shadow and a dark ring when selected, and the bottom centre of the icon is
 * the point on the ground.
 */

// Room around a shape for the white outline; the selected ring may spill a little below it.
export const MARKER_VIEW_BOX = "-4 -4 40 33";

const SIZES = { normal: [30, 25], selected: [40, 33] };

export function markerIconSpec(selected = false) {
  const [width, height] = selected ? SIZES.selected : SIZES.normal;
  return { width, height, anchor: [width / 2, height], popupAnchor: [0, -height + 4] };
}

export const escapeHtml = (text) => String(text ?? "")
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");

const white = { fill: "white", opacity: "0.95" };

export const HOUSE_DOOR = { x: 13, y: 19, width: 6, height: 9, rx: 1 };
const rect = (x, y, width, height, rx) => ({ tag: "rect", attrs: { x, y, width, height, rx, ...white } });

export const MARKER_SHAPES = {
  // Roof, then body: apex, right eave, right wall, base, left wall, left eave.
  house: {
    path: "M16 2 L30 15 H26 V28 H6 V15 H2 Z",
    details: [rect(HOUSE_DOOR.x, HOUSE_DOOR.y, HOUSE_DOOR.width, HOUSE_DOOR.height, HOUSE_DOOR.rx)],
  },
  // A block with a rounded top, two rows of two windows and a door.
  building: {
    path: "M6.5 3 H25.5 Q27 3 27 4.5 V28 H5 V4.5 Q5 3 6.5 3 Z",
    details: [rect(8.5, 7, 5, 4, 0.8), rect(18.5, 7, 5, 4, 0.8), rect(8.5, 14, 5, 4, 0.8), rect(18.5, 14, 5, 4, 0.8),
      rect(13, 21, 6, 7, 1)],
  },
  // A horn opening to the right, with a handle and a white rim.
  megaphone: {
    path: "M5 11 H11 L27 3 V25 L11 17 L12.5 28 H8.5 L7.5 17 H5 Z",
    details: [{ tag: "path", attrs: { d: "M23.5 7.5 V20.5", fill: "none", stroke: "white", "stroke-width": 2, "stroke-linecap": "round", opacity: "0.95" } }],
  },
};

const attributes = (attrs) => Object.entries(attrs).map(([name, value]) => `${name}="${value}"`).join(" ");

/** The marker's HTML. `label` is the accessible name. */
export function markerHtml(shape, { color, selected = false, label = "" }) {
  const { width, height } = markerIconSpec(selected);
  return `<div role="img" aria-label="${escapeHtml(label)}" style="position: relative; width: ${width}px; height: ${height}px; cursor: pointer;">
  <svg width="${width}" height="${height}" viewBox="${MARKER_VIEW_BOX}" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style="overflow: visible; filter: drop-shadow(0 3px 5px rgba(0,0,0,0.4)); transition: all 0.2s ease;">
    ${selected ? `<path d="${shape.path}" fill="none" stroke="#0f172a" stroke-width="6" stroke-linejoin="round"/>` : ""}
    <path d="${shape.path}" fill="${color}" stroke="white" stroke-width="2.5" stroke-linejoin="round"/>
    ${shape.details.map(({ tag, attrs }) => `<${tag} ${attributes(attrs)}/>`).join("\n    ")}
  </svg>
</div>`;
}
