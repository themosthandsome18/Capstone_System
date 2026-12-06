/**
 * T1 + T2: the destination's STARTING PRICE (pesos), or a range, on the web.
 *  - Edit/Add destination: ONE optional text input "Starting price (₱)": "1500" or "1500-2000". The payload still carries the two numeric keys
 *    starting_price and price_up_to; empty is null (never 0); a bad text or a second price below the first is refused with a plain message.
 *  - Details panel: the row "Starting price": "₱1,500–₱2,000", "₱1,500" or "Not set".
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import DestinationManagement, { startingPriceText } from "./DestinationManagement";
import { PRICE_FORMAT_MESSAGE, PRICE_ORDER_MESSAGE } from "../utils/priceRange";
import { useTourismData } from "../context/TourismDataContext";

jest.mock("../context/TourismDataContext", () => ({ useTourismData: jest.fn() }));
jest.mock("react-router-dom", () => ({ useLocation: () => ({ pathname: "/destinations" }) }), { virtual: true });
jest.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div>{children}</div>,
  Marker: ({ children }) => <div>{children}</div>,
  Popup: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
  useMap: () => ({ setView: jest.fn(), getZoom: () => 13 }),
  useMapEvents: () => null,
}));
jest.mock("leaflet", () => ({
  __esModule: true,
  default: { DivIcon: class {} },
  DivIcon: class {},
}));

const RESORT = {
  resort_id: 4,
  resort_name: "Beach One",
  is_active: true,
  type: "Beach Resort",
  location: "Cagbalete, Mauban",
  access: "Boat",
  short_description: "A beach.",
  with_mayors_permit: true,
  tourism_rating: 4.8,
  review_count: 1,
  monthly_arrivals: 1,
  yearly_arrivals: 2,
  itinerary_ids: [],
  images: [],
  latitude: 14.2,
  longitude: 121.7,
};

function setup(resort = RESORT) {
  const value = {
    referenceTables: { resorts: [resort], itineraries: [] },
    feedbackEntries: [],
    updateFeedbackEntry: jest.fn(),
    hideFeedbackEntry: jest.fn(),
    unhideFeedbackEntry: jest.fn(),
    createResort: jest.fn().mockResolvedValue({}),
    updateResort: jest.fn().mockResolvedValue({ ...resort }),
    uploadResortImage: jest.fn(),
  };
  useTourismData.mockReturnValue(value);
  render(<DestinationManagement initialTab="destinations" />);
  return value;
}

const card = () => screen.getByRole("heading", { name: "Beach One" }).closest(".destination-card");
function openEdit() {
  fireEvent.click(within(card()).getByTitle("Edit Destination & Images"));
  return screen.getByRole("form", { name: "Edit destination" });
}
function openDetails() {
  fireEvent.click(within(card()).getByRole("button", { name: /Details/ }));
  return document.querySelector(".gmaps-modal-content");
}
const input = (form) => within(form).getByLabelText(/Starting price \(₱\)/);
async function save(form) {
  await act(async () => {
    fireEvent.submit(form);
  });
}

describe("startingPriceText", () => {
  it("puts the peso sign and thousands separators on a whole price", () => {
    expect(startingPriceText(1500)).toBe("₱1,500");
    expect(startingPriceText("1500.00")).toBe("₱1,500");
    expect(startingPriceText("1234567")).toBe("₱1,234,567");
  });

  it("keeps two decimals only when there are cents, and says nothing for not set", () => {
    expect(startingPriceText("1500.50")).toBe("₱1,500.50");
    expect(startingPriceText(0)).toBe("₱0");
    for (const empty of [null, undefined, "", "  ", "abc"]) expect(startingPriceText(empty)).toBeNull();
  });
});

describe("the Edit destination form: one text box for a price or a range", () => {
  it("is ONE optional text input 'Starting price (₱)', empty when no price is set, with the helper text", () => {
    setup();
    const form = openEdit();
    const field = input(form);
    expect(field.type).toBe("text");
    expect(field.value).toBe("");
    expect(field.required).toBe(false);
    expect(within(form).getAllByLabelText(/Starting price/)).toHaveLength(1);
    expect(within(form).queryByLabelText(/Up to/i)).toBeNull();
    expect(within(form).getByText("One price (e.g. 1500) or a range (e.g. 1500-2000). Optional.")).toBeTruthy();
  });

  it("shows a saved price as 1500, and a saved range as 1500-2000 (no ₱, no commas)", () => {
    setup({ ...RESORT, starting_price: "1500.00" });
    expect(input(openEdit()).value).toBe("1500");
  });

  it("shows a saved range as 1500-2000", () => {
    setup({ ...RESORT, starting_price: "1500.00", price_up_to: "2000.00" });
    expect(input(openEdit()).value).toBe("1500-2000");
  });

  it("sends both numeric keys as null when the box is empty, never 0", async () => {
    const data = setup();
    await save(openEdit());
    expect(data.updateResort).toHaveBeenCalledTimes(1);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload).toHaveProperty("starting_price", null);
    expect(payload).toHaveProperty("price_up_to", null);
  });

  it("sends one price as starting_price with price_up_to null", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "₱1,800.50" } });
    await save(form);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload.starting_price).toBe(1800.5);
    expect(payload.price_up_to).toBeNull();
  });

  it("sends a range as the two numbers", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "1500-2000" } });
    await save(form);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload.starting_price).toBe(1500);
    expect(payload.price_up_to).toBe(2000);
  });

  it("sends equal prices as one price", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "1500 to 1500" } });
    await save(form);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload.starting_price).toBe(1500);
    expect(payload.price_up_to).toBeNull();
  });

  it("sends both null when a saved range is cleared", async () => {
    const data = setup({ ...RESORT, starting_price: "1500.00", price_up_to: "2000.00" });
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "" } });
    await save(form);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload.starting_price).toBeNull();
    expect(payload.price_up_to).toBeNull();
  });

  it("sends a real 0 as 0 (free entry is a price)", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "0" } });
    await save(form);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload.starting_price).toBe(0);
    expect(payload.price_up_to).toBeNull();
  });

  it("refuses a second price below the first, saves nothing, and says so", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "2000-1500" } });
    await save(form);
    expect(data.updateResort).not.toHaveBeenCalled();
    expect(within(form).getByText(PRICE_ORDER_MESSAGE)).toBeTruthy();
    expect(PRICE_ORDER_MESSAGE).toBe("The second price must be higher than the first.");
  });

  it.each(["abc", "1.5k", "1-2-3", "-5", "10.999"])("refuses %j with the format message and saves nothing", async (text) => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: text } });
    await save(form);
    expect(data.updateResort).not.toHaveBeenCalled();
    expect(within(form).getByText("Enter a price like 1500 or a range like 1500-2000.")).toBeTruthy();
    expect(PRICE_FORMAT_MESSAGE).toBe("Enter a price like 1500 or a range like 1500-2000.");
  });

  it("is in the Add form too, empty", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: /Add Destination/ }));
    const form = screen.getByRole("form", { name: "Add destination" });
    expect(input(form).value).toBe("");
    expect(input(form).required).toBe(false);
  });
});

describe("the details panel", () => {
  const cells = (body) =>
    Array.from(body.querySelectorAll(".dest-fact")).map((cell) => [
      cell.querySelector(".dest-label")?.textContent,
      cell.querySelector(".dest-value")?.textContent,
    ]);

  it("shows a range as ₱1,500–₱2,000", () => {
    setup({ ...RESORT, starting_price: "1500.00", price_up_to: "2000.00" });
    expect(cells(openDetails())).toContainEqual(["Starting price", "₱1,500–₱2,000"]);
  });

  it("shows one price as ₱1,500", () => {
    setup({ ...RESORT, starting_price: "1500.00" });
    expect(cells(openDetails())).toContainEqual(["Starting price", "₱1,500"]);
  });

  it("shows only the first price when the upper one is not above it", () => {
    setup({ ...RESORT, starting_price: "1500.00", price_up_to: "1500.00" });
    expect(cells(openDetails())).toContainEqual(["Starting price", "₱1,500"]);
  });

  it("shows Not set when nobody has set a price (and never ₱0)", () => {
    setup();
    const body = openDetails();
    expect(cells(body)).toContainEqual(["Starting price", "Not set"]);
    expect(body.textContent).not.toContain("₱0");
  });

  it("shows ₱0 for a real zero", () => {
    setup({ ...RESORT, starting_price: "0.00" });
    expect(cells(openDetails())).toContainEqual(["Starting price", "₱0"]);
  });
});
