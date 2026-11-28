import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuthProvider } from "./AuthContext";
import LoginPage from "./LoginPage";

jest.mock("react-router-dom", () => ({
  Navigate: () => null,
  useNavigate: () => jest.fn(),
  useLocation: () => ({ pathname: "/login" }),
}), { virtual: true });

const originalFetch = global.fetch;

function openLogin() {
  return render(<AuthProvider><LoginPage /></AuthProvider>);
}

beforeEach(() => {
  window.localStorage.clear();
  global.fetch = jest.fn(() => Promise.reject(new Error("Unexpected request")));
});

afterEach(() => { global.fetch = originalFetch; });

test("password is hidden by default with an accessible non-submit eye control", () => {
  openLogin();
  const password = screen.getByPlaceholderText("Password");
  expect(password.type).toBe("password");
  expect(password.autocomplete).toBe("current-password");
  expect(screen.getByRole("button", { name: "Show password" }).type).toBe("button");
  expect(global.fetch).not.toHaveBeenCalled();
});

test("pointer toggles preserve exact text, input identity, selection and focus", () => {
  openLogin();
  const password = screen.getByPlaceholderText("Password");
  const exact = "  Synthetic Only  ";
  fireEvent.change(password, { target: { value: exact } });
  password.focus();
  password.setSelectionRange(3, 8);
  userEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(password.type).toBe("text");
  expect(password.value).toBe(exact);
  expect(document.activeElement).toBe(password);
  expect([password.selectionStart, password.selectionEnd]).toEqual([3, 8]);
  userEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(screen.getByPlaceholderText("Password")).toBe(password);
  expect(password.type).toBe("password");
  expect(password.value).toBe(exact);
  expect(document.activeElement).toBe(password);
  expect(global.fetch).not.toHaveBeenCalled();
});

test("keyboard users can focus and activate the control without submitting", () => {
  openLogin();
  const password = screen.getByPlaceholderText("Password");
  password.focus();
  userEvent.tab();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Show password" }));
  userEvent.keyboard(" ");
  expect(password.type).toBe("text");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Hide password" }));
  userEvent.keyboard("{Enter}");
  expect(password.type).toBe("password");
  expect(global.fetch).not.toHaveBeenCalled();
});

test("reopening the form resets visibility to hidden", () => {
  const view = openLogin();
  userEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(screen.getByPlaceholderText("Password").type).toBe("text");
  view.unmount();
  openLogin();
  expect(screen.getByPlaceholderText("Password").type).toBe("password");
  expect(screen.getByRole("button", { name: "Show password" })).toBeTruthy();
  expect(global.fetch).not.toHaveBeenCalled();
});

test("toggling retains server validation and exact submitted credentials", async () => {
  global.fetch = jest.fn(() => Promise.resolve({
    ok: false, status: 401, text: async () => JSON.stringify({ detail: "Invalid username or password." }),
  }));
  openLogin();
  fireEvent.change(screen.getByPlaceholderText("Username"), { target: { value: "synthetic-user" } });
  const password = screen.getByPlaceholderText("Password");
  const exact = "  Synthetic Only  ";
  fireEvent.change(password, { target: { value: exact } });
  userEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(global.fetch).not.toHaveBeenCalled();
  userEvent.click(screen.getByRole("button", { name: "LOG IN" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Invalid username or password.");
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(global.fetch.mock.calls[0][1].body)).toEqual({ username: "synthetic-user", password: exact });
  userEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(screen.getByRole("alert").textContent).toBe("Invalid username or password.");
  expect(password.value).toBe(exact);
  expect(window.localStorage.length).toBe(0);
  expect(global.fetch).toHaveBeenCalledTimes(1);
});

test("toggling while login is pending does not duplicate the request", async () => {
  let resolve;
  global.fetch = jest.fn(() => new Promise((done) => { resolve = done; }));
  openLogin();
  fireEvent.change(screen.getByPlaceholderText("Username"), { target: { value: "synthetic-user" } });
  fireEvent.change(screen.getByPlaceholderText("Password"), { target: { value: "Synthetic Only" } });
  userEvent.click(screen.getByRole("button", { name: "LOG IN" }));
  expect(screen.getByRole("button", { name: "LOGGING IN..." }).disabled).toBe(true);
  userEvent.click(screen.getByRole("button", { name: "Show password" }));
  userEvent.click(screen.getByRole("button", { name: "Hide password" }));
  expect(global.fetch).toHaveBeenCalledTimes(1);
  resolve({ ok: false, status: 401, text: async () => JSON.stringify({ detail: "Invalid username or password." }) });
  await waitFor(() => expect(screen.getByRole("button", { name: "LOG IN" }).disabled).toBe(false));
});
