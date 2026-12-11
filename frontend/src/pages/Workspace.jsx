import React, { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  Video,
  AudioLines,
  FileText,
  Plus,
  CalendarDays,
  Search,
  MessageSquareText,
  Upload,
  Radio,
  Check,
} from "lucide-react";
import { RedeemRecap } from "../components/MeetingSharing";
import AssistantAccount from "../components/AssistantAccount";
import { api, date, useResource } from "../api";
import {
  Heading,
  Empty,
  Loading,
  ErrorBox,
  Signal,
  Status,
} from "../components/UI";
function Rows({ rows }) {
  if (!rows.length)
    return (
      <Empty title="No meetings found">
        Invite the assistant to a Meet or upload a recording.
      </Empty>
    );
  return (
    <div className="rows">
      {rows.map((m) => (
        <Link key={m.id} to={"/meetings/" + m.id}>
          <i className="tile-icon">
            <AudioLines size={20} />
          </i>
          <div>
            <strong>{m.title}</strong>
            <small>
              {date(m.meeting_date)} ·{" "}
              {m.transcript_count
                ? `Transcript segments: ${m.transcript_count}`
                : "No transcript saved yet"}
              {m.can_manage === false && " · Shared with you"}
            </small>
          </div>
          <Status value={m.recap_pending ? "recap_pending" : m.status} />
        </Link>
      ))}
    </div>
  );
}
export function Dashboard({ user }) {
  const list = useResource("/meetings"),
    summaries = useResource("/summaries"),
    rows = list.data || [];
  return (
    <>
      <Heading
        title="Your meetings"
        kicker={"Hello, " + user.name.split(" ")[0]}
      />
      <div className="home-choices">
        <section className="hero join-choice">
          <span className="choice-icon">
            <Video size={23} />
          </span>
          <h2>Bring the assistant to your meeting</h2>
          <p>
            Paste your Meet link to invite the assistant and capture the
            discussion.
          </p>
          <Link className="hero-button" to="/join">
            <Video size={17} />
            Join Meet with AI
          </Link>
          <Signal />
        </section>
        <RedeemRecap />
      </div>
      <div className="workspace-tools">
        <Link to="/join?mode=upload">
          <Upload size={17} />
          Upload a recording
        </Link>
        <Link to="/chat">
          <MessageSquareText size={17} />
          Ask about past meetings
        </Link>
      </div>
      {list.data && rows.length > 0 && (
        <p className="counts">
          {rows.length} meetings · {rows.filter((r) => r.recorded).length}{" "}
          recorded · {rows.filter((r) => r.transcript_count).length} transcribed
        </p>
      )}
      <div className="dashboard-grid">
        <section className="card">
          <div className="card-title">
            <h2>Recent meetings</h2>
            <Link to="/history">View all</Link>
          </div>
          <ErrorBox text={list.error} />
          {list.loading ? <Loading /> : <Rows rows={rows.slice(0, 5)} />}
        </section>
        <section className="card">
          <div className="card-title">
            <h2>Recent summaries</h2>
            <FileText size={18} />
          </div>
          <ErrorBox text={summaries.error} />
          {summaries.loading ? (
            <Loading />
          ) : summaries.data?.length ? (
            summaries.data.map((s) => (
              <Link
                className="summary-link"
                to={"/meetings/" + s.meeting_id + "#summary"}
                key={s.meeting_id}
              >
                <strong>{s.title}</strong>
                <p>{s.summary[0]?.text || "Open summary"}</p>
              </Link>
            ))
          ) : (
            <Empty icon={FileText} title="No summaries yet">
              Your recap will appear here after the meeting is processed.
            </Empty>
          )}
        </section>
      </div>
    </>
  );
}
export function History() {
  const list = useResource("/meetings"),
    [q, setQ] = useState(""),
    [day, setDay] = useState("");
  const rows = (list.data || []).filter(
    (m) =>
      m.title.toLowerCase().includes(q.toLowerCase()) &&
      (!day || m.meeting_date.startsWith(day)),
  );
  return (
    <>
      <Heading
        kicker="Workspace / Archive"
        title="Meeting history"
        action={
          <Link className="primary" to="/join">
            <Plus size={16} />
            New meeting
          </Link>
        }
      >
        Find a meeting by name or date to open its recap.
      </Heading>
      <section className="card">
        <div className="filters">
          <label>
            <Search size={16} />
            Search meetings
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Meeting title"
            />
          </label>
          <label>
            <CalendarDays size={16} />
            Date (UTC)
            <input
              type="date"
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
        </div>
        <ErrorBox text={list.error} />
        {list.loading ? <Loading /> : <Rows rows={rows} />}
      </section>
      <RedeemRecap />
    </>
  );
}
export function Join() {
  const [params, setParams] = useSearchParams();
  const requested = params.get("mode");
  const mode = ["capture", "upload"].includes(requested) ? requested : "bot";
  const setMode = (value) => setParams(value === "bot" ? {} : { mode: value });
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  async function submit(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const meetTab =
      mode === "bot" && f.has("openMeet")
        ? window.open("about:blank", "_blank")
        : null;
    if (meetTab) meetTab.opener = null;
    setError("");
    setBusy(true);
    try {
      const m = await api.post("/meetings", {
        title:
          f.get("title")?.trim() ||
          "Meet " +
            new URL(f.get("url")).pathname.split("/").filter(Boolean).pop(),
        meeting_date: f.get("when")
          ? new Date(f.get("when")).toISOString()
          : null,
        meeting_url: mode === "upload" ? "" : f.get("url")?.trim(),
        consent: f.get("consent") === "on",
        auto_join: mode === "bot",
      });
      try {
        if (meetTab) meetTab.location.replace(m.meeting_url);
        if (mode === "upload") {
          const body = new FormData();
          body.set("meeting_id", m.id);
          body.set("file", f.get("file"));
          await api.post("/recordings/upload", body);
        }
        navigate("/live/" + m.id);
      } catch (err) {
        navigate("/live/" + m.id, { state: { error: err.message } });
      }
    } catch (err) {
      meetTab?.close();
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading
        title={
          mode === "bot"
            ? "Invite the assistant to Google Meet"
            : mode === "upload"
              ? "Upload a recording"
              : "Record a Meet tab"
        }
      />
      <div className="join-layout">
        <form className="card form-card" onSubmit={submit}>
          <h2>{mode === "upload" ? "Recording details" : "Meeting details"}</h2>
          {mode !== "bot" && (
            <label>
              Meeting title
              <input
                required
                maxLength="180"
                name="title"
                placeholder="Friday team meeting"
              />
            </label>
          )}
          {mode === "upload" && (
            <label>
              Meeting date and time (optional)
              <input type="datetime-local" name="when" />
            </label>
          )}
          {mode !== "upload" ? (
            <label>
              Google Meet URL
              <input
                type="url"
                required
                name="url"
                placeholder="https://meet.google.com/abc-defg-hij"
              />
            </label>
          ) : (
            <label>
              Recording
              <input
                type="file"
                required
                name="file"
                accept=".wav,.webm,.mp3,.m4a,.ogg,.mp4,.flac,.aac"
              />
            </label>
          )}
          <label className="check">
            <input type="checkbox" required name="consent" />
            Everyone has agreed to recording and transcription.
          </label>
          {mode === "bot" && (
            <label className="check">
              <input type="checkbox" name="openMeet" />
              Also open Meet for me
            </label>
          )}
          <ErrorBox text={error} />
          <button className="primary" disabled={busy}>
            {busy
              ? "Creating session…"
              : mode === "upload"
                ? "Upload and transcribe"
                : mode === "bot"
                  ? "Invite assistant"
                  : "Create capture session"}
          </button>
        </form>
        <aside className="join-guide">
          <h2>How it works</h2>
          <ol>
            {(mode === "bot"
              ? [
                  [
                    "Share the same Meet link",
                    "Send friends your usual Meet link. Minute uses it to join as a separate participant.",
                  ],
                  [
                    "Admit the assistant",
                    "When Meet asks, admit the assistant from your host window. Check for “Recording in progress” before starting the discussion.",
                  ],
                  [
                    "Open your recap",
                    "After the call, review decisions and deadlines, ask a question, or share the recap.",
                  ],
                ]
              : mode === "upload"
                ? [
                    [
                      "Choose an audio file",
                      "Upload your meeting recording in WAV, MP3, or another supported format.",
                    ],
                    [
                      "Transcribe locally",
                      "Minute processes the recording on your computer. Longer files take more time.",
                    ],
                    [
                      "Read the summary",
                      "Review decisions and ask questions about the recording.",
                    ],
                  ]
                : [
                    ["Join your meeting", "Open your meeting in Chrome."],
                    [
                      "Choose your Meet tab",
                      "Select Record Meet tab and enable tab audio in the browser picker.",
                    ],
                    [
                      "Follow the transcript",
                      "Read the transcript as people speak. Choose End meeting to generate the recap.",
                    ],
                  ]
            ).map(([title, body]) => (
              <li key={title}>
                <strong>{title}</strong>
                <p>{body}</p>
              </li>
            ))}
          </ol>
          {mode === "bot" && (
            <details className="secondary-tools">
              <summary>Set up an assistant account</summary>
              <AssistantAccount />
            </details>
          )}
          <div className="switch-mode">
            <h3>Other options</h3>
            {[
              ["bot", Video, "Join with AI"],
              ["upload", Upload, "Upload audio"],
              ["capture", Radio, "Browser capture"],
            ]
              .filter(([key]) => key !== mode)
              .map(([key, Icon, label]) => (
                <button
                  key={key}
                  type="button"
                  disabled={busy}
                  onClick={() => setMode(key)}
                >
                  <Icon size={16} />
                  {label}
                </button>
              ))}
          </div>
        </aside>
      </div>
    </>
  );
}
export function Settings({ user, setUser }) {
  const [prefs, setPrefs] = useState(user.preferences),
    [msg, setMsg] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const change = (k, v) => {
    setPrefs({ ...prefs, [k]: v });
    setMsg("");
  };
  return (
    <>
      <Heading kicker="Workspace / Preferences" title="Settings">
        Configure local inference, capture latency, and audio retention.
      </Heading>
      <AssistantAccount />
      <form
        className="card form-card"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            setUser(await api.put("/settings", prefs));
            setMsg("Preferences saved.");
          } catch (e) {
            setError(e.message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <h2>Local processing</h2>
        <label>
          Whisper model
          <select
            value={prefs.whisper}
            onChange={(e) => change("whisper", e.target.value)}
          >
            <option>tiny</option>
            <option>base</option>
          </select>
        </label>
        <label>
          Installed Ollama model
          <input
            required
            list="local-models"
            value={prefs.model}
            onChange={(e) => change("model", e.target.value)}
          />
        </label>
        <datalist id="local-models">
          <option value="llama3.2:3b" />
          <option value="qwen2.5:1.5b" />
        </datalist>
        <label>
          Live chunk length (seconds)
          <input
            type="number"
            min="4"
            max="20"
            value={prefs.chunk_seconds}
            onChange={(e) => change("chunk_seconds", Number(e.target.value))}
          />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={prefs.translate}
            onChange={(e) => change("translate", e.target.checked)}
          />
          Translate non-English speech into English
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={prefs.retain_audio}
            onChange={(e) => change("retain_audio", e.target.checked)}
          />
          Keep source audio in local meeting storage
        </label>
        <ErrorBox text={error} />
        <button className="primary" disabled={busy}>
          <Check size={16} />
          Save preferences
        </button>
        <span role="status">{msg}</span>
      </form>
    </>
  );
}
