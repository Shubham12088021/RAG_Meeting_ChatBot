import React from "react";
import {
  AudioLines,
  CircleAlert,
  FolderOpen,
  LoaderCircle,
} from "lucide-react";
export function Brand() {
  return (
    <div className="brand">
      <i>
        <AudioLines size={24} />
      </i>
      Minute<span>.</span>
    </div>
  );
}
export function Signal() {
  return (
    <div className="signal" aria-hidden="true">
      {Array.from({ length: 66 }, (_, i) => (
        <b
          key={i}
          style={{
            height:
              7 +
              84 *
                Math.abs(Math.sin(i * 0.73) * Math.cos(i * 0.071)) *
                Math.sin(((i + 1) * Math.PI) / 68) +
              "%",
          }}
        />
      ))}
    </div>
  );
}
export function Heading({ kicker, title, children, action }) {
  return (
    <header className="heading">
      <div>
        {kicker && <div className="eyebrow">{kicker}</div>}
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      {action}
    </header>
  );
}
export function Empty({ title, children, icon: Icon = FolderOpen }) {
  return (
    <div className="empty">
      <span>
        <Icon size={24} />
      </span>
      <strong>{title}</strong>
      <p>{children}</p>
    </div>
  );
}
export function ErrorBox({ text }) {
  return text ? (
    <div role="alert" className="error">
      <CircleAlert size={17} />
      {text}
    </div>
  ) : null;
}
export function Loading() {
  return (
    <p className="loading">
      <LoaderCircle size={17} className="spin" /> Loading…
    </p>
  );
}
export function Status({ value }) {
  return (
    <span className={"badge " + value}>
      {value === "ready" ? "Awaiting recording" : value?.replaceAll("_", " ")}
    </span>
  );
}
