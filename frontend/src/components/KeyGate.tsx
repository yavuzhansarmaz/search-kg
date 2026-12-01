"use client";
// API-key gate; the key is handed to page-level code and stored only via lib/api.ts.
import { useState } from "react";
export default function KeyGate({ error, onSubmit }: { error?: string; onSubmit: (key: string) => void }) {
  const [key, setKey] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (key.trim()) onSubmit(key.trim()); }}>
      <p className="prompt">$ enter api key</p>
      <label htmlFor="api-key">API key</label>
      <input id="api-key" type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" />
      {error ? <p role="alert" className="error">{error}</p> : null}
      <button type="submit">Unlock</button>
    </form>
  );
}
