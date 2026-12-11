import React, { useState } from "react";
import { api, useResource } from "../api";
import { ErrorBox } from "./UI";

export default function AssistantAccount({ onRetry }) {
  const account = useResource("/bot/account");
  const [email, setEmail] = useState(null);
  const [opened, setOpened] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const selected = email ?? account.data?.email ?? "";
  async function setup(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/bot/setup", { email: selected.trim() });
      setOpened(true);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card form-card" onSubmit={setup}>
      <h2>Assistant Google account</h2>
      <label>
        Assistant email
        <input
          type="email"
          required
          maxLength={254}
          autoComplete="off"
          value={selected}
          placeholder="assistant@example.com"
          onChange={(e) => {
            setEmail(e.target.value);
            setOpened(false);
          }}
        />
      </label>
      <p>
        Choose a dedicated Google account that can join this meeting.
        Participants will see its Google display name.
      </p>
      <button disabled={busy || account.loading}>
        {busy ? "Opening sign-in…" : "Connect assistant account"}
      </button>
      {opened && (
        <div role="status">
          <p>
            In the separate Google window, sign in as{" "}
            <strong>{selected}</strong>. When you finish, close that setup
            window.
          </p>
          {onRetry && (
            <button type="button" className="primary" onClick={onRetry}>
              Sign-in complete · Invite assistant
            </button>
          )}
        </div>
      )}
      <ErrorBox text={error || account.error} />
    </form>
  );
}
