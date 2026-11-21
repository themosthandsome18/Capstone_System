import { apiRequest } from "../../shared/apiClient";
import { fetchSanitationTourismResorts } from "./sanitationApi";

jest.mock("../../shared/apiClient", () => ({
  apiRequest: jest.fn(),
  buildQueryString: jest.requireActual("../../shared/apiClient").buildQueryString,
}));
beforeEach(() => apiRequest.mockReset());

test("default request reads active resorts only, with GET and no body", async () => {
  apiRequest.mockResolvedValue([]);
  await fetchSanitationTourismResorts();
  expect(apiRequest).toHaveBeenCalledWith("/sanitation/tourism-resorts/", {
    errorMessage: "Sanitation API request failed.",
  });
});

test("show-inactive request sends include_inactive=true", async () => {
  apiRequest.mockResolvedValue([]);
  await fetchSanitationTourismResorts({ includeInactive: true });
  expect(apiRequest.mock.calls[0][0]).toBe("/sanitation/tourism-resorts/?include_inactive=true");
  await fetchSanitationTourismResorts({ includeInactive: false });
  expect(apiRequest.mock.calls[1][0]).toBe("/sanitation/tourism-resorts/");
});
