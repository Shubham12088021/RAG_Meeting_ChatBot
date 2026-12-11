import { api } from "./api";
import processorUrl from "../../chrome-extension/pcm.js?url&no-inline";

let current = null;

export async function recordMeetTab(meeting, includeMic, onError) {
  if (current) throw Error("Another recording is already running.");
  if (!navigator.mediaDevices?.getDisplayMedia)
    throw Error("Open Minute in Chrome or Edge on localhost or HTTPS.");
  const s = { queue: [], streams: [], sources: [] };
  current = s;
  function stopTracks() {
    for (const stream of s.streams)
      for (const track of stream.getTracks()) track.stop();
  }
  function close() {
    if (s.closed) return;
    s.closed = true;
    stopTracks();
    if (s.node) s.node.port.onmessage = null;
    s.ws?.close();
    s.ctx?.close().catch(() => {});
    if (current === s) current = null;
  }
  function pump() {
    if (s.closed || s.waiting || s.ws?.readyState !== WebSocket.OPEN) return;
    if (s.queue.length) {
      s.waiting = true;
      s.ws.send(s.queue.shift());
    } else if (s.flushed && !s.sentStop) {
      s.sentStop = true;
      s.ws.send("stop");
    }
  }
  function stop() {
    if (s.stopping || s.closed) return;
    s.stopping = true;
    if (s.node) s.node.port.postMessage("flush");
    else close();
    stopTracks();
  }
  s.stop = stop;
  try {
    const display = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: "browser" },
      audio: true,
      selfBrowserSurface: "exclude",
      surfaceSwitching: "exclude",
      systemAudio: "exclude",
    });
    s.streams.push(display);
    if (s.closed) {
      stopTracks();
      throw Error("Recording cancelled.");
    }
    const video = display.getVideoTracks()[0];
    if (
      video?.getSettings().displaySurface !== "browser" ||
      !display.getAudioTracks().length
    )
      throw Error("Select the Meet tab and enable Share tab audio.");
    if (includeMic)
      s.streams.push(
        await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true },
        }),
      );
    if (s.closed) {
      stopTracks();
      throw Error("Recording cancelled.");
    }
    if (video.readyState === "ended") throw Error("Tab sharing has stopped.");
    s.ctx = new AudioContext({ sampleRate: 16000 });
    await s.ctx.audioWorklet.addModule(processorUrl);
    await s.ctx.resume();
    const pair = await api.post("/meetings/" + meeting.id + "/pair");
    if (s.closed) throw Error("Recording cancelled.");
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    s.ws = new WebSocket(
      protocol + "//" + location.host + "/ws/transcribe/" + meeting.id,
    );
    const seconds = await new Promise((resolve, reject) => {
      const timeout = setTimeout(
        () => reject(Error("Could not reach the recording server.")),
        12000,
      );
      s.ws.onopen = () =>
        s.ws.send(
          JSON.stringify({
            role: "capture",
            url: meeting.meeting_url,
            code: pair.code.split(".")[1],
          }),
        );
      s.ws.onmessage = (event) => {
        clearTimeout(timeout);
        resolve(JSON.parse(event.data).seconds);
      };
      s.ws.onclose = (event) => {
        clearTimeout(timeout);
        reject(Error(event.reason || "Could not connect the recording."));
      };
    });
    s.ws.onclose = (event) => {
      if (!s.closed && !s.sentStop)
        onError(
          event.reason ||
            "The connection dropped. Saved transcript segments are available in this meeting.",
        );
      close();
    };
    s.ws.onmessage = (event) => {
      const { type } = JSON.parse(event.data);
      if (type === "ack") {
        s.waiting = false;
        pump();
      }
      if (type === "stop_requested") stop();
      if (type === "stopped") close();
    };
    s.node = new AudioWorkletNode(s.ctx, "minute-capture", {
      processorOptions: { seconds },
    });
    for (const stream of s.streams) {
      const source = s.ctx.createMediaStreamSource(
        new MediaStream(stream.getAudioTracks()),
      );
      source.connect(s.node);
      s.sources.push(source);
    }
    const silent = s.ctx.createGain();
    silent.gain.value = 0;
    s.node.connect(silent).connect(s.ctx.destination);
    s.node.port.onmessage = ({ data }) => {
      if (data === "flushed") s.flushed = true;
      else s.queue.push(data);
      if (!s.stopping && s.queue.length >= 60) {
        onError(
          "Processing fell behind the audio. Minute is saving the buffered recording.",
        );
        stop();
      }
      pump();
    };
    video.onended = stop;
    display.getAudioTracks()[0].onended = stop;
    if (video.readyState === "ended") stop();
  } catch (err) {
    close();
    throw err;
  }
}

export function stopLocalCapture() {
  current?.stop?.();
}
