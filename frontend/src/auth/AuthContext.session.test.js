import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuthProvider, useAuth } from "./AuthContext";
import { apiRequest, AUTH_TOKEN_KEY, setStoredAuthToken } from "../shared/apiClient";

const userA = { id: 101, username: "synthetic-a", profile: { role: "sanitation" } };
const userB = { id: 102, username: "synthetic-b", profile: { role: "sanitation" } };

function answer(status, body = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
    json: async () => body,
  };
}

function deferred() {
  let resolve;
  const promise = new Promise((finish) => { resolve = finish; });
  return { promise, resolve };
}

function SessionView() {
  const { user, loading, sessionError, login, logout } = useAuth();
  return (
    <>
      <div data-testid="user">{user?.username || "signed-out"}</div>
      <div data-testid="loading">{String(loading)}</div>
      <div data-testid="session-error">{sessionError}</div>
      <button onClick={() => apiRequest("/private/").catch(() => {})}>Protected request</button>
      <button onClick={() => login("synthetic-b", "synthetic-input").catch(() => {})}>Sign in again</button>
      <button onClick={() => logout()}>Sign out</button>
    </>
  );
}

function mount() {
  render(<AuthProvider><SessionView /></AuthProvider>);
}

function pathOf(url) {
  return String(url).replace(/^.*\/api/, "");
}

async function restoredA() {
  mount();
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-a"));
}

beforeEach(() => {
  window.localStorage.clear();
  setStoredAuthToken("synthetic-session-a");
  global.fetch = jest.fn();
});

test("initial expired credentials become signed out without a server-outage message", async () => {
  global.fetch.mockResolvedValue(answer(401, { detail: "Token expired." }));
  mount();
  await waitFor(() => expect(screen.getByTestId("loading").textContent).toBe("false"));
  expect(screen.getByTestId("user").textContent).toBe("signed-out");
  expect(screen.getByTestId("session-error").textContent).toBe("");
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBeNull();
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

test("runtime expiry clears authenticated state and permits signing in again", async () => {
  let privateCalls = 0;
  global.fetch.mockImplementation((url) => {
    const path = pathOf(url);
    if (path === "/auth/me/") return Promise.resolve(answer(200, { user: userA }));
    if (path === "/auth/login/") return Promise.resolve(answer(200, { token: "synthetic-session-b", user: userB }));
    privateCalls += 1;
    return Promise.resolve(privateCalls === 1 ? answer(401, { detail: "Token revoked." }) : answer(200, {}));
  });
  await restoredA();
  fireEvent.click(screen.getByRole("button", { name: "Protected request" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("signed-out"));
  expect(screen.getByTestId("session-error").textContent).toBe("");
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-b"));
  fireEvent.click(screen.getByRole("button", { name: "Protected request" }));
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(4));
  expect(global.fetch.mock.calls[3][1].headers.Authorization).toBe("Token synthetic-session-b");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-b");
});

test("a delayed protected 401 does not sign a newer user out", async () => {
  const oldRequest = deferred();
  global.fetch.mockImplementation((url) => {
    const path = pathOf(url);
    if (path === "/auth/me/") return Promise.resolve(answer(200, { user: userA }));
    if (path === "/auth/login/") return Promise.resolve(answer(200, { token: "synthetic-session-b", user: userB }));
    return oldRequest.promise;
  });
  await restoredA();
  fireEvent.click(screen.getByRole("button", { name: "Protected request" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-b"));
  await act(async () => { oldRequest.resolve(answer(401, { detail: "Token expired." })); });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-b");
  expect(screen.getByTestId("session-error").textContent).toBe("");
});

test.each([401, 503])("a stale restore error (%s) does not alter a newer session", async (status) => {
  const oldRestore = deferred();
  global.fetch.mockImplementation((url) => pathOf(url) === "/auth/me/"
    ? oldRestore.promise : Promise.resolve(answer(200, { token: "synthetic-session-b", user: userB })));
  mount();
  fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-b"));
  await act(async () => { oldRestore.resolve(answer(status, { detail: "Synthetic response." })); });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-b");
  expect(screen.getByTestId("session-error").textContent).toBe("");
});

test("a stale successful restore cannot overwrite a newer user", async () => {
  const oldRestore = deferred();
  global.fetch.mockImplementation((url) => pathOf(url) === "/auth/me/"
    ? oldRestore.promise : Promise.resolve(answer(200, { token: "synthetic-session-b", user: userB })));
  mount();
  fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-b"));
  await act(async () => { oldRestore.resolve(answer(200, { user: userA })); });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-b");
});

test("a delayed logout cannot erase a newer sign-in", async () => {
  const oldLogout = deferred();
  global.fetch.mockImplementation((url) => {
    const path = pathOf(url);
    if (path === "/auth/me/") return Promise.resolve(answer(200, { user: userA }));
    if (path === "/auth/logout/") return oldLogout.promise;
    return Promise.resolve(answer(200, { token: "synthetic-session-b", user: userB }));
  });
  await restoredA();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in again" }));
  await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("synthetic-b"));
  await act(async () => { oldLogout.resolve(answer(204)); });
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-b");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-b");
});

test("a protected server failure preserves the valid session", async () => {
  global.fetch.mockImplementation((url) => Promise.resolve(pathOf(url) === "/auth/me/"
    ? answer(200, { user: userA }) : answer(503, { detail: "Temporarily unavailable." })));
  await restoredA();
  fireEvent.click(screen.getByRole("button", { name: "Protected request" }));
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(2));
  expect(window.localStorage.getItem(AUTH_TOKEN_KEY)).toBe("synthetic-session-a");
  expect(screen.getByTestId("user").textContent).toBe("synthetic-a");
  expect(screen.getByTestId("session-error").textContent).toBe("");
});
