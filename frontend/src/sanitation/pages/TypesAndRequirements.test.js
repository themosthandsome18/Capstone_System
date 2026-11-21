import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, within } from "@testing-library/react";

let mockCtx;
jest.mock("../context/SanitationDataContext", () => ({ useSanitationData: () => mockCtx }));
const TypesAndRequirements = require("./TypesAndRequirements").default;

const STANDARD = ["Xerox copy of DTI/SEC/CDA", "Barangay Clearance of owner"];
function rows(typeId, extra) {
  let id = typeId * 100;
  return ["sp", "large"].flatMap((size) => [...STANDARD, ...extra].map((name) => ({
    id: ++id, business_type: typeId, permit_size: size, requirement_name: name, is_required: true,
  })));
}

beforeEach(() => {
  mockCtx = {
    loading: false,
    error: "",
    businessTypes: [
      { id: 1, name: "Water Refilling Station", inspection_frequency: "monthly", requirements: rows(1, ["Bacteriological Test of Product Water"]) },
      { id: 2, name: "Resort / Picnic Ground", inspection_frequency: "quarterly", requirements: rows(2, ["Trained Lifeguard", "First Aid Kit"]) },
    ],
  };
});

test("there is no SP / Large toggle and one requirement list is shown", () => {
  render(<TypesAndRequirements />);
  expect(screen.queryByRole("button", { name: "SP (Small)" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Large" })).not.toBeInTheDocument();
  expect(screen.queryByText(/\((SP|Large)\)/)).not.toBeInTheDocument();

  const heading = screen.getByRole("heading", { name: "Additional Requirements for Water Refilling Station" });
  expect(heading).toBeInTheDocument();
  // Each requirement appears once (the identical Large rows are not listed twice).
  for (const name of [...STANDARD, "Bacteriological Test of Product Water"]) {
    expect(screen.getAllByText(name)).toHaveLength(1);
  }
  expect(screen.getByText(/these 3 requirements are automatically loaded/)).toBeInTheDocument();
});

test("choosing another business type shows its single list", () => {
  render(<TypesAndRequirements />);
  fireEvent.click(screen.getByRole("button", { name: /Resort \/ Picnic Ground/ }));
  const additional = screen.getByRole("heading", { name: "Additional Requirements for Resort / Picnic Ground" }).parentElement;
  expect(within(additional).getByText("Trained Lifeguard")).toBeInTheDocument();
  expect(within(additional).getByText("First Aid Kit")).toBeInTheDocument();
  expect(screen.getAllByText("Trained Lifeguard")).toHaveLength(1);
  expect(screen.getByText(/these 4 requirements are automatically loaded/)).toBeInTheDocument();
});
