import { useState } from "react";
import { FiEye, FiEyeOff, FiLock, FiUser } from "react-icons/fi";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import maubanLogo from "../tourism/assets/logoMauban.jpg";
import { getDefaultRouteForRole, useAuth } from "./AuthContext";
import { MOBILE_ONLY_MESSAGE } from "./roleAccess";
import "./LoginPage.css";


function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { isAuthenticated, loading, login, role, notice } = useAuth();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (loading) {
    return <div className="auth-loading">Loading...</div>;
  }

  if (isAuthenticated) {
    return <Navigate to={getDefaultRouteForRole(role)} replace />;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");

    try {
      const authenticatedUser = await login(username, password);
      const authenticatedRole = authenticatedUser.profile?.role;
      const returnPath = location.state?.from?.pathname;
      const nextPath =
        getSafeReturnPath(authenticatedRole, returnPath) ||
        getDefaultRouteForRole(authenticatedRole);
      navigate(nextPath, { replace: true });
    } catch (requestError) {
      setError(getLoginErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <aside className="login-brand-panel">
          <div className="brand-mark">
            <img src={maubanLogo} alt="Mauban logo" />
          </div>

          <div className="brand-copy">
            <p className="brand-kicker">Mauban Monitoring System</p>
            <h1>Welcome Back!</h1>
            <p>Access your assigned module with your staff account.</p>
          </div>
        </aside>

        <section className="login-form-panel">
          <div className="login-heading">
            <h2>welcome</h2>
            <p>Login into your account to continue</p>
          </div>

          <form className="login-form" onSubmit={handleSubmit}>
            <label className="login-field">
              <FiUser />
              <input
                autoComplete="username"
                placeholder="Username"
                type="text"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </label>

            <div className="login-field login-password-field">
              <FiLock aria-hidden="true" />
              <input
                aria-label="Password"
                autoComplete="current-password"
                placeholder="Password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              <button
                type="button"
                className="login-password-toggle"
                aria-label={showPassword ? "Hide password" : "Show password"}
                title={showPassword ? "Hide password" : "Show password"}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => setShowPassword((visible) => !visible)}
              >
                {showPassword ? <FiEyeOff aria-hidden="true" /> : <FiEye aria-hidden="true" />}
              </button>
            </div>

            {error || notice ? (
              <p className="login-error" role="alert">
                {error || notice}
              </p>
            ) : null}

            <button
              type="submit"
              className="login-submit"
              disabled={submitting}
            >
              {submitting ? "LOGGING IN..." : "LOG IN"}
            </button>

            <p className="login-note">Authorized accounts only</p>
          </form>
        </section>
      </section>
    </main>
  );
}


const UNREACHABLE_MESSAGE =
  "We couldn't reach the server. Please try again in a moment.";
const SERVER_ERROR_MESSAGE =
  "The server ran into a problem. Please try again in a moment.";


// Only a 401 means the credentials were rejected. Anything else is the
// server's problem, not the user's, and must not be reported as bad credentials.
function getLoginErrorMessage(requestError) {
  if (requestError?.code === "account_refused") {
    return MOBILE_ONLY_MESSAGE;
  }

  const status = requestError?.status;
  const detail = requestError?.details?.detail;

  if (status === 401) {
    return detail || "Invalid username or password.";
  }

  // 400: the server's own validation message, e.g. an empty field.
  if (status === 400 && typeof detail === "string" && detail) {
    return detail;
  }

  // No status: the request never got an answer (refused, offline, CORS).
  // 408: apiClient's own timeout.
  if (!status || status === 408) {
    return UNREACHABLE_MESSAGE;
  }

  return SERVER_ERROR_MESSAGE;
}


function getSafeReturnPath(role, returnPath) {
  if (!returnPath || returnPath === "/login") {
    return "";
  }

  if (role === "admin") {
    return returnPath === "/module-selection" ? returnPath : "";
  }

  if (role === "tourism") {
    return returnPath.startsWith("/sanitation") ? "" : returnPath;
  }

  if (role === "sanitation") {
    return returnPath.startsWith("/sanitation") ? returnPath : "";
  }

  return "";
}


export default LoginPage;
