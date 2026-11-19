function getDefaultApiBaseUrl() {
  const hostname = window.location.hostname || "127.0.0.1";
  return `${window.location.protocol}//${hostname}:8000/api`;
}

export const API_BASE_URL = (
  process.env.REACT_APP_API_BASE_URL || getDefaultApiBaseUrl()
).replace(/\/$/, "");

export const AUTH_TOKEN_KEY = "capstone_auth_token";


export function getStoredAuthToken() {
  return window.localStorage.getItem(AUTH_TOKEN_KEY);
}


export function setStoredAuthToken(token) {
  if (token) {
    window.localStorage.setItem(AUTH_TOKEN_KEY, token);
    window.dispatchEvent(new Event("capstone-auth-changed"));
    return;
  }

  window.localStorage.removeItem(AUTH_TOKEN_KEY);
  window.dispatchEvent(new Event("capstone-auth-changed"));
}


export function clearStoredAuthTokenIfCurrent(expectedToken) {
  if (!expectedToken || getStoredAuthToken() !== expectedToken) {
    return false;
  }
  setStoredAuthToken("");
  return true;
}


export function buildQueryString(params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      query.set(key, value);
    }
  });

  const serialized = query.toString();
  return serialized ? `?${serialized}` : "";
}


export async function apiRequest(endpoint, options = {}) {
  const { auth = true, errorMessage, timeout = 30000, ...fetchOptions } = options;
  const token = auth ? getStoredAuthToken() : "";
  const isFormData = fetchOptions.body instanceof FormData;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const requestOptions = {
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Token ${token}` } : {}),
      "Accept-Encoding": "gzip, deflate, br",
      ...(fetchOptions.headers || {}),
    },
    signal: fetchOptions.signal || controller.signal,
    ...fetchOptions,
  };
  const requestHeaders = requestOptions.headers || {};
  const authorization = typeof requestHeaders.get === "function"
    ? requestHeaders.get("Authorization")
    : (Array.isArray(requestHeaders) ? requestHeaders : Object.entries(requestHeaders))
      .find(([name]) => name.toLowerCase() === "authorization")?.[1];

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, requestOptions);
  } catch (requestError) {
    if (requestError.name === "AbortError") {
      const error = new Error(
        `Connection timed out while reaching the backend at ${API_BASE_URL}. The server may be waking up or offline. Please retry.`
      );
      error.status = 408;
      error.details = { detail: error.message };
      throw error;
    }

    const error = new Error(
      `Cannot connect to the backend at ${API_BASE_URL}. Check if Django is running.`
    );
    error.details = { detail: error.message };
    throw error;
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    if (response.status === 401 && auth && authorization === `Token ${token}`) {
      clearStoredAuthTokenIfCurrent(token);
    }
    const responseText = await response.text();
    const details = parseResponseDetails(responseText);
    const message =
      errorMessage || getErrorMessage(details) || responseText ||
      `Request failed with ${response.status}`;

    const error = new Error(message);
    error.status = response.status;
    error.details = details;
    throw error;
  }

  if (response.status === 204) {
    return null;
  }

  return response.json();
}


function parseResponseDetails(responseText) {
  if (!responseText) {
    return null;
  }

  try {
    return JSON.parse(responseText);
  } catch {
    return responseText;
  }
}


function getErrorMessage(details) {
  if (!details || typeof details !== "object") {
    return "";
  }

  return details.detail || details.message || "";
}
