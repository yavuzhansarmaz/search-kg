// Mixed client/document result list with scores; receives data only.
import type { SearchResult } from "../lib/types";
export function resultTitle(result: SearchResult): string {
  return result.kind === "client" ? `${result.first_name} ${result.last_name}` : result.title;
}
export default function ResultList({ results }: { results: SearchResult[] }) {
  if (results.length === 0) return <p>No results.</p>;
  return (
    <ul className="results">
      {results.map((r) => (
        <li key={`${r.kind}-${r.id}`} className="result">
          <span className="kind">{r.kind}</span> <span>{resultTitle(r)}</span>{" "}
          <span className="score">score {r.score.toFixed(3)}</span>
          <div className="detail">{r.kind === "client" ? r.email : `${r.client_name ? `${r.client_name} · ` : ""}${r.type} — ${r.summary}`}</div>
          <div className="detail">{r.id}</div>
        </li>
      ))}
    </ul>
  );
}
