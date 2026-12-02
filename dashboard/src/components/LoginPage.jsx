import { useState } from "react";

import { checkKey } from "../lib/session.js";

// Owner sign-in with the store key (S3-03).
export default function LoginPage({ onSignedIn, notice = null }) {
  const [key, setKey] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      const store = await checkKey(key);
      onSignedIn(key.trim(), store);
    } catch (err) {
      setError(err?.message || "Motive couldn't check that key. Try again.");
      setPending(false);
    }
  }

  return (
    <section className="panel login" aria-labelledby="login-title">
      <h2 id="login-title">Sign in to your store</h2>
      <p className="muted">Enter the store key Motive gave you to see how your products are doing.</p>
      {notice && !error && (
        <p className="state state-error" role="alert">
          {notice}
        </p>
      )}
      <form onSubmit={submit} className="login-form">
        <label>
          Store key
          <input
            type="password"
            name="store-key"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
        </label>
        <button type="submit" disabled={pending}>
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>
      {error && (
        <p className="state state-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
