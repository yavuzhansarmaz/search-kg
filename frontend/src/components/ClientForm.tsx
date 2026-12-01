"use client";
// Create-client form; surfaces the 409 duplicate-email state from page-level code.
import { useState } from "react";
import type { ClientCreate } from "../lib/types";
export interface ClientFormState { conflictId?: string; error?: string; }
export default function ClientForm({ state, onSubmit }: { state: ClientFormState; onSubmit: (p: ClientCreate) => void }) {
  const [first, setFirst] = useState(""); const [last, setLast] = useState("");
  const [email, setEmail] = useState(""); const [description, setDescription] = useState(""); const [links, setLinks] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSubmit({ first_name: first, last_name: last, email, description, social_links: links.split("\n").map((s) => s.trim()).filter(Boolean) }); }}>
      <p className="prompt">$ new client</p>
      <label>First name<input aria-label="First name" value={first} onChange={(e) => setFirst(e.target.value)} required /></label>
      <label>Last name<input aria-label="Last name" value={last} onChange={(e) => setLast(e.target.value)} required /></label>
      <label>Email<input aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
      <label>Description<input aria-label="Description" value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      <label>Social links (one per line)<textarea aria-label="Social links" value={links} onChange={(e) => setLinks(e.target.value)} /></label>
      {state.conflictId ? <p role="alert" className="error">Client with this email already exists: {state.conflictId}</p> : null}
      {state.error ? <p role="alert" className="error">{state.error}</p> : null}
      <button type="submit">Create client</button>
    </form>
  );
}
