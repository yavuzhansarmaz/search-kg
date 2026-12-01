// Client list and detail views; receive data and callbacks only.
import type { ClientRead, DocumentRead } from "../lib/types";
export function ClientList({ clients, onSelect, onCreate }: { clients: ClientRead[]; onSelect: (id: string) => void; onCreate: () => void }) {
  return (
    <section>
      <p className="prompt">$ clients</p>
      <button type="button" onClick={onCreate}>New client</button>
      {clients.length === 0 ? <p>No clients.</p> : (
        <ul className="results">{clients.map((c) => (
          <li key={c.id} className="result"><button type="button" onClick={() => onSelect(c.id)}>{c.last_name}, {c.first_name}</button>
            <div className="detail">{c.email} [{c.vector_status}]</div></li>
        ))}</ul>
      )}
    </section>
  );
}
export function ClientDetail({ client, documents, onAddDocument, onBack }: { client: ClientRead; documents: DocumentRead[]; onAddDocument: () => void; onBack: () => void }) {
  return (
    <section>
      <p className="prompt">$ client {client.email}</p>
      <h2>{client.first_name} {client.last_name}</h2>
      <p>{client.description}</p>
      <p>Status: {client.vector_status}</p>
      {client.social_links.length ? <ul>{client.social_links.map((l) => <li key={l}>{l}</li>)}</ul> : null}
      <h3>Documents</h3>
      <button type="button" onClick={onAddDocument}>Add document</button>
      {documents.length === 0 ? <p>No documents.</p> : (
        <ul className="results">{documents.map((d) => (
          <li key={d.id} className="result"><span>{d.title}</span> <span className="kind">{d.type}</span>
            <div className="detail">{d.summary}</div><div className="detail">{d.created_at} [{d.vector_status}]</div>
            {Object.entries(d.extracted_fields).map(([k, v]) => <div className="detail" key={k}>{k}: {v}</div>)}
          </li>))}</ul>
      )}
      <button type="button" onClick={onBack}>Back to clients</button>
    </section>
  );
}
