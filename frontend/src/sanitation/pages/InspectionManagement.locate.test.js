/** Inspection Management: an establishment's location icon opens the GIS map on that establishment. */
import React from "react";
import "@testing-library/jest-dom";
import { fireEvent, render, screen } from "@testing-library/react";
import InspectionManagement from "./InspectionManagement";

const mockNavigate = jest.fn();
jest.mock("react-router-dom", () => ({ useNavigate: () => mockNavigate }), { virtual: true });
jest.mock("../../auth/AuthContext", () => ({ useAuth: () => ({ user: { username: "synthetic-inspector" } }) }));
jest.mock("../services/sanitationApi", () => ({ fetchSanitationRequirementState: jest.fn() }));
jest.mock("../context/SanitationDataContext", () => ({
  useSanitationData: () => ({
    establishments: [{ id: 41, business_name: "Synthetic resort", business_type: 2, permit_size: "sp", inspection_frequency: "monthly" }],
    businessTypes: [{ id: 2, requirements: [] }], inspections: [], loading: false, createInspection: jest.fn(), updateInspection: jest.fn(),
  }),
}));

test("the location icon opens the GIS map on that establishment", () => {
  render(<InspectionManagement />);
  fireEvent.click(screen.getByLabelText("Locate Synthetic resort on GIS Map"));
  expect(mockNavigate).toHaveBeenCalledWith("/sanitation/gis-map", { state: { mode: "establishments", reportId: 41 } });
});
