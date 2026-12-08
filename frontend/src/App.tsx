import { useState } from "react";
import type { FormEvent } from "react";
import axios from "axios";
import {
  MessageCircle,
  LockKeyhole,
  UserRound,
  AtSign,
  Eye,
  EyeOff,
  ArrowRight,
  ShieldCheck,
} from "lucide-react";
import "./App.css";
import ChatDashboard from "./ChatDashboard";

const API = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"
});

type User = {
  id: number;
  full_name: string;
  username: string;
};

type Mode = "login" | "register";

function App() {
  const [mode, setMode] = useState<Mode>("login");
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [user, setUser] = useState<User | null>(null);

  const resetMessages = () => {
    setError("");
    setSuccess("");
  };

  const switchMode = (nextMode: Mode) => {
    setMode(nextMode);
    resetMessages();
    setPassword("");
    setConfirmPassword("");
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    resetMessages();

    if (mode === "register") {
      if (fullName.trim().length < 2) {
        setError("Please enter your full name.");
        return;
      }

      if (username.trim().length < 3) {
        setError("Username must contain at least 3 characters.");
        return;
      }

      if (password.length < 8) {
        setError("Password must contain at least 8 characters.");
        return;
      }

      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
    }

    setLoading(true);

    try {
      if (mode === "register") {
        await API.post("/api/auth/register", {
          full_name: fullName.trim(),
          username: username.trim(),
          password
        });

        setSuccess("Your account has been created. Please sign in.");
        setMode("login");
        setFullName("");
        setPassword("");
        setConfirmPassword("");
      } else {
        const response = await API.post("/api/auth/login", {
          username: username.trim(),
          password
        });

        const token: string = response.data.access_token;

        const meResponse = await API.get("/api/auth/me", {
          headers: {
            Authorization: `Bearer ${token}`
          }
        });

        localStorage.setItem("connectx_token", token);
        setUser(meResponse.data);
        setPassword("");
      }
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        const detail = err.response?.data?.detail;

        if (typeof detail === "string") {
          setError(detail);
        } else if (Array.isArray(detail)) {
          setError(detail.map((item: { msg?: string }) => item.msg || "Invalid input").join(", "));
        } else {
          setError("Unable to connect. Check that the ConnectX backend is running.");
        }
      } else {
        setError("Something went wrong. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  };

  const logout = () => {
    localStorage.removeItem("connectx_token");
    setUser(null);
    setUsername("");
    setPassword("");
    resetMessages();
    setMode("login");
  };

  if (user) return <ChatDashboard user={user} onLogout={logout} />;

  return (
    <main className="auth-page">
      <section className="visual-panel">
        <div className="visual-content">
          <a className="brand brand-light" href="/">
            <span className="brand-icon"><MessageCircle size={24} /></span>
            <span>Connect<span className="brand-accent">X</span></span>
          </a>

          <div className="visual-message">
            <div className="visual-pill">
              <span className="online-dot" />
              YOUR SPACE TO CONNECT
            </div>
            <h1>Conversations<br />that bring us<br /><span>closer.</span></h1>
            <p>
              A simpler way to stay connected with the people
              who matter. Just you, your people and meaningful conversations.
            </p>
          </div>

          <div className="visual-footer">
            <ShieldCheck size={18} />
            <span>Private conversations. Secure accounts.</span>
          </div>
        </div>
        <div className="decor-circle circle-one" />
        <div className="decor-circle circle-two" />
      </section>

      <section className="form-panel">
        <div className="form-container">
          <div className="mobile-brand">
            <span className="brand-icon"><MessageCircle size={22} /></span>
            <span>Connect<span className="brand-accent">X</span></span>
          </div>

          <div className="form-heading">
            <p className="eyebrow">
              {mode === "login" ? "WELCOME BACK" : "GET STARTED"}
            </p>
            <h2>
              {mode === "login" ? "Sign in to ConnectX" : "Create your account"}
            </h2>
            <p>
              {mode === "login"
                ? "Enter your details to continue your conversations."
                : "Join ConnectX and start connecting with your people."}
            </p>
          </div>

          <div className="mode-switch">
            <button
              type="button"
              className={mode === "login" ? "mode-active" : ""}
              onClick={() => switchMode("login")}
            >
              Sign in
            </button>
            <button
              type="button"
              className={mode === "register" ? "mode-active" : ""}
              onClick={() => switchMode("register")}
            >
              Create account
            </button>
          </div>

          {error && <div className="message-box error-box">{error}</div>}
          {success && <div className="message-box success-box">{success}</div>}

          <form onSubmit={handleSubmit}>
            {mode === "register" && (
              <div className="field-group">
                <label htmlFor="fullName">Full name</label>
                <div className="input-wrap">
                  <UserRound size={19} />
                  <input
                    id="fullName"
                    type="text"
                    placeholder="Enter your full name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    maxLength={100}
                    autoComplete="name"
                    required
                  />
                </div>
              </div>
            )}

            <div className="field-group">
              <label htmlFor="username">Username</label>
              <div className="input-wrap">
                <AtSign size={19} />
                <input
                  id="username"
                  type="text"
                  placeholder="Enter your username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  maxLength={32}
                  autoComplete="username"
                  required
                />
              </div>
            </div>

            <div className="field-group">
              <label htmlFor="password">Password</label>
              <div className="input-wrap">
                <LockKeyhole size={19} />
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  required
                />
                <button
                  type="button"
                  className="visibility-button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
                </button>
              </div>
            </div>

            {mode === "register" && (
              <div className="field-group">
                <label htmlFor="confirmPassword">Confirm password</label>
                <div className="input-wrap">
                  <LockKeyhole size={19} />
                  <input
                    id="confirmPassword"
                    type={showConfirmPassword ? "text" : "password"}
                    placeholder="Re-enter your password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    autoComplete="new-password"
                    required
                  />
                  <button
                    type="button"
                    className="visibility-button"
                    onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                    aria-label={showConfirmPassword ? "Hide password" : "Show password"}
                  >
                    {showConfirmPassword
                      ? <EyeOff size={19} />
                      : <Eye size={19} />}
                  </button>
                </div>
              </div>
            )}

            <button className="submit-button" type="submit" disabled={loading}>
              <span>
                {loading
                  ? "Please wait..."
                  : mode === "login"
                    ? "Sign in"
                    : "Create account"}
              </span>
              {!loading && <ArrowRight size={19} />}
            </button>
          </form>

          <p className="switch-text">
            {mode === "login" ? "Don't have an account?" : "Already have an account?"}
            <button
              type="button"
              onClick={() => switchMode(mode === "login" ? "register" : "login")}
            >
              {mode === "login" ? "Create account" : "Sign in"}
            </button>
          </p>

          <div className="form-security">
            <ShieldCheck size={16} />
            <span>Your account is protected with secure authentication.</span>
          </div>
        </div>
      </section>
    </main>
  );
}

export default App;


