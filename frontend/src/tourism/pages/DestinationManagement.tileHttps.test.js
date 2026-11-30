/**
 * The destination mini-map in Destination Management requests its Google map tiles over https
 * (same host and parameters), so the HTTPS site loads them without mixed content.
 * The mini-map only renders deep inside a resort's detail flow, so this reads the source.
 */
const fs = require("fs");
const path = require("path");

const source = fs.readFileSync(path.join(__dirname, "DestinationManagement.js"), "utf8");

test("the mini-map tile URL uses https", () => {
  expect(source).toContain('url="https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}"');
});

test("no map tile URL is requested over plain http", () => {
  expect(source).not.toMatch(/http:\/\/mt\d\.google\.com/);
});
