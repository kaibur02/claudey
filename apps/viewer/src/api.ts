import type { Artifact, CreaturePose, Event, Message, Settings } from "../../../packages/contracts/types";

export type { Artifact, CreaturePose, Message, Settings };
export type WorldEvent = Event;

export interface Project {
  id: string; tool: "paint" | "notebook"; subject: string; title: string; status: string;
  cursor: number; steps: number; artifactId: string | null;
}
export interface RoomMap {
  version: string;
  areas: { id: string; rect: [number, number, number, number]; ground: string; walls?: string[]; wallColor?: string; floorColor?: string }[];
  props: { id?: string; kind: string; at: [number, number]; turn?: number; spot?: string; size?: number; file?: string; color?: string; item?: Item }[];
}
export interface Item {
  name: string; mount: "floor" | "wall";
  parts: { shape: string; size: [number, number, number]; at: [number, number, number]; color: string; turn?: number; glow?: boolean }[];
}
export interface Arrangement {
  id: string; title: string; changes: string[]; status: "proposed" | "saved" | "archived"; broken: boolean;
  createdAt: string | null; current: boolean; room: RoomMap;
}
export interface Snapshot {
  room: RoomMap;
  requests: { id: string; tool: string; label: string; status: string }[];
  epoch: string; seq: number; creature: { id: string; name: string }; pose: CreaturePose;
  mode: "running" | "paused" | "stopped"; observed: boolean; status: string; energy: number;
  project: Project | null; wallArt: string | null; easelArt: string | null; easelRevision: number;
  wallRevision: number; lastSavedAt: string; degraded: string | null; unread: number;
}
export interface GalleryItem extends Artifact { inProgress: boolean }
export interface Provider {
  id: string; label: string; provider: string; roles: string[]; billing: string; available: boolean;
  reason: string | null; allowance: { status: string };
}
export interface SettingsDoc {
  revision: number; settings: Settings; providers: Provider[]; etag: string;
  chat: { route: string; blocked: string | null };
  making: { route: string; blocked: string | null };
  voice: { available: boolean; reason: string | null };
  version: string;
  usage: { windowSec: number; attempts: number; workerMs: number; inFlight: number };
}
export interface Run {
  id: string; role: string; route: string; reason: string; status: string; durationMs: number; at: string;
  usage: { tokenSource: string; costSource: string; inputTokens: number | null; costMicros: number | null };
  sent: { categories: string[]; bytes: number } | null;
}
export interface MemoryItem { id: string; kind: string; text: string; private: boolean; at: string }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

let csrf = "";
let onSignedOut = () => {};
export const setSignedOutHandler = (fn: () => void) => { onSignedOut = fn; };

async function send(path: string, init: RequestInit): Promise<Response> {
  const response = await fetch(path, { credentials: "same-origin", ...init });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (response.status === 401 && body.error === "unauthorized") onSignedOut();
    throw new ApiError(response.status, body.error ?? "error", body.message ?? response.statusText);
  }
  return response;
}

export async function get<T>(path: string): Promise<T> {
  return (await send(path, {})).json();
}

export async function getText(path: string): Promise<string> {
  return (await send(path, {})).text();
}

/** Mutations carry CSRF and an idempotency key. A dropped connection is retried once with the same key. */
export async function mutate<T>(method: "POST" | "PATCH" | "DELETE", path: string, body?: unknown,
                                extra: Record<string, string> = {}): Promise<T> {
  const init: RequestInit = {
    method,
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "Idempotency-Key": crypto.randomUUID(), ...extra },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
  try {
    return await (await send(path, init)).json();
  } catch (error) {
    if (error instanceof ApiError) throw error;
    return await (await send(path, init)).json();
  }
}

export async function transcribe(recording: Blob): Promise<{ text: string }> {
  const init = { method: "POST", headers: { "Content-Type": "audio/wav", "X-CSRF-Token": csrf }, body: recording };
  return await (await send("/v1/voice", init)).json();
}

export async function loadSettings(): Promise<SettingsDoc> {
  const response = await send("/v1/settings", {});
  return { ...(await response.json()), etag: response.headers.get("ETag") ?? "" };
}

export async function checkSession(): Promise<boolean> {
  const session = await get<{ authenticated: boolean; csrf: string | null }>("/v1/session");
  csrf = session.csrf ?? "";
  return session.authenticated;
}

export async function signIn(code: string): Promise<void> {
  const session = await mutate<{ csrf: string }>("POST", "/v1/auth/session", { code });
  csrf = session.csrf;
}
