// Client list and detail views; receive data and callbacks only.
import type { ClientRead, DocumentRead } from "../lib/types";

export function ClientList({ clients, loadingId, onSelect, onCreate }: { clients: ClientRead[]; loadingId?: string | null; onSelect: (id: string) => void; onCreate: () => void }) {
  return (
    <section className="chat">
      <div className="chat-thread">
        {clients.length === 0 ? (
          <div className="chat-empty">
            <p className="chat-empty-title">No clients yet</p>
            <p className="chat-empty-hint">Add a client to start indexing their documents.</p>
          </div>
        ) : (
          <ul className="client-rows">
            {clients.map((c) => (
              <li key={c.id}>
                <button type="button" className="client-row" onClick={() => onSelect(c.id)} disabled={loadingId !== null && loadingId !== undefined} aria-busy={loadingId === c.id || undefined}>
                  <span className="client-row-name">{c.last_name}, {c.first_name}</span>
                  <span className="client-row-sep" aria-hidden="true">·</span>
                  <span className="client-row-meta">{c.email}</span>
                  <span className="client-row-status">[<span className="status-active">{c.vector_status}</span>]</span>
                  {loadingId === c.id ? (
                    <span className="client-row-loading" role="status">
                      <span className="prompt" aria-hidden="true">$</span> loading
                      <span className="loading-dots" aria-label="Loading client"><span>.</span><span>.</span><span>.</span></span>
                    </span>
                  ) : null}
                </button>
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
      <div className="chat-thread">
        <header className="client-id">
          <div className="client-id-top">
            <h2 className="client-id-name">
              {client.first_name} {client.last_name}
              {client.description ? <span className="client-id-desc"> ({client.description})</span> : null}
            </h2>
            <span className="client-id-status">{client.vector_status}</span>
          </div>
          <p className="client-id-email">
            <span className="prompt" aria-hidden="true">$</span> {client.email}
          </p>
          {client.social_links.length ? (
            <ul className="client-id-links">
              {client.social_links.map((l) => <li key={l}>{l}</li>)}
            </ul>
          ) : null}
        </header>
        <div className="chat-sources">
          <h3>Documents</h3>
          {documents.length === 0 ? (
            <p className="chat-empty-hint">No documents.</p>
          ) : (
            <ul className="doc-entries">
              {documents.map((d) => (
                <li key={d.id} className="doc-entry">
                  <div className="doc-entry-head">
                    <h4 className="doc-entry-title">{d.title}</h4>
                    <span className="doc-entry-status">
                      [<span className={d.vector_status === "ACTIVE" ? "status-active" : undefined}>{d.vector_status}</span>]
                    </span>
                  </div>
                  <p className="doc-entry-type">{d.type}</p>
                  {d.summary ? <p className="doc-entry-summary">{d.summary}</p> : null}
                  {Object.keys(d.extracted_fields).length ? (
                    <ul className="doc-entry-fields">
                      {Object.entries(d.extracted_fields).map(([k, v]) => (
                        <li key={k}>
                          <span className="doc-entry-key">{k}</span>
                          <span className="doc-entry-val">{v}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <div className="chat-footer">
        <button type="button" className="text-action" onClick={onBack}>← Clients</button>
        <button type="button" className="text-action" onClick={onAddDocument}>+ Add document</button>
      </div>
    </section>
  );
}
