"use client";
// Search box plus mixed results; the query callback is supplied by page-level code.
import { useState } from "react";
import type { SearchResult } from "../lib/types";
import ResultList from "./ResultList";
export default function SearchView({ results, error, onSearch }: { results: SearchResult[] | null; error?: string; onSearch: (q: string) => void }) {
  const [q, setQ] = useState("");
  return (
    <section>
      <form onSubmit={(e) => { e.preventDefault(); onSearch(q); }}>
        <p className="prompt">$ search</p>
        <label>Query<input aria-label="Search query" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <button type="submit">Search</button>
      </form>
      {error ? <p role="alert" className="error">{error}</p> : null}
      {results ? <ResultList results={results} /> : null}
    </section>
  );
}
