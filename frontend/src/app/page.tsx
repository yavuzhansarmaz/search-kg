"use client";
// Single centered panel; all API calls happen here through lib/api.ts.
import { useCallback, useEffect, useState } from "react";
import Banner from "../components/Banner";
import ChatView from "../components/ChatView";
import ClientForm, { type ClientFormState } from "../components/ClientForm";
import { ClientDetail, ClientList } from "../components/ClientViews";
import DocumentForm, { type DocumentFormState } from "../components/DocumentForm";
import KeyGate from "../components/KeyGate";
import SearchView from "../components/SearchView";
import * as api from "../lib/api";
import type { ChatResponse, ClientCreate, ClientRead, DocumentCreate, DocumentRead, SearchResult } from "../lib/types";
type View = "clients" | "detail" | "create" | "add-doc" | "search" | "chat";
export default function Page() {
  const [ready, setReady] = useState(false); const [hasKey, setHasKey] = useState(false);
  const [unlocking, setUnlocking] = useState(false);
  const [gateError, setGateError] = useState(""); const [banner, setBanner] = useState("");
  const [view, setView] = useState<View>("chat"); const [clients, setClients] = useState<ClientRead[]>([]);
  const [client, setClient] = useState<ClientRead | null>(null); const [documents, setDocuments] = useState<DocumentRead[]>([]);
  const [clientForm, setClientForm] = useState<ClientFormState>({}); const [docForm, setDocForm] = useState<DocumentFormState>({});
  const [detailLoadingId, setDetailLoadingId] = useState<string | null>(null);
  const [threadEpoch, setThreadEpoch] = useState(0);
  const handleError = useCallback((err: unknown): string => {
    if (err instanceof api.ApiError) {
      if (err.status === 401) { api.clearApiKey(); setHasKey(false); setGateError("Invalid API key (401)."); setView("clients"); return err.detail; }
      if (err.status === 503) {
        setBanner(err.detail); setClients([]); setDocuments([]); setClient(null); setThreadEpoch((n) => n + 1);
        return err.detail;
      }
      return err.detail;
    }
    return "Unexpected error.";
  }, []);
  const loadClients = useCallback(async () => {
    try { setClients(await api.listClients()); setBanner(""); } catch (e) { handleError(e); }
  }, [handleError]);
  // Unlock state machine: idle (gate) -> loading (verifying via GET /clients, gate stays)
  // -> open only on success; -> error (gate, loading cleared) on 401/503.
  const unlock = async (key: string) => {
    setUnlocking(true); setGateError(""); setBanner("");
    api.setApiKey(key);
    try {
      const loaded = await api.listClients();
      setClients(loaded); setBanner(""); setView("chat"); setHasKey(true); setThreadEpoch((n) => n + 1);
    } catch (e) {
      setHasKey(false);
      if (e instanceof api.ApiError && e.status === 401) { api.clearApiKey(); setGateError("Invalid API key (401)."); }
      else if (e instanceof api.ApiError && e.status === 503) { setBanner(e.detail); }
      else if (e instanceof api.ApiError) { setGateError(e.detail); }
      else { setGateError("Unexpected error."); }
    } finally { setUnlocking(false); }
  };
  useEffect(() => { setHasKey(Boolean(api.getApiKey())); setReady(true); }, []);
  // Validate session on key presence (default view is chat); refresh list when opening Clients.
  useEffect(() => { if (ready && hasKey) void loadClients(); }, [ready, hasKey, loadClients]);
  useEffect(() => { if (ready && hasKey && view === "clients") void loadClients(); }, [ready, hasKey, view, loadClients]);
  const openDetail = async (id: string) => {
    // Show a loading state on the clicked row while detail+documents load;
    // a cold backend can take ~1 min and must not look frozen.
    setDetailLoadingId(id);
    try { const [c, docs] = await Promise.all([api.getClient(id), api.listDocuments(id)]); setClient(c); setDocuments(docs); setBanner(""); setView("detail"); }
    catch (e) { handleError(e); }
    finally { setDetailLoadingId(null); }
  };
  const submitClient = async (payload: ClientCreate) => {
    try { await api.createClient(payload); setClientForm({}); setBanner(""); await loadClients(); setView("clients"); }
    catch (e) { if (e instanceof api.ApiError && e.status === 409) setClientForm({ conflictId: e.existingId ?? "unknown" }); else if (e instanceof api.ApiError && e.status === 503) { handleError(e); setClientForm({}); } else setClientForm({ error: handleError(e) }); }
  };
  const submitDocument = async (payload: DocumentCreate) => {
    if (!client) return;
    try {
      const r = await api.createDocument(client.id, payload);
      setBanner("");
      const docs = await api.listDocuments(client.id);
      setDocuments(docs);
      if (r.status === 200 && r.document.duplicate) {
        setDocForm({ duplicateId: r.document.id });
        return;
      }
      setDocForm({});
      setView("detail");
    } catch (e) {
      // Document create depends on Gemini; keep the form mounted so a transient 503 is retryable.
      if (e instanceof api.ApiError && e.status === 401) { handleError(e); return; }
      setDocForm({ error: e instanceof api.ApiError ? e.detail : "Unexpected error." });
    }
  };
  const doSearch = async (q: string): Promise<SearchResult[]> => {
    try {
      const results = await api.search(q);
      setBanner("");
      return results;
    } catch (e) {
      handleError(e);
      throw e instanceof api.ApiError ? e : new Error("Search failed.");
    }
  };
  const doChat = async (q: string): Promise<ChatResponse> => {
    try {
      const response = await api.chat(q);
      setBanner("");
      return response;
    } catch (e) {
      handleError(e);
      throw e instanceof api.ApiError ? e : new Error("Chat failed.");
    }
  };
  const clientsNav = view === "clients" || view === "detail" || view === "create" || view === "add-doc";
  if (!ready) {
    return (
      <main className="panel panel--boot" aria-busy="true">
        <div className="boot-screen">
          <progress className="loading-spinner" aria-label="Loading" />
          <p className="boot-brand">KG Search API</p>
          <p className="boot-status">
            <span className="prompt">$</span> initializing
            <span className="loading-dots" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span>
          </p>
          <ul className="boot-lines" aria-hidden="true">
            <li>session probe</li>
            <li>hydrate shell</li>
            <li>ready</li>
          </ul>
        </div>
      </main>
    );
  }
  if (!hasKey) return (
    <main className="panel panel--gate">
      <header className="brand-block">
        <h1>KG Search API</h1>
        <p className="cmd"><span className="prompt">$</span> authenticate --session</p>
      </header>
      <Banner detail={banner} />
      <KeyGate error={gateError} loading={unlocking} onSubmit={(k) => void unlock(k)} />
    </main>
  );
  return (
    <main className={`panel panel--app${view === "create" || view === "detail" ? " panel--tall" : ""}`}>
      <header className="brand-block brand-block--compact">
        <h1>KG Search API</h1>
        <nav className="top-nav" aria-label="Primary">
          <button type="button" className={clientsNav ? "is-active" : undefined} aria-current={clientsNav ? "page" : undefined} onClick={() => setView("clients")}>Clients</button>
          <button type="button" className={view === "search" ? "is-active" : undefined} aria-current={view === "search" ? "page" : undefined} onClick={() => setView("search")}>Search</button>
          <button type="button" className={view === "chat" ? "is-active" : undefined} aria-current={view === "chat" ? "page" : undefined} onClick={() => setView("chat")}>Chat</button>
          <button
            type="button"
            className="top-nav-refresh"
            aria-label="Refresh"
            title="Clear screen"
            onClick={() => {
              setBanner("");
              setClientForm({});
              setDocForm({});
              setClient(null);
              setDocuments([]);
              setThreadEpoch((n) => n + 1);
              if (view === "detail" || view === "create" || view === "add-doc") setView("clients");
              else if (view === "clients") void loadClients();
            }}
          >
            Refresh
          </button>
          <button
            type="button"
            className="top-nav-logout"
            aria-label="Logout"
            title="Clear API key and return to login"
            onClick={() => {
              api.clearApiKey();
              setHasKey(false);
              setGateError("");
              setBanner("");
              setClients([]);
              setClient(null);
              setDocuments([]);
              setClientForm({});
              setDocForm({});
              setView("chat");
              setThreadEpoch((n) => n + 1);
            }}
          >
            Logout
          </button>
        </nav>
      </header>
      <Banner detail={banner} />
      {view === "clients" && !banner ? <ClientList clients={clients} loadingId={detailLoadingId} onSelect={(id) => void openDetail(id)} onCreate={() => { setClientForm({}); setView("create"); }} /> : null}
      {view === "detail" && client ? <ClientDetail client={client} documents={documents} onAddDocument={() => { setDocForm({}); setView("add-doc"); }} onBack={() => setView("clients")} /> : null}
      {view === "create" ? <ClientForm state={clientForm} onSubmit={(p) => void submitClient(p)} onBack={() => { setClientForm({}); setView("clients"); }} /> : null}
      {view === "add-doc" && client ? (
        <DocumentForm
          state={docForm}
          onSubmit={submitDocument}
          onBack={() => { setDocForm({}); setView("detail"); }}
        />
      ) : null}
      {/* Keep Search/Chat mounted so thread history survives tab switches until refresh/503. */}
      <div hidden={view !== "search" || Boolean(banner)}>
        <SearchView key={`search-${threadEpoch}`} onSearch={doSearch} />
      </div>
      <div hidden={view !== "chat" || Boolean(banner)}>
        <ChatView key={`chat-${threadEpoch}`} onAsk={doChat} />
      </div>
    </main>
  );
}
