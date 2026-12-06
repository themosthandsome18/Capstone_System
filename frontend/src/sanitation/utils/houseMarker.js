/**
 * The small house that marks a household on the GIS map: the house shape of the shared marker
 * module (markerShapes.js), under the names the house code already uses.
 */
import { HOUSE_DOOR, MARKER_SHAPES, MARKER_VIEW_BOX, markerHtml, markerIconSpec } from "./markerShapes";

export const HOUSE_PATH = MARKER_SHAPES.house.path;
export { HOUSE_DOOR };
export const HOUSE_VIEW_BOX = MARKER_VIEW_BOX;

export const houseIconSpec = markerIconSpec;

/** The marker's HTML. `label` is the accessible name: "<household head> — <status>". */
export function houseMarkerHtml(options) {
  return markerHtml(MARKER_SHAPES.house, options);
}
