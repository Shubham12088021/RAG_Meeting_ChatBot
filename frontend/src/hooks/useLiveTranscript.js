import { useEffect, useState } from "react";
import { api, session } from "../api";

const initial = {
  data: [],
  loaded: false,
  error: "",
  bot: null,
  connection: "Connecting",
  revision: 0,
};

export function useLiveTranscript(id) {
  const [feed, setFeed] = useState(initial);
  useEffect(() => {
    let disposed = false;
    let cursor = 0;
    let socket, retry;
    setFeed({ ...initial, id });
    const update = (values) => {
      if (!disposed) setFeed((previous) => ({ ...previous, ...values }));
    };
    function connect() {
      if (disposed) return;
      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(
        scheme + "//" + location.host + "/ws/transcribe/" + id,
      );
      socket.onopen = () => {
        if (!disposed)
          socket.send(JSON.stringify({ token: session(), after_id: cursor }));
      };
      socket.onmessage = (event) => {
        if (disposed) return;
        const state = JSON.parse(event.data);
        const entries = state.entries || [];
        if (entries.length) cursor = entries[entries.length - 1].id;
        setFeed((previous) => ({
          ...previous,
          error: "",
          loaded: true,
          connection: "Connected",
          bot: state.bot,
          revision: previous.revision + 1,
          data: entries.length ? previous.data.concat(entries) : previous.data,
        }));
      };
      socket.onclose = (event) => {
        if (disposed) return;
        if (event.code === 1008) {
          setFeed((previous) => ({
            ...initial,
            id,
            connection: "Access expired",
            revision: previous.revision + 1,
          }));
          return;
        }
        update({ connection: "Reconnecting" });
        retry = setTimeout(connect, 2500);
      };
    }
    api
      .get("/meetings/" + id + "/transcripts")
      .then((rows) => {
        cursor = rows.reduce((last, row) => Math.max(last, row.id), 0);
        update({ data: rows, loaded: true });
      })
      .catch((error) => update({ error: error.message }))
      .finally(connect);
    return () => {
      disposed = true;
      clearTimeout(retry);
      socket?.close();
    };
  }, [id]);
  return feed.id === id ? feed : initial;
}
