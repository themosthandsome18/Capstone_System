import { apiRequest } from "../../shared/apiClient";
import {
  fetchSanitationTourismResorts,
  linkTourismResort,
  searchEstablishmentCandidates,
  unlinkTourismResort,
} from "./sanitationApi";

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

test("candidate search sends only q (and an optional limit), never a resort", async () => {
  apiRequest.mockResolvedValue([]);
  await searchEstablishmentCandidates("sun set");
  expect(apiRequest).toHaveBeenCalledWith("/sanitation/tourism-resorts/establishment-candidates/?q=sun+set", {
    errorMessage: "Sanitation API request failed.",
  });
  await searchEstablishmentCandidates("ab", { limit: 5 });
  expect(apiRequest.mock.calls[1][0]).toBe("/sanitation/tourism-resorts/establishment-candidates/?q=ab&limit=5");
});

test("link and unlink POST exactly the confirmed bodies", async () => {
  apiRequest.mockResolvedValue({});
  await linkTourismResort(7, 52);
  expect(apiRequest).toHaveBeenCalledWith("/sanitation/tourism-resorts/7/link/", {
    errorMessage: "Sanitation API request failed.",
    method: "POST",
    body: JSON.stringify({ establishment_id: 52, confirm: true }),
  });
  await unlinkTourismResort(7);
  expect(apiRequest).toHaveBeenLastCalledWith("/sanitation/tourism-resorts/7/unlink/", {
    errorMessage: "Sanitation API request failed.",
    method: "POST",
    body: JSON.stringify({ confirm: true }),
  });
});
