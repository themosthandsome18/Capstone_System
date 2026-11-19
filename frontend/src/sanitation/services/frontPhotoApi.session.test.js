import { fetchFrontPhoto, uploadFrontPhoto } from "./frontPhotoApi";
import { AUTH_TOKEN_KEY, setStoredAuthToken } from "../../shared/apiClient";

const operations = [
  ["read", () => fetchFrontPhoto("household", 1, undefined, "synthetic-session-a")],
  ["upload", () => uploadFrontPhoto("establishment", 1,
    new File(["synthetic"], "synthetic.png", { type: "image/png" }), undefined, "synthetic-session-a")],
];

beforeEach(() => {
  window.localStorage.clear();
  setStoredAuthToken("synthetic-session-a");
  global.fetch = jest.fn();
});

test.each(operations)("a rejected photo %s clears only its current session", async (_, request) => {
  global.fetch.mockResolvedValue({ status: 401, ok: false });
  await expect(request()).rejects.toMatchObject({ status: 401 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBeNull();
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

test.each(operations)("a delayed rejected photo %s preserves a newer session", async (_, request) => {
  let finish;
  global.fetch.mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  const rejected = request().catch((error) => error);
  setStoredAuthToken("synthetic-session-b");
  finish({ status: 401, ok: false });
  expect((await rejected).status).toBe(401);
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
});

test.each(operations)("a photo %s server failure retains the valid session", async (_, request) => {
  global.fetch.mockResolvedValue({ status: 503, ok: false });
  await expect(request()).rejects.toBeInstanceOf(Error);
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
  expect(global.fetch).toHaveBeenCalledTimes(1);
});
