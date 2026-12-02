"use client";
// Add-document form; surfaces the 200 duplicate state from page-level code.
import { useState } from "react";
import type { DocumentCreate } from "../lib/types";
export interface DocumentFormState { duplicateId?: string; error?: string; createdId?: string; }
export default function DocumentForm({ state, onSubmit }: { state: DocumentFormState; onSubmit: (p: DocumentCreate) => void }) {
  const [title, setTitle] = useState(""); const [content, setContent] = useState("");
  return (
    <section className="form-view">
      <div className="view-toolbar">
        <span className="chat-role">Document</span>
      </div>
      <form
        className="stack-form"
        onSubmit={(e) => { e.preventDefault(); onSubmit({ title, content }); }}
      >
        <label>Title<input aria-label="Title" value={title} onChange={(e) => setTitle(e.target.value)} required /></label>
        <label>Content<textarea aria-label="Content" rows={5} value={content} onChange={(e) => setContent(e.target.value)} required /></label>
        {state.duplicateId ? <p role="status" className="notice">Duplicate document: already exists as {state.duplicateId}</p> : null}
        {state.createdId ? <p role="status" className="notice">Created document: {state.createdId}</p> : null}
        {state.error ? <p role="alert" className="error"><span className="prompt" aria-hidden="true">!</span> {state.error}</p> : null}
        <div className="stack-form-actions">
          <button type="submit">Add document</button>
        </div>
      </form>
    </section>
  );
}
