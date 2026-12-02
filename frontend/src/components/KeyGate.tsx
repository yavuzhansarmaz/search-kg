"use client";
// API-key gate; the key is handed to page-level code and stored only via lib/api.ts.
import { useState } from "react";
export default function KeyGate({ error, loading = false, onSubmit }: { error?: string; loading?: boolean; onSubmit: (key: string) => void }) {
  const [key, setKey] = useState("");
  const errorId = error ? "gate-error" : undefined;
  return (
    <form className="key-gate" onSubmit={(e) => { e.preventDefault(); if (!loading && key.trim()) onSubmit(key.trim()); }}>
      <label htmlFor="api-key">API key</label>
      <div className={`cli-line${error ? " cli-line--error" : ""}`}>
        <span className="prompt" aria-hidden="true">$</span>
        <input
          id="api-key"
          name="api-key"
          type="password"
          placeholder="enter api key"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          autoComplete="off"
          spellCheck={false}
          autoCapitalize="none"
          autoCorrect="off"
          enterKeyHint="go"
          disabled={loading}
          aria-invalid={error ? true : undefined}
          aria-describedby={errorId}
        />
        <button type="submit" disabled={loading} aria-busy={loading || undefined}>
          {loading ? <span className="loading-dots" aria-label="Unlocking"><span>.</span><span>.</span><span>.</span></span> : "Unlock"}
        </button>
      </div>
      {error ? (
        <p id="gate-error" role="alert" className="error">
          <span className="prompt" aria-hidden="true">!</span> {error}
        </p>
      ) : null}
    </form>
  );
}
