"use client";
// Add-document form; surfaces the 200 duplicate state from page-level code.
import { useState } from "react";
import type { DocumentCreate } from "../lib/types";
export interface DocumentFormState { duplicateId?: string; error?: string; createdId?: string; }
export default function DocumentForm({ state, onSubmit }: { state: DocumentFormState; onSubmit: (p: DocumentCreate) => void }) {
  const [title, setTitle] = useState(""); const [content, setContent] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSubmit({ title, content }); }}>
      <p className="prompt">$ add document</p>
      <label>Title<input aria-label="Title" value={title} onChange={(e) => setTitle(e.target.value)} required /></label>
      <label>Content<textarea aria-label="Content" value={content} onChange={(e) => setContent(e.target.value)} required /></label>
      {state.duplicateId ? <p role="status" className="notice">Duplicate document: already exists as {state.duplicateId}</p> : null}
      {state.createdId ? <p role="status" className="notice">Created document: {state.createdId}</p> : null}
      {state.error ? <p role="alert" className="error">{state.error}</p> : null}
      <button type="submit">Add document</button>
    </form>
  );
}
