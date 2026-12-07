import { useState } from "react";
import { mutate, signIn } from "../api";

export function SignIn({ onDone }: { onDone(): void }) {
  const [code, setCode] = useState("");
  const [note, setNote] = useState("");
  const request = () => mutate<{ sent: boolean }>("POST", "/v1/auth/request-code").then(
    (r) => setNote(r.sent ? "Sent. Look for the desktop notification." : "Could not show a notification. Run “claudey code” in a terminal."),
    (e) => setNote(e.message),
  );
  return (
    <main className="signin">
      <img src="/icon.svg" alt="" width={96} height={96} />
      <h1>Claudey's room</h1>
      <p>This browser needs a one-time code, so that only you can get in.</p>
      <button className="primary" onClick={() => void request()}>Send me a code</button>
      <form onSubmit={(e) => { e.preventDefault(); void signIn(code).then(onDone, (error) => setNote(error.message)); }}>
        <input aria-label="Sign-in code" placeholder="XXXX-XXXX" value={code} autoComplete="one-time-code" maxLength={20}
          onChange={(e) => setCode(e.target.value.toUpperCase())} />
        <button disabled={code.trim().length < 8}>Come in</button>
      </form>
      <p role="status">{note}</p>
    </main>
  );
}
