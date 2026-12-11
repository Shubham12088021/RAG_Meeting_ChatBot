let active;
function report(s, message, recording) {
  return chrome.runtime.sendMessage({
    to: "worker",
    type: "state",
    tabId: s.tabId,
    message,
    active: recording,
  });
}
function cleanup(s, message) {
  if (s.closed) return;
  s.closed = true;
  s.stream?.getTracks().forEach((track) => track.stop());
  s.ctx?.close();
  s.ws?.close();
  if (active === s) active = null;
  report(s, message, false);
}
function pump(s) {
  if (s.closed || s.waiting || s.ws.readyState !== WebSocket.OPEN) return;
  if (s.queue.length) {
    s.waiting = true;
    s.ws.send(s.queue.shift());
  } else if (s.flushed && !s.sentStop) {
    s.sentStop = true;
    s.ws.send("stop");
  }
}
function stop(s) {
  if (!s || s.stopping) return;
  s.stopping = true;
  if (!s.node) return cleanup(s, "Capture stopped.");
  s.node.port.postMessage("flush");
  s.stream.getTracks().forEach((track) => track.stop());
  report(s, "Stopped capturing. Finishing buffered audio…", true);
}
async function start(msg) {
  if (active) throw Error("Capture is already running.");
  const s = (active = { tabId: msg.tabId, queue: [] });
  try {
    s.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        mandatory: {
          chromeMediaSource: "tab",
          chromeMediaSourceId: msg.streamId,
        },
      },
      video: false,
    });
    const [mid, code, port = "8000"] = msg.code.split(".");
    s.ws = new WebSocket("ws://127.0.0.1:" + port + "/ws/transcribe/" + mid);
    const seconds = await new Promise((resolve, reject) => {
      const timeout = setTimeout(
        () => reject(Error("Local server timed out.")),
        10000,
      );
      s.ws.onopen = () =>
        s.ws.send(JSON.stringify({ role: "capture", code, url: msg.url }));
      s.ws.onerror = () =>
        reject(Error("Could not connect to the local server."));
      s.ws.onclose = (e) => reject(Error(e.reason || "Pairing failed."));
      s.ws.onmessage = (e) => {
        clearTimeout(timeout);
        resolve(JSON.parse(e.data).seconds);
      };
    });
    s.ws.onclose = (e) =>
      cleanup(
        s,
        e.reason || "Server disconnected. Check the saved transcript.",
      );
    s.ws.onerror = () =>
      cleanup(s, "Connection failed. Check the saved transcript.");
    s.ws.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (msg.type === "stop_requested") stop(s);
      if (msg.type === "stopped") cleanup(s, s.failure || "Capture stopped.");
      if (msg.type === "ack") {
        s.waiting = false;
        pump(s);
      }
    };
    s.ctx = new AudioContext({ sampleRate: 16000 });
    await s.ctx.audioWorklet.addModule("pcm.js");
    s.node = new AudioWorkletNode(s.ctx, "minute-capture", {
      processorOptions: { seconds },
    });
    s.source = s.ctx.createMediaStreamSource(s.stream);
    s.source.connect(s.ctx.destination);
    s.source.connect(s.node);
    const silent = s.ctx.createGain();
    silent.gain.value = 0;
    s.node.connect(silent).connect(s.ctx.destination);
    s.node.port.onmessage = (e) => {
      if (e.data === "flushed") s.flushed = true;
      else s.queue.push(e.data);
      if (!s.stopping && s.queue.length >= 6) {
        s.failure =
          "Capture stopped because local processing fell behind. Buffered audio was sent.";
        stop(s);
      }
      pump(s);
    };
    s.stream.getAudioTracks()[0].onended = () => stop(s);
    await s.ctx.resume();
    await report(s, "Recording the selected Meet tab.", true);
  } catch (e) {
    cleanup(s, e.message);
    throw e;
  }
}
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.to !== "offscreen") return;
  if (msg.type === "stop") {
    stop(active);
    reply({ ok: true });
    return;
  }
  start(msg)
    .then(() => reply({ ok: true }))
    .catch((e) => reply({ ok: false, error: e.message }));
  return true;
});
