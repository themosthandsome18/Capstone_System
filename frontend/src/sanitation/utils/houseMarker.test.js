/** The small house that marks a household on the GIS map. */
import { HOUSE_PATH, houseIconSpec, houseMarkerHtml } from "./houseMarker";

const render = (options) => {
  const holder = document.createElement("div");
  holder.innerHTML = houseMarkerHtml({ color: "#dc2626", label: "Cruz — Needs Assistance", ...options });
  return holder;
};

describe("houseIconSpec", () => {
  test("is anchored at the bottom centre, so the location point stays exact", () => {
    for (const selected of [false, true]) {
      const spec = houseIconSpec(selected);
      expect(spec.anchor).toEqual([spec.width / 2, spec.height]);
      expect(spec.popupAnchor[0]).toBe(0);
      expect(spec.popupAnchor[1]).toBeLessThan(-spec.height / 2);
    }
  });

  test("the selected house is larger", () => {
    expect(houseIconSpec(true).width).toBeGreaterThan(houseIconSpec(false).width);
    expect(houseIconSpec(true).height).toBeGreaterThan(houseIconSpec(false).height);
  });

  test("is about the size of the pin it replaces (26x34, selected 34x44)", () => {
    expect(houseIconSpec(false).width).toBeGreaterThanOrEqual(26);
    expect(houseIconSpec(false).width).toBeLessThanOrEqual(34);
    expect(houseIconSpec(true).width).toBeLessThanOrEqual(44);
  });
});

describe("houseMarkerHtml", () => {
  test("draws a roof and a body in the status colour, with a white outline and a door", () => {
    const root = render();
    const body = root.querySelector("path[fill='#dc2626']");
    expect(body).not.toBeNull();
    expect(body.getAttribute("d")).toBe(HOUSE_PATH);
    expect(body.getAttribute("stroke")).toBe("white");
    expect(root.querySelector("rect[fill='white']")).not.toBeNull();
  });

  test("the shape has an apex above the eaves and a body below them", () => {
    const numbers = HOUSE_PATH.match(/-?\d+(\.\d+)?/g).map(Number);
    const ys = numbers.filter((_, index) => index % 2 === 1 || false);
    expect(Math.min(...ys)).toBeLessThan(10);
    expect(Math.max(...ys)).toBeGreaterThan(20);
  });

  test("has a soft shadow so it stands out on any tile", () => {
    expect(render().querySelector("svg").getAttribute("style")).toMatch(/drop-shadow/);
  });

  test("the selected house has a dark ring and is larger", () => {
    const normal = render();
    const selected = render({ selected: true });
    expect(normal.querySelectorAll("path")).toHaveLength(1);
    expect(selected.querySelectorAll("path")).toHaveLength(2);
    expect(selected.querySelector("path[fill='none']").getAttribute("stroke")).toBe("#0f172a");
    expect(Number(selected.querySelector("svg").getAttribute("width"))).toBeGreaterThan(Number(normal.querySelector("svg").getAttribute("width")));
  });

  test("is named for assistive technology", () => {
    expect(render().querySelector("[role='img']").getAttribute("aria-label")).toBe("Cruz — Needs Assistance");
  });

  test("a name cannot break out of the markup", () => {
    const root = render({ label: `"><img src=x onerror=alert(1)> & Co` });
    expect(root.querySelector("img")).toBeNull();
    expect(root.querySelector("[role='img']").getAttribute("aria-label")).toBe(`"><img src=x onerror=alert(1)> & Co`);
  });
});
