// His chatter: a little synthesized syllable for each letter. Everything is made here from oscillators;
// there are no recorded samples. A character pack can give its own voice in manifest.json.
export interface Voice { pitch: number; speed: number; wave: OscillatorType }

const DEFAULT_VOICE: Voice = { pitch: 330, speed: 1, wave: "sawtooth" };
const MANIFESTS = import.meta.glob("../../../assets/characters/*/manifest.json", { eager: true, import: "default" }) as Record<string, { voice?: Partial<Voice> }>;
export const voiceOf = (character: string): Voice =>
  ({ ...DEFAULT_VOICE, ...MANIFESTS[`../../../assets/characters/${character}/manifest.json`]?.voice });

const VOWELS: Record<string, [number, number]> = { a: [820, 1250], e: [520, 1900], i: [340, 2300], o: [520, 950], u: [360, 760], y: [340, 2100] };
const MOODS: Record<string, [number, number]> = { excited: [1.18, 1.2], happy: [1.08, 1.05], proud: [1.1, 1], sleepy: [0.8, 0.72], thoughtful: [0.94, 0.88], curious: [1.05, 1], sad: [0.82, 0.72], angry: [0.9, 1.3] };
const LONGEST = 3.2; // seconds: long replies are spoken faster, never for longer

/** When each character is said, and schedules the sound for it on `audio` if given. Returns times in seconds. */
export function say(text: string, voice: Voice, mood: string, volume: number, audio?: BaseAudioContext): number[] {
  const [lift, pace] = MOODS[mood] ?? [1, 1];
  const weight = (c: string) => (/[.!?]/.test(c) ? 4 : /[,;:]/.test(c) ? 2.5 : c === " " ? 0.8 : 1);
  const total = [...text].reduce((sum, c) => sum + weight(c), 0);
  const step = Math.min(0.062 / (voice.speed * pace), LONGEST / Math.max(total, 1));
  const asking = text.trimEnd().endsWith("?");
  let master: GainNode | undefined;
  if (audio && volume > 0) {
    master = audio.createGain();
    master.gain.value = (volume / 100) * 0.5;
    master.connect(audio.destination);
  }
  let at = 0, last = -1;
  const times: number[] = [];
  [...text].forEach((raw, index) => {
    times.push(at);
    const letter = raw.toLowerCase();
    // When speaking fast, skip syllables rather than let them smear together.
    if (master && audio && /[a-z0-9]/.test(letter) && at - last >= 0.045) {
      last = at;
      const code = letter.charCodeAt(0);
      const vowel = VOWELS[letter];
      const rising = asking && index > text.length - 8 ? 1 + (index - (text.length - 8)) * 0.05 : 1;
      const pitch = voice.pitch * lift * rising * 2 ** ((((code * 7) % 9) - 4) / 12) * (raw !== letter ? 1.06 : 1);
      const start = audio.currentTime + 0.02 + at, length = vowel ? 0.07 : 0.045;
      const tone = audio.createOscillator(), envelope = audio.createGain();
      tone.type = voice.wave;
      tone.frequency.setValueAtTime(pitch, start);
      tone.frequency.linearRampToValueAtTime(pitch * 1.07, start + length);
      envelope.gain.setValueAtTime(0, start);
      envelope.gain.linearRampToValueAtTime(vowel ? 1 : 0.7, start + 0.008);
      envelope.gain.exponentialRampToValueAtTime(0.001, start + length);
      for (const frequency of vowel ?? [600 + (code % 7) * 130, 1700 + (code % 5) * 200]) {
        const formant = audio.createBiquadFilter();
        formant.type = "bandpass";
        formant.frequency.value = frequency;
        formant.Q.value = 5;
        tone.connect(formant).connect(envelope);
      }
      envelope.connect(master);
      tone.start(start);
      tone.stop(start + length + 0.02);
    }
    at += step * weight(raw);
  });
  return times;
}

// Browsers only allow sound after a click or key press, so the audio context is made then and not before.
let context: AudioContext | null = null;
let quiet = false;
for (const event of ["pointerdown", "keydown"]) {
  addEventListener(event, () => {
    context ??= new AudioContext();
    if (context.state === "suspended") void context.resume();
  }, { capture: true, passive: true });
}
/** Hush while the microphone is open, so he does not talk over you. */
export const hush = (on: boolean) => { quiet = on; };
export const hushed = () => quiet;
/** The one audio context, once the browser lets it run. */
export const audioContext = () => (context?.state === "running" ? context : null);

/** Speak `text`, calling `reveal` with how many characters have been said. Returns a way to stop. */
export function speak(text: string, voice: Voice, mood: string, volume: number, reveal: (shown: number) => void): () => void {
  const audible = !quiet && context?.state === "running" ? context : undefined;
  const times = say(text, voice, mood, volume, audible);
  const started = performance.now();
  const tick = setInterval(() => {
    const now = (performance.now() - started) / 1000;
    const shown = times.filter((t) => t <= now).length;
    reveal(shown);
    if (shown >= times.length) clearInterval(tick);
  }, 30);
  return () => { clearInterval(tick); reveal(text.length); };
}
