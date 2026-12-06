/**
 * Leaflet ends an animated zoom with a plain 250 ms timer that map.remove() does not cancel, so a
 * map removed in that time throws "Cannot read properties of undefined (reading '_leaflet_pos')".
 * These tests use the real Leaflet in jsdom, with the zoom animation switched on.
 */
import L from "leaflet";
import { guardRemovedMapZoomEnd } from "./leafletSafety";

function realMap() {
  const container = document.createElement("div");
  Object.defineProperty(container, "clientWidth", { value: 800 });
  Object.defineProperty(container, "clientHeight", { value: 500 });
  document.body.appendChild(container);
  const map = L.map(container).setView([14.185, 121.731], 14);
  // jsdom has no 3D CSS, so Leaflet would never animate: switch it on, with a layer to animate.
  map._zoomAnimated = true;
  const layer = document.createElement("div");
  layer.className = "leaflet-zoom-animated";
  map.getPane("mapPane").appendChild(layer);
  return map;
}

beforeEach(() => jest.useFakeTimers());
afterEach(() => { jest.useRealTimers(); document.body.innerHTML = ""; });

/** What Leaflet does one animation frame after an animated zoom is asked for (setZoom, fitBounds, a zoom button). */
function startZoomAnimation(map, zoom = map.getZoom() + 1) {
  map._moveStart(true, false)._animateZoom(map.getCenter(), zoom, true);
  expect(map._animatingZoom).toBe(true);
}

function zoomThenRemove(map) {
  startZoomAnimation(map);                 // starts the 250 ms timer
  jest.advanceTimersByTime(20);
  map.remove();                            // the page left, or the data reloaded
}

test("Leaflet itself still throws when the map is removed during a zoom animation", () => {
  const map = realMap();
  zoomThenRemove(map);
  expect(() => jest.advanceTimersByTime(300)).toThrow(/reading '_leaflet_pos'/);
});

test("with the guard, a map removed during a zoom animation ends quietly", () => {
  const map = realMap();
  guardRemovedMapZoomEnd(map);
  zoomThenRemove(map);
  expect(() => jest.advanceTimersByTime(300)).not.toThrow();
  expect(map._animatingZoom).toBe(false);
});

test("a map that is still there finishes its zoom as before", () => {
  const map = realMap();
  guardRemovedMapZoomEnd(map);
  const moves = jest.fn();
  map.on("zoomend", moves);
  startZoomAnimation(map, 16);
  jest.advanceTimersByTime(400);
  expect(map.getZoom()).toBe(16);
  expect(map._animatingZoom).toBe(false);
  expect(moves).toHaveBeenCalled();
});

test("the cleanup puts Leaflet's own method back", () => {
  const map = realMap();
  const inherited = map._onZoomTransitionEnd;
  const restore = guardRemovedMapZoomEnd(map);
  expect(map._onZoomTransitionEnd).not.toBe(inherited);
  restore();
  expect(map._onZoomTransitionEnd).toBe(inherited);
  expect(Object.prototype.hasOwnProperty.call(map, "_onZoomTransitionEnd")).toBe(false);
});

test("something that is not a Leaflet map is left alone", () => {
  expect(() => guardRemovedMapZoomEnd(null)()).not.toThrow();
  expect(() => guardRemovedMapZoomEnd({})()).not.toThrow();
});
