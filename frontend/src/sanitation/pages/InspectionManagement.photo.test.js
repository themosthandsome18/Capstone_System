import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import InspectionManagement from "./InspectionManagement";
import { fetchSanitationRequirementState } from "../services/sanitationApi";

jest.mock("react-router-dom", () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic-inspector" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));

const establishment = { id: 1, business_name: "Synthetic resort", business_type: 2, permit_size: "sp", inspection_frequency: "monthly" };
const state = { establishment_id: 1, base_inspection_id: null, zero_requirements: false,
  requirements: [{ requirement_id: 3, name: "Recorded requirement", is_complied: true, from_base: false, note: "Carried note" }] };
const snapshot = { version: 1, business_type_id: 2, permit_size: "sp", requirements: [[3, "Recorded requirement", true]] };
const draft = { id: 10, establishment: 1, is_draft: true, base_inspection_id: null, base_inspection_known_empty: true,
  expected_requirement_catalogue: snapshot, inspection_date: "2026-01-01",
  checklist_items: [{ id: 11, requirement_name: "Recorded requirement", is_complied: true, notes: "" }] };
const STORED = "/media/inspections/0123abcd.jpg";
const SHOWN = "http://localhost:8000/media/inspections/0123abcd.jpg";
const mockCtx = { establishments: [establishment], businessTypes: [{ id: 2, requirements: [{ id: 3, requirement_name: "Recorded requirement", permit_size: "sp" }] }],
  inspections: [], loading: false, createInspection: jest.fn(), updateInspection: jest.fn() };

const jpeg = (name = "visit.jpg", size = 100, type = "image/jpeg") => {
  const file = new File(["x"], name, { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
};

beforeEach(() => {
  jest.clearAllMocks(); mockCtx.inspections = []; mockCtx.establishments = [establishment];
  URL.createObjectURL = jest.fn(() => "blob:preview");
  URL.revokeObjectURL = jest.fn();
  fetchSanitationRequirementState.mockResolvedValue(state);
  mockCtx.createInspection.mockImplementation(async (payload, options) => ({ ...draft, ...payload,
    checklist_items: payload.checklist_items.map((row, index) => ({ ...row, id: 11 + index })),
    expected_requirement_catalogue: snapshot, photo_documentation: options?.photo ? STORED : "" }));
  mockCtx.updateInspection.mockImplementation(async (id, payload) => ({ id, ...payload, status_after_inspection_label: "Good Standing" }));
});

async function open() {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Conduct inspection for Synthetic resort"));
  await waitFor(() => expect(screen.queryByText("Loading current requirements...")).toBeNull());
  return document.querySelector(".inspection-modal");
}
const input = () => screen.getByLabelText("Inspection photo file");
const dropBox = () => screen.getByRole("button", { name: /Drag & drop a photo here, or click to upload/ });
const choose = (...files) => fireEvent.change(input(), { target: { files } });
const preview = () => screen.queryByRole("img", { name: "Preview of the chosen file" });
const saveDraft = async () => {
  fireEvent.click(screen.getByText("Save Draft"));
  await waitFor(() => expect(mockCtx.createInspection).toHaveBeenCalledTimes(1));
};

test("the box is a real control: a file input for images, opened by a click", async () => {
  await open();
  expect(input()).toHaveAttribute("type", "file");
  expect(input().getAttribute("accept")).toContain("image/jpeg");
  expect(input().getAttribute("accept")).toContain(".heic");
  expect(input()).not.toHaveAttribute("multiple");
  const opened = jest.spyOn(input(), "click").mockImplementation(() => {});
  expect(dropBox()).toHaveAttribute("type", "button");
  fireEvent.click(dropBox());
  expect(opened).toHaveBeenCalledTimes(1);
});

test("a dropped photo is selected, previewed with its name, and the browser does not open it", async () => {
  await open();
  const over = new Event("dragover", { bubbles: true, cancelable: true });
  dropBox().dispatchEvent(over);
  expect(over.defaultPrevented).toBe(true);
  expect(fireEvent.drop(dropBox(), { dataTransfer: { files: [jpeg("kitchen.jpg")] } })).toBe(false);
  expect(preview()).toHaveAttribute("src", "blob:preview");
  expect(screen.getByText("kitchen.jpg")).toBeInTheDocument();
  expect(mockCtx.createInspection).not.toHaveBeenCalled();
});

test("Remove takes the photo away again, and the save is then the ordinary one", async () => {
  await open();
  choose(jpeg());
  fireEvent.click(screen.getByRole("button", { name: "Remove photo" }));
  expect(preview()).toBeNull();
  expect(dropBox()).toBeInTheDocument();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview");
  await saveDraft();
  expect(mockCtx.createInspection.mock.calls[0][1]).toEqual({ refresh: true });
});

test.each([
  ["a PDF", [jpeg("scan.pdf", 100, "application/pdf")], "Only JPG, PNG, WebP and HEIC images are allowed."],
  ["a file over 5 MB", [jpeg("big.jpg", 5 * 1024 * 1024 + 1)], "File size exceeds 5MB limit."],
  ["an empty file", [jpeg("empty.jpg", 0)], "That file is empty."],
  ["two files at once", [jpeg("a.jpg"), jpeg("b.jpg")], "Only one photo can be attached. Choose a single file."],
])("%s is refused with a clear reason", async (_name, files, message) => {
  await open();
  fireEvent.drop(dropBox(), { dataTransfer: { files } });
  expect(screen.getByRole("alert")).toHaveTextContent(message);
  expect(preview()).toBeNull();
});

test("exactly 5 MB and a HEIC photo without a browser type are accepted", async () => {
  await open();
  choose(jpeg("edge.jpg", 5 * 1024 * 1024));
  expect(preview()).toBeInTheDocument();
  choose(jpeg("phone.HEIC", 100, ""));
  expect(screen.getByText("phone.HEIC")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("saving with a photo passes it beside the very same inspection", async () => {
  await open(); await saveDraft();
  const [plain, plainOptions] = mockCtx.createInspection.mock.calls[0];
  expect(plainOptions).toEqual({ refresh: true });
  document.body.innerHTML = "";
  jest.clearAllMocks();
  fetchSanitationRequirementState.mockResolvedValue(state);
  mockCtx.createInspection.mockResolvedValue({ ...draft, checklist_items: draft.checklist_items });
  await open();
  const file = jpeg();
  choose(file);
  await saveDraft();
  const [payload, options] = mockCtx.createInspection.mock.calls[0];
  expect(payload).toEqual(plain);
  expect(payload.notes_prefilled).toBe(true);
  expect(payload.checklist_items).toEqual([{ requirement_name: "Recorded requirement", is_complied: true, notes: "Carried note" }]);
  expect(payload).not.toHaveProperty("photo_documentation");
  expect(options).toEqual({ refresh: true, photo: file });
});

test("submitting sends the photo with the first save only", async () => {
  await open();
  const file = jpeg();
  choose(file);
  fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(mockCtx.updateInspection).toHaveBeenCalledTimes(1));
  expect(mockCtx.createInspection.mock.calls[0][1]).toEqual({ refresh: false, photo: file });
  const [, update, ...rest] = mockCtx.updateInspection.mock.calls[0];
  expect(rest).toEqual([]);
  expect(update).not.toHaveProperty("photo_documentation");
  expect(update).not.toHaveProperty("photo");
});

test("the server's reason is shown and the chosen photo is kept", async () => {
  mockCtx.createInspection.mockRejectedValue({ status: 400, details: { detail: "The uploaded file is not a valid image." } });
  await open();
  choose(jpeg());
  await saveDraft();
  await waitFor(() => expect(screen.getByText("The uploaded file is not a valid image.")).toBeInTheDocument());
  expect(preview()).toBeInTheDocument();
});

test("after the first save the saved photo replaces the upload control", async () => {
  mockCtx.updateInspection.mockRejectedValue({ status: 500, details: { detail: "Synthetic failure" } });
  await open();
  choose(jpeg());
  fireEvent.click(screen.getByText("Submit Inspection"));
  await waitFor(() => expect(screen.getByText("Synthetic failure")).toBeInTheDocument());
  expect(screen.getByRole("img", { name: "Attached to this inspection" })).toHaveAttribute("src", SHOWN);
  expect(screen.queryByLabelText("Inspection photo file")).toBeNull();
  expect(preview()).toBeNull();
});

test("a resumed draft shows its saved photo read-only, from the API host", async () => {
  mockCtx.inspections = [{ ...draft, photo_documentation: STORED }];
  await open();
  const image = screen.getByRole("img", { name: "Attached to this inspection" });
  expect(image).toHaveAttribute("src", SHOWN);
  expect(image.closest("a")).toHaveAttribute("href", SHOWN);
  expect(image.closest("a")).toHaveAttribute("rel", "noopener noreferrer");
  expect(screen.queryByLabelText("Inspection photo file")).toBeNull();
  expect(screen.queryByRole("button", { name: "Remove photo" })).toBeNull();
});

test("a draft saved without a photo says one can only be added on the first save", async () => {
  mockCtx.inspections = [{ ...draft, photo_documentation: "" }];
  await open();
  expect(screen.getByText("No photo was attached. A photo can only be added on the first save.")).toBeInTheDocument();
  expect(screen.queryByLabelText("Inspection photo file")).toBeNull();
});

function detailOf(record) {
  mockCtx.inspections = [{ ...draft, id: 30, is_draft: false, status_after_inspection: "good_standing", ...record }];
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("View inspection history for Synthetic resort"));
  fireEvent.click(document.querySelector(".inspection-history-row"));
  return within(document.querySelector(".inspection-detail-modal"));
}

test("the details of a finalized inspection show its photo", () => {
  const detail = detailOf({ photo_documentation: STORED });
  expect(detail.getByRole("heading", { name: "Photo Documentation" })).toBeInTheDocument();
  expect(detail.getByRole("img", { name: "Attached to this inspection" })).toHaveAttribute("src", SHOWN);
});

test("a whole storage address is used as it is", () => {
  const url = "https://storage.example.invalid/media/inspections/a.jpg";
  expect(detailOf({ photo_documentation: url }).getByRole("img", { name: "Attached to this inspection" })).toHaveAttribute("src", url);
});

test("without a photo the details say so", () => {
  const detail = detailOf({ photo_documentation: "" });
  expect(detail.getByText("No photo attached.")).toBeInTheDocument();
  expect(detail.queryByRole("img")).toBeNull();
});

test.each(["javascript:alert(1)", "synthetic.jpg", "//elsewhere.invalid/a.jpg"])(
  "an unusable stored value %p is never turned into a link or an image", value => {
    const detail = detailOf({ photo_documentation: value });
    expect(detail.getByText("A photo reference is recorded but cannot be displayed.")).toBeInTheDocument();
    expect(detail.queryByRole("img")).toBeNull();
    expect(detail.queryByRole("link")).toBeNull();
  });
