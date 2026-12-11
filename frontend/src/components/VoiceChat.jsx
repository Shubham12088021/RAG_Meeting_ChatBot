import { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2 } from "lucide-react";
import { api } from "../api";

export function Dictate({ disabled, onText, onError }) {
  const [state, setState] = useState("idle");
  const active = useRef(null);
  useEffect(
    () => () => {
      const s = active.current;
      active.current = null;
      if (!s) return;
      clearTimeout(s.timer);
      if (s.recorder?.state === "recording") s.recorder.stop();
      s.stream?.getTracks().forEach((t) => t.stop());
      s.abort.abort();
    },
    [],
  );
  async function toggle() {
    if (active.current?.recorder?.state === "recording") {
      active.current.recorder.stop();
      return;
    }
    if (active.current) return;
    const s = { abort: new AbortController() };
    active.current = s;
    setState("starting");
    onError("");
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
        throw Error(
          "Use Chrome or Edge on localhost or HTTPS to enable the microphone.",
        );
      window.speechSynthesis?.cancel();
      s.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (active.current !== s) {
        s.stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const r = (s.recorder = new MediaRecorder(s.stream));
      const chunks = [];
      r.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      r.onstop = async () => {
        clearTimeout(s.timer);
        s.stream.getTracks().forEach((t) => t.stop());
        if (active.current !== s) return;
        setState("transcribing");
        try {
          const form = new FormData();
          form.set(
            "file",
            new Blob(chunks, { type: r.mimeType }),
            "question.audio",
          );
          const { text } = await api.post("/chat/dictate", form, {
            signal: s.abort.signal,
          });
          if (active.current === s) onText(text);
        } catch (err) {
          if (active.current === s) onError(err.message);
        } finally {
          if (active.current === s) {
            active.current = null;
            setState("idle");
          }
        }
      };
      r.start();
      setState("recording");
      s.timer = setTimeout(() => {
        if (r.state === "recording") r.stop();
      }, 30000);
    } catch (err) {
      s.stream?.getTracks().forEach((t) => t.stop());
      if (active.current === s) {
        active.current = null;
        setState("idle");
        onError(err.message);
      }
    }
  }
  return (
    <button
      type="button"
      disabled={disabled || ["starting", "transcribing"].includes(state)}
      onClick={toggle}
    >
      {state === "recording" ? <Square size={16} /> : <Mic size={16} />}
      {
        {
          idle: "Dictate question",
          starting: "Opening microphone…",
          recording: "Finish dictation",
          transcribing: "Transcribing question…",
        }[state]
      }
    </button>
  );
}

export function ReadAnswer({ id, text, onError }) {
  const [playing, setPlaying] = useState(false);
  const audio = useRef(null);
  const request = useRef(null);
  function stopAudio() {
    request.current?.abort();
    request.current = null;
    if (audio.current) {
      audio.current.pause();
      URL.revokeObjectURL(audio.current.src);
      audio.current = null;
    }
  }
  const utterance = useRef(null);
  useEffect(() => {
    window.speechSynthesis?.getVoices();
    return () => {
      stopAudio();
      if (utterance.current) window.speechSynthesis?.cancel();
    };
  }, []);
  async function play() {
    const synth = window.speechSynthesis;
    synth?.cancel();
    if (playing) {
      stopAudio();
      setPlaying(false);
      utterance.current = null;
      return;
    }
    const voices = synth?.getVoices().filter((v) => v.localService) || [];
    const language = /[\u0900-\u097f]/.test(text) ? "hi" : "en";
    const voice = voices.find((v) => v.lang.startsWith(language)) || voices[0];
    if (!voice) {
      const controller = new AbortController();
      request.current = controller;
      setPlaying(true);
      onError("");
      try {
        const blob = await api.get("/chat/" + id + "/audio", {
          responseType: "blob",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        const player = (audio.current = new Audio(URL.createObjectURL(blob)));
        player.onended = () => {
          stopAudio();
          setPlaying(false);
        };
        await player.play();
      } catch {
        if (!controller.signal.aborted) {
          stopAudio();
          setPlaying(false);
          onError(
            "Could not play the answer. Check that a local speech voice is installed.",
          );
        }
      }
      return;
    }
    const u = new SpeechSynthesisUtterance(text);
    u.voice = voice;
    u.lang = voice.lang;
    u.onend = u.onerror = () => {
      if (utterance.current === u) {
        utterance.current = null;
        setPlaying(false);
      }
    };
    utterance.current = u;
    setPlaying(true);
    onError("");
    synth.speak(u);
  }
  return (
    <button type="button" onClick={play}>
      <Volume2 size={15} />
      {playing ? "Stop playback" : "Listen to answer"}
    </button>
  );
}
