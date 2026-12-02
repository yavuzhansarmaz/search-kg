"use client";
// Chat thread: keeps turns until remount (refresh / 503).
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ChatResponse } from "../lib/types";
import ResultList from "./ResultList";

type Turn = {
  id: string;
  question: string;
  response?: ChatResponse;
  error?: string;
  pending?: boolean;
};

export default function ChatView({
  response,
  onAsk,
}: {
  /** Optional seed for static render tests. */
  response?: ChatResponse | null;
  onAsk: (q: string) => Promise<ChatResponse>;
}) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>(() => (
    response ? [{ id: "seed", question: "", response }] : []
  ));
  const [busy, setBusy] = useState(false);
  const formRef = useRef<HTMLFormElement>(null);
  const threadRef = useRef<HTMLDivElement>(null);
  const inputId = useId();
  const empty = turns.length === 0;

  useEffect(() => {
    const el = threadRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns]);

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    const q = question.trim();
    if (!q || busy) return;
    const id = crypto.randomUUID();
    setQuestion("");
    setBusy(true);
    setTurns((prev) => [...prev, { id, question: q, pending: true }]);
    try {
      const next = await onAsk(q);
      setTurns((prev) => prev.map((t) => (t.id === id ? { id, question: q, response: next, pending: false } : t)));
    } catch (err) {
      if (err && typeof err === "object" && "status" in err && (err as { status: number }).status === 503) return;
      const message = err && typeof err === "object" && "detail" in err
        ? String((err as { detail: unknown }).detail)
        : err instanceof Error ? err.message : "Chat failed.";
      setTurns((prev) => prev.map((t) => (t.id === id ? { id, question: q, error: message, pending: false } : t)));
    } finally {
      setBusy(false);
    }
  };

  const onComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    formRef.current?.requestSubmit();
  };

  return (
    <section className="chat">
      <div className="chat-thread" aria-live="polite" ref={threadRef}>
        {empty ? (
          <div className="chat-empty">
            <p className="chat-empty-title">Ask the knowledge graph</p>
            <p className="chat-empty-hint">Clients, documents, and relationships in one thread.</p>
          </div>
        ) : null}
        {turns.map((turn) => (
          <div key={turn.id} className="chat-turn">
            {turn.question ? (
              <div className="chat-msg chat-msg--user">
                <span className="chat-role">You</span>
                <div className="chat-bubble">{turn.question}</div>
              </div>
            ) : null}
            {turn.pending ? (
              <p className="chat-pending"><span className="prompt">$</span> thinking<span className="loading-dots" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span></p>
            ) : null}
            {turn.error ? <p role="alert" className="error chat-error"><span className="prompt" aria-hidden="true">!</span> {turn.error}</p> : null}
            {turn.response ? (
              <div className="chat-msg chat-msg--assistant">
                <span className="chat-role">KG</span>
                <div className="chat-bubble answer">{turn.response.answer}</div>
                {turn.response.sources.length > 0 ? (
                  <div className="chat-sources">
                    <h3>Sources</h3>
                    <ResultList results={turn.response.sources} />
                  </div>
                ) : null}
              </div>
            ) : null}
          </div>
        ))}
      </div>
      <form ref={formRef} className="chat-composer" onSubmit={(e) => void submit(e)}>
        <label htmlFor={inputId} className="visually-hidden">Chat question</label>
        <textarea
          id={inputId}
          aria-label="Chat question"
          rows={1}
          placeholder="Message KG Search…"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onComposerKeyDown}
          enterKeyHint="send"
          disabled={busy}
        />
        <button type="submit" disabled={busy || !question.trim()}>Send</button>
      </form>
    </section>
  );
}
