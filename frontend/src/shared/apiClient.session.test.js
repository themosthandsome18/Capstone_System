import { apiRequest, AUTH_TOKEN_KEY, setStoredAuthToken } from "./apiClient";

function answer(status, body = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
    json: async () => body,
  };
}

beforeEach(() => {
  window.localStorage.clear();
  global.fetch = jest.fn();
});

test("a rejected protected token is cleared and is not sent by the next request", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValueOnce(answer(401, { detail: "Token expired." }))
    .mockResolvedValueOnce(answer(200, { ok: true }));

  await expect(apiRequest("/private/")).rejects.toMatchObject({ status: 401 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBeNull();
  await expect(apiRequest("/private/")).resolves.toEqual({ ok: true });
  expect(global.fetch.mock.calls[0][1].headers.Authorization).toBe("Token synthetic-session-a");
  expect(global.fetch.mock.calls[1][1].headers.Authorization).toBeUndefined();
  expect(global.fetch).toHaveBeenCalledTimes(2);
});

test("a delayed rejected request cannot clear a newer stored session", async () => {
  setStoredAuthToken("synthetic-session-a");
  let finish;
  global.fetch.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const rejected = apiRequest("/private/").catch((error) => error);
  setStoredAuthToken("synthetic-session-b");
  finish(answer(401, { detail: "Token revoked." }));

  expect((await rejected).status).toBe(401);
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

test("an anonymous credential rejection does not clear another stored session", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValue(answer(401, { detail: "Invalid credentials." }));
  await expect(apiRequest("/auth/login/", { auth: false, method: "POST" }))
    .rejects.toMatchObject({ status: 401 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
  expect(global.fetch.mock.calls[0][1].headers.Authorization).toBeUndefined();
});

test("a rejection of an explicitly different authorization header preserves the stored token", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValue(answer(401, { detail: "Invalid token." }));
  await expect(apiRequest("/private/", { headers: { Authorization: "Token synthetic-other" } }))
    .rejects.toMatchObject({ status: 401 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
});

test("a protected authorization refusal does not expire a valid stored session", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValue(answer(403, { detail: "This role cannot perform that action." }));
  await expect(apiRequest("/private/")).rejects.toMatchObject({ status: 403 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
});

test("a server failure preserves the session and is not retried automatically", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValue(answer(503, { detail: "Temporarily unavailable." }));
  await expect(apiRequest("/private/")).rejects.toMatchObject({ status: 503 });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

test("a valid protected response leaves its session intact", async () => {
  setStoredAuthToken("synthetic-session-a");
  global.fetch.mockResolvedValue(answer(200, { ok: true }));
  await expect(apiRequest("/private/")).resolves.toEqual({ ok: true });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
});
