import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  Radio,
  Square,
  Copy,
  Upload,
  Video,
  FileText,
  MessageSquare,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { meetingProgress } from "../meetingProgress";
import { recordMeetTab } from "../tabRecording";
import { ShareRecap } from "../components/MeetingSharing";
import AssistantAccount from "../components/AssistantAccount";
import { useLiveTranscript } from "../hooks/useLiveTranscript";
import { api, date, time, useResource } from "../api";
import { Heading, ErrorBox, Empty, Loading } from "../components/UI";
const names = {
  summary: "Discussion points",
  decisions: "Decisions",
  action_items: "Action items",
  deadlines: "Deadlines",
  follow_ups: "Follow-up topics",
};
export default function MeetingPage({ live = false }) {
  const { id } = useParams(),
    location = useLocation(),
    navigate = useNavigate();
  const [rev, refresh] = useState(0),
    [err, setErr] = useState(location.state?.error || ""),
    [busy, setBusy] = useState(""),
    [language, setLang] = useState("original"),
    [code, setCode] = useState(""),
    [includeMic, setIncludeMic] = useState(false),
    [meetLinkCopied, setMeetLinkCopied] = useState(false),
    [copied, setCopied] = useState(false);
  const segments = useLiveTranscript(id);
  const { bot, connection } = segments;
  const base = "/meetings/" + id,
    meeting = useResource(base, rev + segments.revision),
    summary = useResource(base + "/summary", rev + segments.revision);
  const m = meeting.data,
    rows = segments.data || [];
  useEffect(() => {
    if (location.hash && segments.data)
      document
        .getElementById(location.hash.slice(1))
        ?.scrollIntoView({ block: "center" });
  }, [location.hash, segments.data, m?.id]);
  async function run(label, fn) {
    setBusy(label);
    setErr("");
    try {
      await fn();
      refresh((n) => n + 1);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy("");
    }
  }
  const pending =
    m &&
    ["recording", "processing", "transcribing", "indexing"].includes(m.status);
  if (!m)
    return (
      <>
        <ErrorBox text={meeting.error} />
        {meeting.loading && <Loading />}
      </>
    );
  const finished = m.status === "complete";
  if (finished && !summary.data && !rows.length) {
    const error = meeting.error || segments.error || summary.error;
    if (error) return <ErrorBox text={error} />;
    if (!segments.loaded || !summary.path) return <Loading />;
  }
  const guide = meetingProgress(
    m,
    bot,
    rows.length > 0,
    !!summary.data,
    connection === "Connected",
  );
  const canPair =
    m.can_manage &&
    m.meeting_url &&
    !pending &&
    !finished &&
    !["opening", "entering", "waiting"].includes(bot?.state);
  const inviteBot = () =>
    run("bot", () => api.post("/bot/join", { meeting_id: id }));
  const pair = () =>
    run("pair", async () => {
      const res = await api.post(base + "/pair");
      const localPort = ["localhost", "127.0.0.1"].includes(window.location.hostname)
        ? window.location.port
        : "";
      setCode(localPort && localPort !== "8000" ? res.code + "." + localPort : res.code);
      setCopied(false);
    });
  const end = () =>
    run("end", async () => {
      await api.post(base + "/end");
      setCode("");
    });
  return (
    <>
      <Heading
        kicker={
          m.can_manage
            ? live
              ? "Meeting session"
              : "Meeting history"
            : "Shared recap"
        }
        title={m.title}
      >
        {date(m.meeting_date)}
        {m.duration > 0 && " · " + time(m.duration) + " of audio saved"}
      </Heading>
      <ErrorBox
        text={err || meeting.error || segments.error || summary.error}
      />
      <section className="card session-guide">
        <div className="guide-stages" aria-label="Meeting progress">
          {["Recording", "Preparing notes", "Recap ready"].map((label, i) => (
            <span
              key={label}
              className={
                guide.stage === i ? "current" : guide.stage > i ? "done" : ""
              }
              aria-current={guide.stage === i ? "step" : undefined}
            >
              {label}
            </span>
          ))}
        </div>
        <div className="guide-body">
          <div role="status">
            <h2>{guide.title}</h2>
            <p>{guide.hint}</p>
          </div>
          <div className="actions">
            {canPair && guide.retryGuest && (
              <button className="primary" disabled={!!busy} onClick={inviteBot}>
                <Video size={16} />
                Invite assistant again
              </button>
            )}
            {rows.length > 0 && (
              <Link className="primary" to={"/chat?meeting=" + id}>
                <MessageSquare size={16} />
                Ask about meeting
              </Link>
            )}
            {finished && m.can_manage && rows.length > 0 && (
              <a className="secondary" href="#share">
                Invite a teammate
              </a>
            )}
            {m.meeting_url && !finished && !pending && (
              <a
                className="secondary"
                target="_blank"
                rel="noreferrer"
                href={m.meeting_url}
              >
                <Video size={16} />
                Open Meet
              </a>
            )}
            {m.can_manage && m.meeting_url && !finished && (
              <button
                onClick={() =>
                  run("copyMeet", async () => {
                    await navigator.clipboard.writeText(m.meeting_url);
                    setMeetLinkCopied(true);
                  })
                }
              >
                <Copy size={16} />
                {meetLinkCopied
                  ? "Meet link copied"
                  : "Copy Meet link for friends"}
              </button>
            )}
            {canPair && (
              <button
                className={
                  guide.retryGuest || guide.accountSetup
                    ? "secondary"
                    : "primary"
                }
                disabled={!!busy}
                onClick={() =>
                  run("tab", () => recordMeetTab(m, includeMic, setErr))
                }
              >
                <Radio size={16} />
                Record Meet tab
              </button>
            )}
            {m.can_manage &&
              !finished &&
              (!pending || m.status === "recording") && (
                <button
                  className={m.status === "recording" ? "primary" : ""}
                  disabled={!!busy}
                  onClick={end}
                >
                  <Square size={15} />
                  End meeting
                </button>
              )}
          </div>
          {canPair && guide.accountSetup && (
            <AssistantAccount onRetry={inviteBot} />
          )}
          {canPair && (
            <div className="capture-help">
              <p>
                Select your Meet tab and enable “Share tab audio” in the
                browser.
              </p>
              {bot?.state === "restricted" && !guide.accountSetup && (
                <p>
                  If Meet requires an account for the assistant,{" "}
                  <Link to="/settings">connect it in Settings</Link>.
                </p>
              )}
              <label className="check">
                <input
                  type="checkbox"
                  checked={includeMic}
                  onChange={(e) => setIncludeMic(e.target.checked)}
                />
                Include my microphone, even when I am muted in Meet.
              </label>
            </div>
          )}
          {m.detail &&
            (m.status === "error" ||
              m.status === "interrupted" ||
              m.detail.includes("pending")) && (
              <p className="notice">{m.detail}</p>
            )}
          {!pending &&
            !finished &&
            !guide.retryGuest &&
            bot?.message &&
            ["restricted", "error", "joined"].includes(bot.state) && (
              <p className="hint">{bot.message}</p>
            )}
          {code && !pending && !finished && (
            <div className="pair">
              <strong>Start recording in Chrome</strong>
              <p>
                Open the Minute extension on your Meet tab, paste the code,
                confirm consent and select Start capture. The code expires in
                three minutes.
              </p>
              <div>
                <code>{code}</code>
                <button
                  onClick={() =>
                    run("copy", async () => {
                      await navigator.clipboard.writeText(code);
                      setCopied(true);
                    })
                  }
                >
                  <Copy size={15} />
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
            </div>
          )}
        </div>
      </section>

      {(finished || summary.data || rows.length > 0) && (
        <>
          {" "}
          <section className="card" id="summary">
            <div className="card-title">
              <h2>Meeting summary</h2>
              {m.can_manage && (
                <button
                  disabled={!rows.length || !!busy || pending}
                  onClick={() =>
                    run("summary", () => api.post(base + "/summarize"))
                  }
                >
                  <RefreshCw size={15} />
                  {busy === "summary"
                    ? "Generating…"
                    : summary.data
                      ? "Regenerate"
                      : "Generate"}
                </button>
              )}
            </div>
            {summary.data ? (
              <div className="summary">
                {Object.entries(names).map(([k, name]) => (
                  <div key={k}>
                    <h3>{name}</h3>
                    {summary.data[k]?.length ? (
                      <ul>
                        {summary.data[k].map((item, i) => (
                          <li key={i}>
                            {item.text}{" "}
                            {item.ids.map((sid) => (
                              <a href={"#segment-" + sid} key={sid}>
                                [
                                {time(
                                  rows.find((r) => r.id === sid)
                                    ?.start_timestamp,
                                )}
                                ]
                              </a>
                            ))}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p>None explicitly identified.</p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <Empty icon={FileText} title="No summary yet">
                The organizer’s workspace prepares the recap from the recorded
                discussion.
              </Empty>
            )}
          </section>
        </>
      )}
      {m.can_manage && finished && rows.length > 0 && (
        <div id="share">
          <ShareRecap meetingId={id} />
        </div>
      )}
      {(rows.length > 0 || m.status === "recording") && (
        <>
          {" "}
          <section className="card">
            <div className="card-title">
              <h2>
                Transcript <small>{rows.length}</small>
              </h2>
              <div className="segmented">
                {["original", "English"].map((v) => (
                  <button
                    key={v}
                    aria-pressed={language === v}
                    onClick={() => setLang(v)}
                  >
                    {v}
                  </button>
                ))}
              </div>
            </div>
            {rows.length ? (
              <div className="transcript">
                {rows.map((r) => (
                  <article
                    key={r.id}
                    id={"segment-" + r.id}
                    aria-current={
                      location.hash === "#segment-" + r.id
                        ? "location"
                        : undefined
                    }
                  >
                    <time>
                      {time(r.start_timestamp)} – {time(r.end_timestamp)}
                    </time>
                    <div>
                      <small>
                        {r.speaker_label} · {r.detected_language.toUpperCase()}
                      </small>
                      <p>
                        {language === "original"
                          ? r.original_text
                          : r.translated_text ||
                            "English translation unavailable."}
                      </p>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <Empty icon={Radio} title="Waiting for transcript">
                Speech will appear here when the first audio segment has been
                transcribed.
              </Empty>
            )}
          </section>
        </>
      )}
      {m.can_manage && (
        <details className="card secondary-tools">
          <summary>More options</summary>
          <div className="control-body">
            <p className="statusline">
              <Radio size={16} /> Live updates · {connection}
            </p>
            {m.meeting_url && !finished && !pending && (
              <div className="actions">
                <button disabled={!!busy} onClick={pair}>
                  Pair capture extension
                </button>
                <button
                  disabled={
                    !!busy ||
                    [
                      "opening",
                      "entering",
                      "joined",
                      "waiting",
                      "recording",
                    ].includes(bot?.state)
                  }
                  onClick={inviteBot}
                >
                  Join with bot
                </button>
              </div>
            )}
            <label className="upload">
              <Upload size={16} /> Add recording
              <input
                disabled={!!busy || pending}
                type="file"
                accept=".wav,.mp3,.ogg,.flac,.m4a,.mp4,.aac,.webm"
                onChange={(e) => {
                  const file = e.target.files[0];
                  if (file)
                    run("upload", async () => {
                      const f = new FormData();
                      f.set("meeting_id", id);
                      f.set("file", file);
                      await api.post("/recordings/upload", f);
                    });
                  e.target.value = "";
                }}
              />
            </label>
            <div className="actions">
              <button
                disabled={!!busy || pending || !rows.length}
                onClick={() => run("index", () => api.post(base + "/index"))}
              >
                {busy === "index" ? "Indexing…" : "Index pending segments"}
              </button>
              <button
                className="danger"
                disabled={!!busy || pending}
                onClick={() => {
                  if (
                    window.confirm(
                      "Permanently delete this meeting, its recordings, and related knowledge?",
                    )
                  )
                    run("delete", async () => {
                      await api.delete(base);
                      navigate("/history");
                    });
                }}
              >
                <Trash2 size={15} />
                Delete meeting
              </button>
            </div>
          </div>
        </details>
      )}
    </>
  );
}
