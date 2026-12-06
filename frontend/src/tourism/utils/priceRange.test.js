/**
 * T2: the one "Starting price (₱)" text box of the destination form: "1500" or a range "1500-2000".
 * parsePriceInput is a pure function: text in, { starting_price, price_up_to, error } out.
 */
import {
  PRICE_FORMAT_MESSAGE,
  PRICE_ORDER_MESSAGE,
  formatPriceRange,
  parsePriceInput,
  priceInputText,
} from "./priceRange";

const ok = (starting_price, price_up_to = null) => ({ starting_price, price_up_to, error: "" });

describe("parsePriceInput: accepted forms", () => {
  it.each([
    ["1500", ok(1500)],
    ["  1500  ", ok(1500)],
    ["0", ok(0)],
    ["1500.5", ok(1500.5)],
    ["1500.50", ok(1500.5)],
    ["₱1500", ok(1500)],
    ["₱ 1,500", ok(1500)],
    ["P1500", ok(1500)],
    ["p1500", ok(1500)],
    ["PHP1500", ok(1500)],
    ["PHP 1,500", ok(1500)],
    ["php 1500", ok(1500)],
    ["1,500", ok(1500)],
    ["1,234,567", ok(1234567)],
  ])("one price: %j", (text, expected) => {
    expect(parsePriceInput(text)).toEqual(expected);
  });

  it.each([
    ["1500-2000", ok(1500, 2000)],
    ["1500 - 2000", ok(1500, 2000)],
    ["1500–2000", ok(1500, 2000)], // en dash
    ["1500—2000", ok(1500, 2000)], // em dash
    ["1500 to 2000", ok(1500, 2000)],
    ["1500to2000", ok(1500, 2000)],
    ["1500 TO 2000", ok(1500, 2000)],
    ["₱1,500-₱2,000", ok(1500, 2000)],
    ["₱1,500 – ₱2,000", ok(1500, 2000)],
    ["P1500-P2000", ok(1500, 2000)],
    ["PHP 1,500 to PHP 2,000", ok(1500, 2000)],
    ["1500.50-2000.75", ok(1500.5, 2000.75)],
    ["0-100", ok(0, 100)],
  ])("a range: %j", (text, expected) => {
    expect(parsePriceInput(text)).toEqual(expected);
  });

  it("empty (or only spaces) is no price at all: both null", () => {
    expect(parsePriceInput("")).toEqual(ok(null, null));
    expect(parsePriceInput("   ")).toEqual(ok(null, null));
    expect(parsePriceInput(null)).toEqual(ok(null, null));
    expect(parsePriceInput(undefined)).toEqual(ok(null, null));
  });

  it("a second price equal to the first is one price (up_to null)", () => {
    expect(parsePriceInput("1500-1500")).toEqual(ok(1500, null));
    expect(parsePriceInput("1500.00 to 1500")).toEqual(ok(1500, null));
  });
});

describe("parsePriceInput: rejected forms", () => {
  it("a second price below the first says the order message", () => {
    for (const text of ["2000-1500", "2000 to 1500", "10.01-10", "1500–0"]) {
      const result = parsePriceInput(text);
      expect(result.error).toBe(PRICE_ORDER_MESSAGE);
      expect(result.starting_price).toBeNull();
      expect(result.price_up_to).toBeNull();
    }
    expect(PRICE_ORDER_MESSAGE).toBe("The second price must be higher than the first.");
  });

  it.each([
    "abc",
    "free",
    "1.5k",
    "1k-2k",
    "1500-",
    "-1500",
    "-5",
    "1500--2000",
    "1500-2000-2500",
    "1-2-3",
    "1500 2000",
    "1500,2000a",
    "10.999",
    "1500-2000.123",
    "1500.",
    "₱",
    "to",
    "1500 to",
    "1,5,0,0x",
    "1e3",
  ])("anything else is the format message: %j", (text) => {
    const result = parsePriceInput(text);
    expect(result.error).toBe(PRICE_FORMAT_MESSAGE);
    expect(result.starting_price).toBeNull();
    expect(result.price_up_to).toBeNull();
  });

  it("says the format message in these words", () => {
    expect(PRICE_FORMAT_MESSAGE).toBe("Enter a price like 1500 or a range like 1500-2000.");
  });
});

describe("priceInputText: what the box shows for stored values", () => {
  it("is empty when there is no starting price", () => {
    expect(priceInputText(null, null)).toBe("");
    expect(priceInputText(undefined, undefined)).toBe("");
    expect(priceInputText("", "")).toBe("");
  });

  it("is the number alone, without ₱ or commas", () => {
    expect(priceInputText("1500.00", null)).toBe("1500");
    expect(priceInputText(1500, undefined)).toBe("1500");
    expect(priceInputText("1500.50", null)).toBe("1500.5");
    expect(priceInputText("1234567.00", null)).toBe("1234567");
    expect(priceInputText("0.00", null)).toBe("0");
  });

  it("is 'N-M' for a range", () => {
    expect(priceInputText("1500.00", "2000.00")).toBe("1500-2000");
    expect(priceInputText(1500, 2000.5)).toBe("1500-2000.5");
  });

  it("shows only the first price when the upper one is not above it (or not set)", () => {
    expect(priceInputText("1500.00", "1500.00")).toBe("1500");
    expect(priceInputText("1500.00", "1000.00")).toBe("1500");
  });

  it("round-trips through the parser", () => {
    for (const [a, b] of [[1500, null], [1500, 2000], [0, 100], [99.9, 120.25]]) {
      const parsed = parsePriceInput(priceInputText(a, b));
      expect(parsed).toEqual(ok(a, b));
    }
  });
});

describe("formatPriceRange: the details row", () => {
  it("is ₱a–₱b (en dash) for a range, with thousands separators", () => {
    expect(formatPriceRange("1500.00", "2000.00")).toBe("₱1,500–₱2,000");
    expect(formatPriceRange(1500, 2000.5)).toBe("₱1,500–₱2,000.50");
  });

  it("is ₱a when there is only a starting price, or the upper one is not above it", () => {
    expect(formatPriceRange("1500.00", null)).toBe("₱1,500");
    expect(formatPriceRange(1500, undefined)).toBe("₱1,500");
    expect(formatPriceRange("1500.00", "1500.00")).toBe("₱1,500");
    expect(formatPriceRange("1500.00", "1000.00")).toBe("₱1,500");
    expect(formatPriceRange(0, null)).toBe("₱0");
  });

  it("is null when there is no starting price (the caller says Not set)", () => {
    expect(formatPriceRange(null, null)).toBeNull();
    expect(formatPriceRange("", "2000")).toBeNull();
    expect(formatPriceRange(undefined, undefined)).toBeNull();
  });
});
