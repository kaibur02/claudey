// The sounds of the house: background music and the noises he makes while busy. Everything is made here
// from oscillators and noise, apart from song files the owner adds. See docs/sound-and-music.md.
import { audioContext, hushed } from "./babble";
import type { CreaturePose } from "./api";

export interface Score {
  id: string; name: string; bpm: number; beatsPerChord: number; chords: string[][]; scale: string[];
  melodyChance: number; pad: OscillatorType; lead: OscillatorType; rain: number;
}
export type Track = Score | { id: string; name: string; file: string };
export interface Playlist { tracks: Track[]; folder: string; problems: string[] }

/** How often and how loud his noises are. Safe to tweak. */
export const NOISES = {
  step: { gap: 0.31, level: 0.55 },
  brush: { gap: [0.45, 1.5], level: 0.3 },
  key: { gap: [0.07, 0.17], pause: [0.5, 1.8], burst: [4, 14], level: 0.22 },
} as const;

const SEMITONES: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
export function frequency(note: string): number {
  const [, letter, accidental, octave] = /^([A-G])([#b]?)(\d)$/.exec(note)!;
  const midi = 12 * (Number(octave) + 1) + SEMITONES[letter] + (accidental === "#" ? 1 : accidental === "b" ? -1 : 0);
  return 440 * 2 ** ((midi - 69) / 12);
}

const between = ([low, high]: readonly [number, number]) => low + Math.random() * (high - low);

const noises = new WeakMap<BaseAudioContext, AudioBuffer>();
function noise(audio: BaseAudioContext): AudioBufferSourceNode {
  let buffer = noises.get(audio);
  if (!buffer) {
    buffer = audio.createBuffer(1, audio.sampleRate * 2, audio.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
    noises.set(audio, buffer);
  }
  const source = audio.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  return source;
}

/** One soft-edged sound: `source` through an optional filter, rising to `peak` and dying away. */
function pluck(audio: BaseAudioContext, out: AudioNode, source: AudioScheduledSourceNode, at: number,
               rise: number, length: number, peak: number, filter?: [BiquadFilterType, number, number?]) {
  const gain = audio.createGain();
  gain.gain.setValueAtTime(0, at);
  gain.gain.linearRampToValueAtTime(peak, at + rise);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
  if (filter) {
    const node = audio.createBiquadFilter();
    node.type = filter[0];
    node.frequency.setValueAtTime(filter[1], at);
    if (filter[2]) node.frequency.linearRampToValueAtTime(filter[2], at + length);
    source.connect(node).connect(gain);
  } else source.connect(gain);
  gain.connect(out);
  source.start(at);
  source.stop(at + length + 0.02);
}

function tone(audio: BaseAudioContext, type: OscillatorType, hertz: number): OscillatorNode {
  const oscillator = audio.createOscillator();
  oscillator.type = type;
  oscillator.frequency.value = hertz;
  return oscillator;
}

export const noiseOf = {
  step(audio: BaseAudioContext, out: AudioNode, at: number) {
    const thud = tone(audio, "sine", 150 + Math.random() * 30);
    thud.frequency.exponentialRampToValueAtTime(70, at + 0.09);
    pluck(audio, out, thud, at, 0.004, 0.11, NOISES.step.level);
    pluck(audio, out, noise(audio), at, 0.003, 0.05, NOISES.step.level * 0.25, ["lowpass", 900]);
  },
  brush(audio: BaseAudioContext, out: AudioNode, at: number) {
    const length = 0.22 + Math.random() * 0.35;
    const from = 1200 + Math.random() * 1800;
    pluck(audio, out, noise(audio), at, length * 0.4, length, NOISES.brush.level,
      ["bandpass", from, from * (Math.random() < 0.5 ? 0.6 : 1.7)]);
  },
  key(audio: BaseAudioContext, out: AudioNode, at: number) {
    pluck(audio, out, noise(audio), at, 0.001, 0.025, NOISES.key.level * (0.7 + Math.random() * 0.6),
      ["highpass", 1800 + Math.random() * 1600]);
    pluck(audio, out, tone(audio, "triangle", 210 + Math.random() * 90), at, 0.002, 0.03, NOISES.key.level * 0.4);
  },
};

/** Writes the score's next chord (and any melody over it) from `at`; returns how long it lasts. */
export function playChord(audio: BaseAudioContext, out: AudioNode, score: Score, index: number, at: number): number {
  const beat = 60 / score.bpm;
  const length = beat * score.beatsPerChord;
  const soften: [BiquadFilterType, number] = ["lowpass", 1400];
  score.chords[index % score.chords.length].forEach((note, voice) => {
    const level = voice === 0 ? 0.16 : 0.09;
    pluck(audio, out, tone(audio, voice === 0 ? "sine" : score.pad, frequency(note)), at + voice * 0.06,
      length * 0.3, length * 1.25, level, soften);
  });
  for (let n = 0; n < score.beatsPerChord; n++) {
    if (Math.random() >= score.melodyChance) continue;
    const note = score.scale[Math.floor(Math.random() * score.scale.length)];
    pluck(audio, out, tone(audio, score.lead, frequency(note)), at + n * beat, 0.02, beat * 2.2, 0.08, ["lowpass", 3000]);
  }
  return length;
}

const level = (volume: number) => (volume / 100) ** 1.5; // finer control at the quiet end
const SCORE_LIFT = 2; // played scores are much quieter than recorded songs

class Player {
  private gain: GainNode;
  private element?: HTMLAudioElement;
  private rain?: AudioBufferSourceNode;
  private next = 0;
  private chord = 0;

  constructor(private audio: AudioContext, readonly track: Track) {
    this.gain = audio.createGain();
    this.gain.gain.value = 0;
    this.gain.connect(audio.destination);
    if ("file" in track) {
      this.element = new Audio(`/v1/music/files/${encodeURIComponent(track.file)}`);
      this.element.loop = true;
      audio.createMediaElementSource(this.element).connect(this.gain);
      void this.element.play().catch((error) => console.warn(`cannot play ${track.file}`, error));
    } else if (track.rain > 0) {
      this.rain = noise(audio);
      const soft = audio.createBiquadFilter(), quiet = audio.createGain();
      soft.type = "lowpass";
      soft.frequency.value = 1100;
      quiet.gain.value = track.rain * 0.12;
      this.rain.connect(soft).connect(quiet).connect(this.gain);
      this.rain.start();
    }
  }

  update(volume: number) {
    this.gain.gain.setTargetAtTime(level(volume) * ("file" in this.track ? 1 : SCORE_LIFT), this.audio.currentTime, 0.4);
    if ("file" in this.track) return;
    this.next = Math.max(this.next, this.audio.currentTime + 0.05);
    while (this.next < this.audio.currentTime + 1) {
      this.next += playChord(this.audio, this.gain, this.track, this.chord++, this.next);
    }
  }

  stop() {
    this.gain.gain.setTargetAtTime(0, this.audio.currentTime, 0.15);
    setTimeout(() => { this.element?.pause(); this.rain?.stop(); this.gain.disconnect(); }, 700);
  }
}

export interface HouseSound {
  pose: CreaturePose | null;
  awake: boolean;
  sounds: boolean;
  volume: number;
  track: Track | null; // null when the music is off
  musicVolume: number;
}

let player: Player | null = null;
let effects: GainNode | null = null;
let nextNoise = 0;
let keysLeft = 0;

/** Brings what is heard into line with the room. Call often; it only changes what needs changing. */
export function soundTick(room: HouseSound) {
  const audio = audioContext();
  const silent = !audio || document.hidden || hushed(); // not allowed yet, out of sight, or you are talking
  const track = silent ? null : room.track;
  if (player && JSON.stringify(player.track) !== JSON.stringify(track)) { player.stop(); player = null; }
  if (track) player ??= new Player(audio!, track);
  player?.update(room.musicVolume);

  const pose = room.pose;
  const busy = !pose || !room.awake ? null
    : pose.activity === "walk" ? "step"
    : pose.activity === "work" && pose.station === "easel" ? "brush"
    : pose.activity === "sit" && pose.station === "desk" ? "key" : null;
  if (silent || !room.sounds || !room.volume || !busy) { nextNoise = 0; return; }
  if (!effects) {
    effects = audio.createGain();
    effects.connect(audio.destination);
  }
  effects.gain.value = level(room.volume);
  nextNoise ||= audio.currentTime + 0.05;
  while (nextNoise < audio.currentTime + 0.15) {
    noiseOf[busy](audio, effects, Math.max(nextNoise, audio.currentTime));
    if (busy === "step") nextNoise += NOISES.step.gap;
    else if (busy === "brush") nextNoise += between(NOISES.brush.gap);
    else if (keysLeft-- > 0) nextNoise += between(NOISES.key.gap);
    else { keysLeft = Math.round(between(NOISES.key.burst)); nextNoise += between(NOISES.key.pause); }
  }
}
