"use client";
// Search thread: keeps query/result turns until remount (refresh / 503).
import { useEffect, useId, useRef, useState } from "react";
import type { SearchResult } from "../lib/types";
import ResultList from "./ResultList";

type Turn = {
  id: string;
  query: string;
  results?: SearchResult[];
  error?: string;
  pending?: boolean;
};

export default function SearchView({ onSearch }: { onSearch: (q: string) => Promise<SearchResult[]> }) {
  const [q, setQ] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const inputId = useId();
  const threadRef = useRef<HTMLDivElement>(null);
  const empty = turns.length === 0;

  // Pin the latest turn to the top of the thread so results read top-down
  // (chat-style scroll-to-bottom dumps the user under long ResultLists).
  useEffect(() => {
    const el = threadRef.current;
    if (!el) return;
    const last = el.querySelector(".chat-turn:last-of-type");
    if (last instanceof HTMLElement) el.scrollTop = last.offsetTop;
  }, [turns]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const query = q.trim();
    if (!query || busy) return;
    const id = crypto.randomUUID();
    setQ("");
    setBusy(true);
    setTurns((prev) => [...prev, { id, query, pending: true }]);
    try {
      // Show only the top 5; lower ranks are usually irrelevant.
      const results = (await onSearch(query)).slice(0, 5);
      setTurns((prev) => prev.map((t) => (t.id === id ? { id, query, results, pending: false } : t)));
    } catch (err) {
      // 503 remounts this view via threadEpoch; keep non-503 errors in-thread.
      if (err && typeof err === "object" && "status" in err && (err as { status: number }).status === 503) return;
      const message = err && typeof err === "object" && "detail" in err
        ? String((err as { detail: unknown }).detail)
        : err instanceof Error ? err.message : "Search failed.";
      setTurns((prev) => prev.map((t) => (t.id === id ? { id, query, error: message, pending: false } : t)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="chat">
      <div className="chat-thread" aria-live="polite" ref={threadRef}>
        {empty ? (
          <div className="chat-empty">
            <p className="chat-empty-title">Search the knowledge graph</p>
            <p className="chat-empty-hint">Find clients and documents by meaning, not just keywords.</p>
          </div>
        ) : null}
        {turns.map((turn) => (
          <div key={turn.id} className="chat-turn">
            <div className="chat-msg chat-msg--user">
              <span className="chat-role">Query</span>
              <div className="chat-bubble">{turn.query}</div>
            </div>
            {turn.pending ? (
              <p className="chat-pending"><span className="prompt">$</span> searching<span className="loading-dots" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span></p>
            ) : null}
            {turn.error ? <p role="alert" className="error chat-error"><span className="prompt" aria-hidden="true">!</span> {turn.error}</p> : null}
            {turn.results ? (
              <div className="chat-msg chat-msg--assistant">
                <span className="chat-role">Results</span>
                <ResultList results={turn.results} />
              </div>
            ) : null}
          </div>
        ))}
      </div>
      <form className="chat-composer" onSubmit={(e) => void submit(e)}>
        <input
          id={inputId}
          aria-label="Search query"
          type="text"
          placeholder="Search clients and documents…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          disabled={busy}
        />
        <button type="submit" disabled={busy || !q.trim()}>Search</button>
      </form>
    </section>
  );
}
