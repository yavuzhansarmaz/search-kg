"use client";
// API-key gate; the key is handed to page-level code and stored only via lib/api.ts.
import { useState } from "react";
export default function KeyGate({ error, onSubmit }: { error?: string; onSubmit: (key: string) => void }) {
  const [key, setKey] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (key.trim()) onSubmit(key.trim()); }}>
      <label htmlFor="api-key">API key</label>
      <div className="key-gate-row">
        <input id="api-key" type="password" placeholder="$ enter api key" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" />
        <button type="submit">Unlock</button>
      </div>
      {error ? <p role="alert" className="error">{error}</p> : null}
    </form>
  );
}
