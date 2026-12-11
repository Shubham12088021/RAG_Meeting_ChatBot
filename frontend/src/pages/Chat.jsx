import React, { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, Plus, Send, MessageSquareText } from "lucide-react";
import { api, time, useResource } from "../api";
import { Heading, Empty, ErrorBox, Loading } from "../components/UI";
import { Dictate, ReadAnswer } from "../components/VoiceChat";
export default function ChatPage() {
  const [params] = useSearchParams(),
    meetings = useResource("/meetings"),
    [rev, refresh] = useState(0),
    history = useResource("/chat", rev);
  const [mid, setMid] = useState(params.get("meeting") || ""),
    [thread, setThread] = useState(""),
    [draft, setDraft] = useState(""),
    [pending, setPending] = useState(""),
    [error, setError] = useState("");
  const end = useRef(null);
  const chats = history.data || [],
    threads = [
      ...new Map(chats.map((c) => [c.thread_id, c])).values(),
    ].reverse();
  const messages = chats.filter((c) => c.thread_id === thread);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages.length, pending]);
  async function ask(text) {
    const question = text.trim();
    if (!question || pending) return;
    setPending(question);
    setError("");
    setDraft("");
    try {
      const c = await api.post("/chat", {
        question,
        meeting_id: mid || null,
        thread_id: thread || null,
      });
      setThread(c.thread_id);
      refresh((r) => r + 1);
    } catch (e) {
      setError(e.message);
      setDraft(question);
    } finally {
      setPending("");
    }
  }
  return (
    <>
      <Heading title="Ask about your meetings">
        Select a meeting and type or dictate a question. Open a timestamp to
        read the discussion behind an answer.
      </Heading>
      <section className="chat-layout">
        <aside className="chat-list">
          <button
            disabled={!!pending}
            onClick={() => {
              setThread("");
              setDraft("");
              setError("");
            }}
          >
            <Plus size={16} />
            New chat
          </button>
          <h3>Conversations</h3>
          {threads.map((t) => (
            <button
              disabled={!!pending}
              className={t.thread_id === thread ? "selected" : ""}
              key={t.thread_id}
              onClick={() => {
                setThread(t.thread_id);
                setMid(t.meeting_id || "");
                setError("");
              }}
            >
              {t.question}
            </button>
          ))}
        </aside>
        <div className="chat-panel">
          <label className="scope">
            <BookOpen size={16} />
            Search in
            <select
              disabled={!!pending}
              value={mid}
              onChange={(e) => setMid(e.target.value)}
            >
              <option value="">All my meetings</option>
              {meetings.data?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                </option>
              ))}
            </select>
          </label>
          <div className="messages">
            {history.loading && !history.data ? (
              <Loading />
            ) : !messages.length && !pending ? (
              <div className="chat-start">
                <Empty
                  icon={MessageSquareText}
                  title="What would you like to know?"
                >
                  {mid
                    ? "Choose a question or ask your own about this meeting."
                    : "Choose a meeting above or search across all your meetings."}
                </Empty>
                {meetings.data?.length > 0 && (
                  <div className="question-choices">
                    {(mid
                      ? [
                          "Summarize this meeting",
                          "What deadline was agreed?",
                          "What are the action items?",
                        ]
                      : [
                          "Summarize the last meeting",
                          "What decisions were made?",
                        ]
                    ).map((q) => (
                      <button key={q} onClick={() => ask(q)}>
                        {q}
                      </button>
                    ))}
                  </div>
                )}
                {!meetings.loading &&
                  !meetings.error &&
                  !meetings.data?.length && (
                    <Link to="/">Join a meeting or redeem an invite</Link>
                  )}
              </div>
            ) : (
              messages.map((c) => (
                <React.Fragment key={c.id}>
                  <p className="bubble me">{c.question}</p>
                  <article className="bubble assistant">
                    <strong>Minute</strong>
                    <p>{c.answer}</p>
                    <ReadAnswer id={c.id} text={c.answer} onError={setError} />
                    {c.sources.map((s) => (
                      <Link
                        key={s.transcript_id}
                        to={
                          "/meetings/" +
                          s.meeting_id +
                          "#segment-" +
                          s.transcript_id
                        }
                      >
                        {s.title} · {time(s.start)}–{time(s.end)}
                      </Link>
                    ))}
                  </article>
                </React.Fragment>
              ))
            )}
            {pending && (
              <>
                <p className="bubble me">{pending}</p>
                <p role="status">Searching meeting transcripts…</p>
              </>
            )}
            <div ref={end} />
          </div>
          <ErrorBox text={error || meetings.error || history.error} />
          <div className="voice-controls">
            <Dictate
              key={mid + ":" + thread}
              disabled={!!pending}
              onText={setDraft}
              onError={setError}
            />
          </div>
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              ask(draft);
            }}
          >
            <input
              aria-label="Question"
              maxLength="1500"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Ask a question…"
            />
            <button
              className="primary"
              aria-label="Send question"
              disabled={!!pending || !draft.trim()}
            >
              <Send size={18} />
            </button>
          </form>
        </div>
      </section>
    </>
  );
}
