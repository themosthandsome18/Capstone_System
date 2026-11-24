import { apiRequest } from "../../shared/apiClient";
import { fetchSanitationRequirementState } from "./sanitationApi";
jest.mock("../../shared/apiClient", () => ({ apiRequest: jest.fn(), buildQueryString: jest.fn() }));
beforeEach(() => jest.resetAllMocks());
test("shared state uses authenticated read-only request, with encoded establishment identity", async () => {
  apiRequest.mockResolvedValue({ base_inspection_id: null });
  expect(await fetchSanitationRequirementState("1/2")).toEqual({ base_inspection_id: null });
  expect(apiRequest).toHaveBeenCalledWith("/sanitation/establishments/1%2F2/requirement-state/", { errorMessage: "Sanitation API request failed." });
});
test("errors retain their status and details for safe UI handling", async () => {
  const error = { status: 403, details: { detail: "Forbidden" } };
  apiRequest.mockRejectedValue(error);
  await expect(fetchSanitationRequirementState(1)).rejects.toBe(error);
});
