import { useEffect, useRef, useState } from "react";
import { Mic } from "./Mic";
import { mutate, type GalleryItem, type Message } from "../api";

const when = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

const WHY: Record<string, string> = {
  unavailable: "not available", unknown_route: "unknown route", not_set_up: "not connected yet",
  auth_expired: "signed out", quota_exhausted: "usage limit reached", not_eligible: "your account cannot use it",
  paid_route_not_allowed: "paid API use is switched off in Settings", unbounded_in_strict_mode: "Strict is on in Settings",
  held_after_restore: "on hold after a restore", cap_chat: "chat limit reached for now",
};

function ChatNote({ chat }: { chat: { route: string; blocked: string | null } }) {
  if (chat.route === "local.rules") return null;
  const plan = chat.route === "chatgpt.chat";
  const label = plan ? "ChatGPT plan" : "Claude Haiku (paid API)";
  return (
    <p className="chat-note">
      {chat.blocked ? `Replying locally: ${label}, ${WHY[chat.blocked] ?? chat.blocked}.` : `Using ${label}.`}
      {plan && <> <a href="https://chatgpt.com/settings/usage" target="_blank" rel="noreferrer">Manage usage</a></>}
    </p>
  );
}

export function Inbox({ chat, voice, speaking, requests, messages, artifacts, name, onOpen, onChanged }: {
  chat: { route: string; blocked: string | null };
  requests: { id: string; label: string; status: string }[];
  voice: boolean; speaking: { id: string; shown: number } | null;
  messages: Message[]; artifacts: GalleryItem[]; name: string;
  onOpen(id: string): void; onChanged(): void;
}) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const key = useRef(crypto.randomUUID()); // kept until the send succeeds, so a retry cannot duplicate

  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [messages.length]);
  // Showing the inbox in a visible tab is reading it.
  useEffect(() => {
    if (document.visibilityState !== "visible") return;
    const unread = messages.filter((m) => m.role === "creature" && !m.readAt);
    if (unread.length) void Promise.all(unread.map((m) => mutate("POST", `/v1/messages/${m.id}/read`))).then(onChanged);
  }, [messages]);

  const submit = async (event?: React.FormEvent) => {
    event?.preventDefault();
    if (!draft.trim() || sending) return;
    setSending(true);
    const sent = draft;
    try {
      await mutate("POST", "/v1/messages", { body: sent }, { "Idempotency-Key": key.current });
      key.current = crypto.randomUUID();
      setDraft((current) => (current === sent ? "" : current)); // keep anything typed meanwhile
      setError("");
      onChanged();
    } catch (problem) {
      setError(`Not sent: ${(problem as Error).message}`);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="inbox">
      <div className="scroll messages">
        {!messages.length && <p className="empty">Say hello. {name} also leaves notes here when he makes something.</p>}
        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role}`}>
            {speaking?.id === message.id ? (
              // The rest is already there, only unseen, so the bubble does not grow and screen readers get it all.
              <p>{message.body.slice(0, speaking.shown)}<span className="unsaid">{message.body.slice(speaking.shown)}</span></p>
            ) : <p>{message.body}</p>}
            {message.artifactIds.map((id) => (
              <button key={id} className="chip" onClick={() => onOpen(id)}>
                {id.startsWith("h_") ? "See the new look" : `Open “${artifacts.find((a) => a.id === id)?.title ?? "it"}”`}
              </button>
            ))}
            <small>
              {when(message.at)}
              {message.role === "owner" && ` · ${message.status === "queued" ? "thinking of a reply" : message.status === "deferred" ? "he will reply when he is running again" : message.status}`}
            </small>
          </div>
        ))}
        <div ref={end} />
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {requests.length > 0 && (
        <p className="chat-note" aria-label="On his list">
          On his list: {requests.map((r) => `${r.label}${r.status === "started" ? " (making now)" : r.status === "waiting" ? " (waiting for the hourly allowance)" : ""}`).join(" · ")}
        </p>
      )}
      <ChatNote chat={chat} />
      <form className="composer" onSubmit={submit}>
        <textarea aria-label={`Message ${name}`} placeholder={`Write to ${name}…`} value={draft} maxLength={2000} rows={2}
          onChange={(e) => { setDraft(e.target.value); key.current = crypto.randomUUID(); }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void submit(); } }} />
        {voice && <Mic name={name} onProblem={setError}
          onText={(text) => { setDraft((d) => `${d}${d && !d.endsWith(" ") ? " " : ""}${text}`.slice(0, 2000)); key.current = crypto.randomUUID(); }} />}
        <button className="primary" disabled={!draft.trim() || sending}>Send</button>
      </form>
    </div>
  );
}
