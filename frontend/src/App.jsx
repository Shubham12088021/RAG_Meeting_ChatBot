import React, { useEffect, useState } from "react";
import { RedeemRecap } from "./components/MeetingSharing";
import { stopLocalCapture } from "./tabRecording";
import { Link, NavLink, Navigate, Route, Routes } from "react-router-dom";
import {
  LayoutDashboard,
  Video,
  Library,
  MessagesSquare,
  SlidersHorizontal,
  LogOut,
  Menu,
  X,
  AudioLines,
} from "lucide-react";
import { api, session } from "./api";
import { Brand, ErrorBox, Loading, Signal } from "./components/UI";
import { Dashboard, History, Join, Settings } from "./pages/Workspace";
import MeetingPage from "./pages/Meeting";
import ChatPage from "./pages/Chat";

function Auth({ onLogin }) {
  const [register, setRegister] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const values = Object.fromEntries(new FormData(e.currentTarget));
      const res = await api.post(
        "/auth/" + (register ? "register" : "login"),
        values,
      );
      sessionStorage.setItem("minute.token", res.token);
      onLogin(res.user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth">
      <section className="cover">
        <Brand />
        <div className="cover-copy">
          <h1>
            Your meeting,
            <br />
            <em>in notes.</em>
          </h1>
          <p>
            Invite an assistant to take meeting notes. Teammates can catch up
            with a summary and ask questions afterward.
          </p>
        </div>
        <div className="cover-wave">
          <Signal />
        </div>
        <div className="cover-foot">
          <AudioLines size={16} /> Local audio processing
        </div>
      </section>
      <section className="auth-main">
        <form className="auth-form" onSubmit={submit}>
          <h1>{register ? "Create an account" : "Welcome back"}</h1>
          <p>
            {register
              ? "Create an account to join a meeting or open a teammate’s invite."
              : "Sign in to invite your assistant or open a shared recap."}
          </p>
          {register && (
            <label>
              Your name
              <input required name="name" autoComplete="name" maxLength="100" />
            </label>
          )}
          <label>
            Email address
            <input
              required
              type="email"
              name="email"
              autoComplete="email"
              placeholder="you@example.com"
            />
          </label>
          <label>
            Password
            <input
              required
              type="password"
              minLength={register ? 10 : 1}
              name="password"
              autoComplete={register ? "new-password" : "current-password"}
              placeholder={
                register ? "At least 10 characters" : "Enter your password"
              }
            />
          </label>
          <ErrorBox text={error} />
          <button className="primary" disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Sign in"}
          </button>
          <p className="auth-switch">
            {register ? "Already have an account?" : "New to Minute?"}{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                setRegister(!register);
                setError("");
              }}
            >
              {register ? "Sign in" : "Create an account"}
            </button>
          </p>
        </form>
      </section>
    </main>
  );
}
const nav = [
  ["/", "Overview", LayoutDashboard],
  ["/join", "Join meeting", Video],
  ["/history", "Meeting history", Library],
  ["/chat", "AI chatbot", MessagesSquare],
  ["/settings", "Settings", SlidersHorizontal],
];
export default function App() {
  const [user, setUser] = useState(null),
    [loading, setLoading] = useState(!!session()),
    [error, setError] = useState(""),
    [open, setOpen] = useState(false);
  useEffect(() => {
    const logout = () => {
      stopLocalCapture();
      setUser(null);
    };
    window.addEventListener("minute:logout", logout);
    if (session())
      api
        .get("/auth/me")
        .then(setUser)
        .catch((e) => setError(e.message))
        .finally(() => setLoading(false));
    return () => window.removeEventListener("minute:logout", logout);
  }, []);
  if (loading) return <Loading />;
  if (!user)
    return (
      <>
        <ErrorBox text={session() ? error : ""} />
        <Auth onLogin={setUser} />
      </>
    );
  return (
    <div className="shell">
      <aside className={open ? "open" : ""}>
        <Link to="/" className="brand-link">
          <Brand />
        </Link>
        <div className="nav-label">Workspace</div>
        <nav>
          {nav.map(([path, label, Icon]) => (
            <NavLink
              key={path}
              end={path === "/"}
              to={path}
              onClick={() => setOpen(false)}
            >
              <Icon size={19} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="profile">
          <div className="avatar">{user.name.slice(0, 1).toUpperCase()}</div>
          <div>
            <strong>{user.name}</strong>
            <small>Local workspace</small>
          </div>
          <button
            aria-label="Sign out"
            title="Sign out"
            onClick={async () => {
              try {
                await api.post("/auth/logout");
              } finally {
                sessionStorage.removeItem("minute.token");
                stopLocalCapture();
                setUser(null);
              }
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      <div className="stage">
        <div className="topbar">
          <button
            className="mobile"
            aria-label="Toggle navigation"
            onClick={() => setOpen(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
          <span>
            Minute <b>/</b> Meeting workspace
          </span>
          <span className="local">
            <i />
            Local workspace
          </span>
        </div>
        <main className="content">
          <Routes>
            <Route path="/" element={<Dashboard user={user} />} />
            <Route path="/history" element={<History />} />
            <Route path="/invite" element={<RedeemRecap fromLink />} />
            <Route path="/join" element={<Join />} />
            <Route path="/meetings/:id" element={<MeetingPage />} />
            <Route path="/live/:id" element={<MeetingPage live />} />
            <Route path="/chat" element={<ChatPage />} />
            <Route
              path="/settings"
              element={<Settings user={user} setUser={setUser} />}
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
