// Hold to talk, or tap to start and tap again to finish. The words land in the message box to check.
import { useEffect, useRef, useState } from "react";
import { hush } from "../babble";
import { transcribe } from "../api";

const RATE = 16000;
const LIMIT_SEC = 60;

/** Whatever the browser recorded, as 16 kHz mono WAV. */
async function toWav(recording: Blob): Promise<{ wav: Blob; seconds: number }> {
  const decoder = new AudioContext();
  const sound = await decoder.decodeAudioData(await recording.arrayBuffer()).finally(() => void decoder.close());
  const length = Math.min(Math.ceil(sound.duration * RATE), LIMIT_SEC * RATE);
  const offline = new OfflineAudioContext(1, Math.max(length, 1), RATE);
  const source = offline.createBufferSource();
  source.buffer = sound;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, value: string) => [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + samples.length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true); view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
  return { wav: new Blob([view], { type: "audio/wav" }), seconds: sound.duration };
}

export function Mic({ name, onText, onProblem }: { name: string; onText(text: string): void; onProblem(message: string): void }) {
  const [state, setState] = useState<"idle" | "recording" | "working">("idle");
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const pressedAt = useRef(0);
  const wanted = useRef(false); // false if let go while the browser was still asking permission

  useEffect(() => {
    if (state !== "recording") return;
    setSeconds(0);
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    const limit = setTimeout(() => stop(), LIMIT_SEC * 1000);
    return () => { clearInterval(timer); clearTimeout(limit); };
  }, [state]);
  useEffect(() => () => stop(), []);

  function stop() {
    wanted.current = false;
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  async function start() {
    wanted.current = true;
    onProblem("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const release = () => stream.getTracks().forEach((t) => t.stop());
      const chunks: Blob[] = [];
      const next = new MediaRecorder(stream);
      next.ondataavailable = (e) => chunks.push(e.data);
      next.onstop = async () => {
        release(); // the browser's microphone light goes out
        hush(false);
        setState("working");
        try {
          const { wav, seconds: length } = await toWav(new Blob(chunks, { type: next.mimeType }));
          if (length >= 0.4) {
            const { text } = await transcribe(wav);
            if (text) onText(text);
            else onProblem("I didn't catch that. Try again?");
          }
        } catch (error) {
          onProblem(`Voice didn't work: ${(error as Error).message}`);
        }
        setState("idle");
      };
      recorder.current = next;
      hush(true);
      next.start();
      setState("recording");
    } catch {
      onProblem("The microphone is not available. Check this page is allowed to use it.");
    }
  }

  const press = () => {
    if (state === "recording") return stop();
    if (state === "idle") { pressedAt.current = Date.now(); void start(); }
  };
  const release = () => {
    // A long press is hold-to-talk; a quick tap leaves it listening until the next tap.
    if (pressedAt.current && Date.now() - pressedAt.current > 500) stop();
    pressedAt.current = 0;
  };

  return (
    <button type="button" className={`mic ${state}`} aria-pressed={state === "recording"} disabled={state === "working"}
      aria-label={state === "recording" ? "Finish talking" : `Talk to ${name}`}
      onPointerDown={(e) => { if (e.button === 0) { e.currentTarget.setPointerCapture(e.pointerId); press(); } }}
      onPointerUp={release} onPointerCancel={release} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); press(); pressedAt.current = 0; } }}>
      {state === "recording" ? `● ${seconds}s` : state === "working" ? "…" : "🎤"}
    </button>
  );
}
