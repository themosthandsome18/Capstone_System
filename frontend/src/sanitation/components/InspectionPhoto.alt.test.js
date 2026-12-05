/** Alternative text says what the picture is of, without repeating that it is a picture. */
import React from "react";
import { render, screen } from "@testing-library/react";
import { InspectionPhotoPicker, SavedInspectionPhoto } from "./InspectionPhoto";

const REDUNDANT = /\b(image|photo|picture)\b/i;

test("a saved inspection photo", () => {
  render(<SavedInspectionPhoto value="https://storage.test/inspections/a.jpg" />);
  const alt = screen.getByRole("img").getAttribute("alt");
  expect(alt).toBe("Attached to this inspection");
  expect(alt).not.toMatch(REDUNDANT);
});

test("the preview of a chosen file", () => {
  URL.createObjectURL = jest.fn(() => "blob:synthetic");
  URL.revokeObjectURL = jest.fn();
  render(<InspectionPhotoPicker file={new File(["x"], "visit.jpg", { type: "image/jpeg" })} onChange={() => {}} />);
  const alt = screen.getByRole("img").getAttribute("alt");
  expect(alt).toBe("Preview of the chosen file");
  expect(alt).not.toMatch(REDUNDANT);
});
