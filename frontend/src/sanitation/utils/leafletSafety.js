/**
 * Leaflet 1.9 ends an animated zoom (a zoom button or wheel, or fitBounds / setView) with a plain
 * 250 ms `setTimeout` that calls `map._onZoomTransitionEnd`. `map.remove()` does not cancel it, so
 * a map removed in that time (the page left, or replaced by a loader) throws
 * "Cannot read properties of undefined (reading '_leaflet_pos')" from the timer.
 * `map.stop()` does not help: it never clears that timer.
 *
 * This makes the timer's call do nothing once the map has lost its pane. It must be in place before
 * the animation starts, because Leaflet binds the method when it starts the timer. Returns a
 * function that puts Leaflet's own method back.
 */
export function guardRemovedMapZoomEnd(map) {
  const original = map?._onZoomTransitionEnd;
  if (typeof original !== "function") return () => {};
  const hadOwn = Object.prototype.hasOwnProperty.call(map, "_onZoomTransitionEnd");
  const guarded = function guardedZoomTransitionEnd(...args) {
    if (!this._mapPane) {
      // A removed map has nothing left to finish.
      this._animatingZoom = false;
      return undefined;
    }
    return original.apply(this, args);
  };
  map._onZoomTransitionEnd = guarded;
  return () => {
    if (map._onZoomTransitionEnd !== guarded) return;
    if (hadOwn) map._onZoomTransitionEnd = original;
    else delete map._onZoomTransitionEnd;
  };
}
