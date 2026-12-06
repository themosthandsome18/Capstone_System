/** One marker module for the house, the building and the megaphone: the same visual language. */
import { markerHtml, markerIconSpec, MARKER_SHAPES } from "./markerShapes";
import { houseMarkerHtml } from "./houseMarker";

const dom = (html) => {
  const holder = document.createElement("div");
  holder.innerHTML = html;
  return holder;
};
const draw = (shape, options = {}) => dom(markerHtml(MARKER_SHAPES[shape], { color: "#ea580c", label: "Name — Status", ...options }));

describe("the shapes share the house's footprint and anchor", () => {
  test.each(["house", "building", "megaphone"])("%s: 30x25, or 40x33 selected, anchored at the bottom centre", (shape) => {
    for (const selected of [false, true]) {
      const spec = markerIconSpec(selected);
      expect([spec.width, spec.height]).toEqual(selected ? [40, 33] : [30, 25]);
      expect(spec.anchor).toEqual([spec.width / 2, spec.height]);
      expect(spec.popupAnchor).toEqual([0, -spec.height + 4]);
    }
    const svg = draw(shape).querySelector("svg");
    expect(svg.getAttribute("width")).toBe("30");
    expect(svg.getAttribute("height")).toBe("25");
    expect(svg.getAttribute("style")).toMatch(/drop-shadow/);
  });

  test.each(["house", "building", "megaphone"])("%s: colour fill, white outline, named, with a dark ring when selected", (shape) => {
    const plain = draw(shape);
    const body = plain.querySelector("path[fill='#ea580c']");
    expect(body.getAttribute("stroke")).toBe("white");
    expect(plain.querySelector("[role='img']").getAttribute("aria-label")).toBe("Name — Status");
    expect(plain.querySelectorAll("path[stroke='#0f172a']")).toHaveLength(0);
    const selected = draw(shape, { selected: true });
    expect(selected.querySelector("path[fill='none'][stroke='#0f172a']")).not.toBeNull();
    expect(selected.querySelector("svg").getAttribute("width")).toBe("40");
  });
});

describe("the building", () => {
  test("is a block with several windows and a door", () => {
    const root = draw("building");
    const white = [...root.querySelectorAll("rect[fill='white']")];
    expect(white.length).toBeGreaterThanOrEqual(4);
    const door = white.reduce((tallest, rect) => (Number(rect.getAttribute("height")) > Number(tallest.getAttribute("height")) ? rect : tallest));
    const bottoms = white.map((rect) => Number(rect.getAttribute("y")) + Number(rect.getAttribute("height")));
    expect(Math.max(...bottoms)).toBe(Number(door.getAttribute("y")) + Number(door.getAttribute("height")));
    expect(root.querySelector("path[fill='#ea580c']").getAttribute("d")).not.toBe(MARKER_SHAPES.house.path);
  });

  test("its base is level with the house's, so it stands on the same ground point", () => {
    const ys = (shape) => MARKER_SHAPES[shape].path.match(/-?\d+(\.\d+)?/g).map(Number).filter((_, index) => index % 2 === 1);
    expect(Math.max(...ys("building"))).toBe(Math.max(...ys("house")));
  });
});

describe("the megaphone", () => {
  test("is a horn that opens to one side, with a handle and a rim", () => {
    const root = draw("megaphone");
    expect(root.querySelector("path[fill='#ea580c']").getAttribute("d")).not.toBe(MARKER_SHAPES.house.path);
    expect(root.querySelector("path[stroke='white'][fill='none']")).not.toBeNull();
    expect(root.querySelector("rect")).toBeNull();
  });
});

describe("every shape", () => {
  test.each(["house", "building", "megaphone"])("%s: a name cannot break out of the markup", (shape) => {
    const root = draw(shape, { label: `"><img src=x onerror=alert(1)> & Co` });
    expect(root.querySelector("img")).toBeNull();
    expect(root.querySelector("[role='img']").getAttribute("aria-label")).toBe(`"><img src=x onerror=alert(1)> & Co`);
  });
});

test("the house is drawn exactly as before", () => {
  for (const selected of [false, true]) {
    expect(markerHtml(MARKER_SHAPES.house, { color: "#dc2626", selected, label: "Cruz — Needs Assistance" }))
      .toBe(houseMarkerHtml({ color: "#dc2626", selected, label: "Cruz — Needs Assistance" }));
  }
});
