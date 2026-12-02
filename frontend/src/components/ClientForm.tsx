"use client";
// Create-client form; surfaces the 409 duplicate-email state from page-level code.
import { useState } from "react";
import type { ClientCreate } from "../lib/types";
export interface ClientFormState { conflictId?: string; error?: string; }
export default function ClientForm({ state, onSubmit, onBack }: { state: ClientFormState; onSubmit: (p: ClientCreate) => void; onBack: () => void }) {
  const [first, setFirst] = useState(""); const [last, setLast] = useState("");
  const [email, setEmail] = useState(""); const [description, setDescription] = useState(""); const [links, setLinks] = useState("");
  return (
    <section className="form-view">
      <div className="view-toolbar">
        <span className="chat-role">New client</span>
      </div>
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit({ first_name: first, last_name: last, email, description, social_links: links.split("\n").map((s) => s.trim()).filter(Boolean) });
        }}
      >
        <div className="stack-form-body">
          <div className="stack-form-row">
            <label>First name<input aria-label="First name" value={first} onChange={(e) => setFirst(e.target.value)} required /></label>
            <label>Last name<input aria-label="Last name" value={last} onChange={(e) => setLast(e.target.value)} required /></label>
          </div>
          <label>Email<input aria-label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
          <label>Description<input aria-label="Description" value={description} onChange={(e) => setDescription(e.target.value)} /></label>
          <label>Social links<textarea aria-label="Social links" rows={2} placeholder="one per line" value={links} onChange={(e) => setLinks(e.target.value)} /></label>
          {state.conflictId ? <p role="alert" className="error"><span className="prompt" aria-hidden="true">!</span> Client with this email already exists: {state.conflictId}</p> : null}
          {state.error ? <p role="alert" className="error"><span className="prompt" aria-hidden="true">!</span> {state.error}</p> : null}
        </div>
        <div className="stack-form-actions">
          <button type="button" className="text-action" onClick={onBack}>← Back</button>
          <button type="submit">Create client</button>
        </div>
      </form>
    </section>
  );
}
