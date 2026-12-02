"use client";
// Add-document form; surfaces duplicate/created/error from page-level code.
import { useState } from "react";
import type { DocumentCreate } from "../lib/types";
export interface DocumentFormState { duplicateId?: string; error?: string; createdId?: string; }
export default function DocumentForm({
  state,
  onSubmit,
  onBack,
}: {
  state: DocumentFormState;
  onSubmit: (p: DocumentCreate) => void | Promise<void>;
  onBack: () => void;
}) {
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <section className="form-view">
      <div className="view-toolbar">
        <span className="chat-role">Document</span>
      </div>
      <form
        className="stack-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (busy) return;
          const payload = { title, content };
          setBusy(true);
          void Promise.resolve(onSubmit(payload)).finally(() => setBusy(false));
        }}
      >
        <div className="stack-form-body">
          <label>Title<input aria-label="Title" value={title} onChange={(e) => setTitle(e.target.value)} required disabled={busy} /></label>
          <label className="stack-form-fill">Content<textarea aria-label="Content" rows={6} value={content} onChange={(e) => setContent(e.target.value)} required disabled={busy} /></label>
          {busy ? (
            <p className="chat-pending" role="status">
              <span className="prompt">$</span> extracting
              <span className="loading-dots" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span>
            </p>
          ) : null}
          {state.duplicateId ? <p role="status" className="notice">Duplicate document: already exists as {state.duplicateId}</p> : null}
          {state.createdId ? <p role="status" className="notice">Created document: {state.createdId}</p> : null}
          {state.error ? <p role="alert" className="error"><span className="prompt" aria-hidden="true">!</span> {state.error}</p> : null}
        </div>
        <div className="stack-form-actions">
          <button type="button" className="text-action" onClick={onBack} disabled={busy}>← Back</button>
          <button type="submit" disabled={busy || !title.trim() || !content.trim()} aria-busy={busy || undefined}>
            {busy ? <span className="loading-dots" aria-label="Adding document"><span>.</span><span>.</span><span>.</span></span> : "Add document"}
          </button>
        </div>
      </form>
    </section>
  );
}
