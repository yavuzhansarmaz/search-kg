// Client list and detail views; receive data and callbacks only.
import type { ClientRead, DocumentRead } from "../lib/types";

export function ClientList({ clients, onSelect, onCreate }: { clients: ClientRead[]; onSelect: (id: string) => void; onCreate: () => void }) {
  return (
    <section className="chat">
      <div className="chat-thread">
        {clients.length === 0 ? (
          <div className="chat-empty">
            <p className="chat-empty-title">No clients yet</p>
            <p className="chat-empty-hint">Add a client to start indexing their documents.</p>
          </div>
        ) : (
          <ul className="results results--clients">
            {clients.map((c) => (
              <li key={c.id} className="result">
                <button type="button" className="result-link" onClick={() => onSelect(c.id)}>
                  {c.last_name}, {c.first_name}
                </button>
                <div className="detail">{c.email} [{c.vector_status}]</div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="chat-footer">
        <button type="button" className="text-action" onClick={onCreate}>+ New client</button>
      </div>
    </section>
  );
}

export function ClientDetail({ client, documents, onAddDocument, onBack }: { client: ClientRead; documents: DocumentRead[]; onAddDocument: () => void; onBack: () => void }) {
  return (
    <section className="chat">
      <div className="view-toolbar">
        <button type="button" className="text-action" onClick={onBack}>← Clients</button>
        <button type="button" className="text-action" onClick={onAddDocument}>Add document</button>
      </div>
      <div className="chat-thread">
        <div className="chat-msg chat-msg--assistant">
          <span className="chat-role">Client</span>
          <div className="chat-bubble">
            <h2 className="detail-title">{client.first_name} {client.last_name}</h2>
            <p className="detail-meta">{client.email} · {client.vector_status}</p>
            {client.description ? <p className="detail-body">{client.description}</p> : null}
            {client.social_links.length ? (
              <ul className="detail-links">
                {client.social_links.map((l) => <li key={l}>{l}</li>)}
              </ul>
            ) : null}
          </div>
        </div>
        <div className="chat-sources">
          <h3>Documents</h3>
          {documents.length === 0 ? (
            <p className="chat-empty-hint">No documents.</p>
          ) : (
            <ul className="results">
              {documents.map((d) => (
                <li key={d.id} className="result">
                  <span>{d.title}</span> <span className="kind">{d.type}</span>
                  <div className="detail">{d.summary}</div>
                  <div className="detail">{d.created_at} [{d.vector_status}]</div>
                  {Object.entries(d.extracted_fields).map(([k, v]) => (
                    <div className="detail" key={k}>{k}: {v}</div>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
