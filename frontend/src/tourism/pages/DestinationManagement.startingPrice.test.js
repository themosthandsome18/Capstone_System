/**
 * T1: the destination's STARTING PRICE (pesos) on the web.
 *  - Edit/Add destination: an optional number input "Starting price (₱)"; empty is sent as null (never 0), a negative number is refused.
 *  - Details panel: the row "Starting price" with ₱ and thousands separators; "Not set" when nobody has said.
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import DestinationManagement, { startingPriceText } from "./DestinationManagement";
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
    expect(startingPriceText(250)).toBe("₱250");
  });

  it("keeps two decimals only when there are cents", () => {
    expect(startingPriceText("1500.50")).toBe("₱1,500.50");
    expect(startingPriceText(99.9)).toBe("₱99.90");
  });

  it("says ₱0 for a real zero, and nothing for not set", () => {
    expect(startingPriceText(0)).toBe("₱0");
    expect(startingPriceText("0.00")).toBe("₱0");
    for (const empty of [null, undefined, "", "  ", "abc"]) expect(startingPriceText(empty)).toBeNull();
  });
});

describe("the Edit destination form", () => {
  it("has an optional number input 'Starting price (₱)' that starts empty when no price is set", () => {
    setup();
    const field = input(openEdit());
    expect(field.type).toBe("number");
    expect(field.value).toBe("");
    expect(field.required).toBe(false);
    expect(field.min).toBe("0");
    expect(field.step).toBe("0.01");
  });

  it("shows the saved price for editing", () => {
    setup({ ...RESORT, starting_price: "1500.00" });
    expect(input(openEdit()).value).toBe("1500");
  });

  it("sends null when the box is empty, never 0", async () => {
    const data = setup();
    await save(openEdit());
    expect(data.updateResort).toHaveBeenCalledTimes(1);
    const payload = data.updateResort.mock.calls[0][1];
    expect(payload).toHaveProperty("starting_price", null);
  });

  it("sends the typed price", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "1800.50" } });
    await save(form);
    expect(Number(data.updateResort.mock.calls[0][1].starting_price)).toBe(1800.5);
  });

  it("sends null when the saved price is cleared", async () => {
    const data = setup({ ...RESORT, starting_price: "1500.00" });
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "" } });
    await save(form);
    expect(data.updateResort.mock.calls[0][1].starting_price).toBeNull();
  });

  it("sends a real 0 as 0 (free entry is a price)", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "0" } });
    await save(form);
    expect(Number(data.updateResort.mock.calls[0][1].starting_price)).toBe(0);
    expect(data.updateResort.mock.calls[0][1].starting_price).not.toBeNull();
  });

  it("refuses a negative price with a plain message and saves nothing", async () => {
    const data = setup();
    const form = openEdit();
    fireEvent.change(input(form), { target: { value: "-5" } });
    await save(form);
    expect(data.updateResort).not.toHaveBeenCalled();
    expect(within(form).getByText("The starting price cannot be below 0.")).toBeTruthy();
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

  it("shows 'Starting price' with the formatted peso amount", () => {
    setup({ ...RESORT, starting_price: "1500.00" });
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
