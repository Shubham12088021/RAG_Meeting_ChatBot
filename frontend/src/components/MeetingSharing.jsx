import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, useResource } from "../api";
import { Ticket } from "lucide-react";
import { ErrorBox } from "./UI";

export function ShareRecap({ meetingId }) {
  const path = "/meetings/" + meetingId + "/shares";
  const [revision, refresh] = useState(0);
  const grants = useResource(path, revision);
  const [invite, setInvite] = useState(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  async function change(fn) {
    setError("");
    setBusy(true);
    try {
      await fn();
      refresh((n) => n + 1);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card">
      <div className="card-title">
        <h2>Share meeting recap</h2>
      </div>
      <div className="control-body">
        <p>Give a teammate access to this meeting’s recap and chat.</p>
        <div>
          <button
            disabled={busy}
            onClick={() =>
              change(async () => {
                setCopied(false);
                setInvite(await api.post(path));
              })
            }
          >
            Create teammate invite
          </button>
        </div>
        {invite && (
          <div>
            <label>
              Teammate invite link
              <input
                readOnly
                value={location.origin + "/invite#" + invite.code}
                onFocus={(e) => e.target.select()}
              />
            </label>
            <button
              onClick={() =>
                change(async () => {
                  await navigator.clipboard.writeText(
                    location.origin + "/invite#" + invite.code,
                  );
                  setCopied(true);
                })
              }
            >
              {copied ? "Link copied" : "Copy invite link"}
            </button>
            <small>
              Your teammate must be able to reach this Minute server. For
              another computer, use your team server address.
            </small>
            <details>
              <summary>Show invite code</summary>
              <label>
                Single-use invite code
                <input
                  readOnly
                  value={invite.code}
                  onFocus={(e) => e.target.select()}
                />
                <small>
                  Send this code privately. Your teammate has 24 hours to redeem
                  it on this Minute server.
                </small>
              </label>
            </details>
          </div>
        )}
        {(grants.data || []).map((g) => (
          <div className="actions" key={g.id}>
            <span>
              {g.reader || (g.expired ? "Expired invite" : "Awaiting teammate")}
            </span>
            <button
              disabled={busy}
              onClick={() =>
                change(async () => {
                  await api.delete(path + "/" + g.id);
                  if (invite?.id === g.id) setInvite(null);
                })
              }
            >
              Revoke access
            </button>
          </div>
        ))}
        <ErrorBox text={error || grants.error} />
      </div>
    </section>
  );
}

export function RedeemRecap({ fromLink = false }) {
  const [code, setCode] = useState(() =>
    fromLink ? window.location.hash.slice(1) : "",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  async function redeem(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const grant = await api.post("/shares/redeem", { code: code.trim() });
      navigate("/meetings/" + grant.meeting_id + "#summary", {
        replace: fromLink,
      });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card form-card recap-choice" onSubmit={redeem}>
      <span className="choice-icon">
        <Ticket size={23} />
      </span>
      <div>
        <h2>Missed a meeting?</h2>
        <p>
          {fromLink
            ? "Open the recap to read the discussion and ask questions."
            : "Enter the organizer’s invite code or open their recap link."}
        </p>
      </div>
      {(!fromLink || !code) && (
        <label>
          Teammate invite code
          <input
            required
            maxLength={100}
            placeholder="Paste your invite code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
      )}
      <button className="primary" disabled={busy || !code.trim()}>
        {busy ? "Opening recap…" : "Open recap"}
      </button>
      <ErrorBox text={error} />
    </form>
  );
}
