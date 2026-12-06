// A destination's price as staff type it and as the screens say it. One text box, "Starting price (₱)", holds ONE price ("1500") or a RANGE
// ("1500-2000"); the form sends the two numbers (starting_price and price_up_to). The server stays the authority: it checks the same rules.

export const PRICE_FORMAT_MESSAGE = "Enter a price like 1500 or a range like 1500-2000.";
export const PRICE_ORDER_MESSAGE = "The second price must be higher than the first.";

// A number is digits with at most two decimals: no sign, no exponent, no "k".
const NUMBER = "[0-9]+(?:[.][0-9]{1,2})?";
const SHAPE = new RegExp(`^(${NUMBER})(?:(?:-|–|—|to)(${NUMBER}))?$`, "i");

const none = (error = "") => ({ starting_price: null, price_up_to: null, error });

/**
 * "1500" -> { starting_price: 1500, price_up_to: null }; "1500-2000" -> { 1500, 2000 }; "" -> both null.
 * Accepts ₱, P and PHP in front of a number, commas, spaces, and "-", "–", "—" or "to" between the two. A second price equal to the first is
 * one price. A second price below the first, and anything that is not one or two numbers, is refused with `error` set (both values null).
 */
export function parsePriceInput(text) {
  const raw = text === null || text === undefined ? "" : String(text).trim();
  if (raw === "") return none();
  const cleaned = raw
    .replace(/,/g, "")
    .replace(/(?:php|p|₱) *(?=[0-9])/gi, "") // a currency sign or prefix in front of a number
    .replace(/ *(-|–|—) */g, "$1")
    .replace(/ *to */gi, "to")
    .trim();
  const match = SHAPE.exec(cleaned);
  if (!match) return none(PRICE_FORMAT_MESSAGE);
  const first = Number(match[1]);
  if (match[2] === undefined) return { starting_price: first, price_up_to: null, error: "" };
  const second = Number(match[2]);
  if (second < first) return none(PRICE_ORDER_MESSAGE);
  return { starting_price: first, price_up_to: second === first ? null : second, error: "" };
}

const isSet = (value) => value !== null && value !== undefined && String(value).trim() !== "" && Number.isFinite(Number(value));

/** "₱1,500" ("₱1,500.50" with cents); null when no price is set. A real 0 is "₱0". */
export function pesoText(value) {
  if (!isSet(value)) return null;
  const amount = Number(value);
  const cents = Math.round(amount * 100) % 100 !== 0;
  return `₱${amount.toLocaleString("en-US", { minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: 2 })}`;
}

// A range only counts when the upper price is above the starting price; otherwise the starting price stands alone.
const hasRange = (start, upTo) => isSet(start) && isSet(upTo) && Number(upTo) > Number(start);

/** The details row: "₱1,500–₱2,000" (en dash), "₱1,500", or null when there is no starting price (the caller says "Not set"). */
export function formatPriceRange(start, upTo) {
  if (!isSet(start)) return null;
  return hasRange(start, upTo) ? `${pesoText(start)}–${pesoText(upTo)}` : pesoText(start);
}

/** What the box shows for the stored values: "" , "1500" or "1500-2000" (no ₱, no commas, no trailing zeros). */
export function priceInputText(start, upTo) {
  if (!isSet(start)) return "";
  return hasRange(start, upTo) ? `${Number(start)}-${Number(upTo)}` : String(Number(start));
}
