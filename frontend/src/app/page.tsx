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
  const [view, setView] = useState<View>("clients"); const [clients, setClients] = useState<ClientRead[]>([]);
  const [client, setClient] = useState<ClientRead | null>(null); const [documents, setDocuments] = useState<DocumentRead[]>([]);
  const [clientForm, setClientForm] = useState<ClientFormState>({}); const [docForm, setDocForm] = useState<DocumentFormState>({});
  const [results, setResults] = useState<SearchResult[] | null>(null); const [searchError, setSearchError] = useState("");
  const [chatResponse, setChatResponse] = useState<ChatResponse | null>(null); const [chatError, setChatError] = useState("");
  const handleError = useCallback((err: unknown): string => {
    if (err instanceof api.ApiError) {
      if (err.status === 401) { api.clearApiKey(); setHasKey(false); setGateError("Invalid API key (401)."); setView("clients"); return err.detail; }
      if (err.status === 503) { setBanner(err.detail); setClients([]); setResults(null); setChatResponse(null); setDocuments([]); setClient(null); return err.detail; }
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
      setClients(loaded); setBanner(""); setView("clients"); setHasKey(true);
    } catch (e) {
      setHasKey(false);
      if (e instanceof api.ApiError && e.status === 401) { api.clearApiKey(); setGateError("Invalid API key (401)."); }
      else if (e instanceof api.ApiError && e.status === 503) { setBanner(e.detail); }
      else if (e instanceof api.ApiError) { setGateError(e.detail); }
      else { setGateError("Unexpected error."); }
    } finally { setUnlocking(false); }
  };
  useEffect(() => { setHasKey(Boolean(api.getApiKey())); setReady(true); }, []);
  useEffect(() => { if (ready && hasKey && view === "clients") void loadClients(); }, [ready, hasKey, view, loadClients]);
  const openDetail = async (id: string) => {
    try { const [c, docs] = await Promise.all([api.getClient(id), api.listDocuments(id)]); setClient(c); setDocuments(docs); setBanner(""); setView("detail"); }
    catch (e) { handleError(e); }
  };
  const submitClient = async (payload: ClientCreate) => {
    try { await api.createClient(payload); setClientForm({}); setBanner(""); setView("clients"); }
    catch (e) { if (e instanceof api.ApiError && e.status === 409) setClientForm({ conflictId: e.existingId ?? "unknown" }); else if (e instanceof api.ApiError && e.status === 503) { handleError(e); setClientForm({}); } else setClientForm({ error: handleError(e) }); }
  };
  const submitDocument = async (payload: DocumentCreate) => {
    if (!client) return;
    try { const r = await api.createDocument(client.id, payload); setBanner("");
      if (r.status === 200 && r.document.duplicate) setDocForm({ duplicateId: r.document.id }); else setDocForm({ createdId: r.document.id });
      const docs = await api.listDocuments(client.id); setDocuments(docs);
    } catch (e) { if (e instanceof api.ApiError && e.status === 503) { handleError(e); setDocForm({}); } else setDocForm({ error: handleError(e) }); }
  };
  const doSearch = async (q: string) => {
    setSearchError(""); try { setResults(await api.search(q)); setBanner(""); } catch (e) { const d = handleError(e); if (!(e instanceof api.ApiError && e.status === 503)) setSearchError(d); }
  };
  const doChat = async (q: string) => {
    setChatError(""); try { setChatResponse(await api.chat(q)); setBanner(""); } catch (e) { const d = handleError(e); if (!(e instanceof api.ApiError && e.status === 503)) setChatError(d); }
  };
  if (!ready) return <main className="panel"><p>Loading…</p></main>;
  if (!hasKey) return <main className="panel"><h1>Search KG</h1><Banner detail={banner} /><KeyGate error={gateError} loading={unlocking} onSubmit={(k) => void unlock(k)} /></main>;
  return (
    <main className="panel">
      <h1>Search KG</h1>
      <Banner detail={banner} />
      <nav>
        <button type="button" onClick={() => setView("clients")}>Clients</button>
        <button type="button" onClick={() => setView("search")}>Search</button>
        <button type="button" onClick={() => setView("chat")}>Chat</button>
        <button type="button" onClick={() => { api.clearApiKey(); setHasKey(false); }}>Lock</button>
      </nav>
      {view === "clients" && !banner ? <ClientList clients={clients} onSelect={(id) => void openDetail(id)} onCreate={() => { setClientForm({}); setView("create"); }} /> : null}
      {view === "detail" && client ? <ClientDetail client={client} documents={documents} onAddDocument={() => { setDocForm({}); setView("add-doc"); }} onBack={() => setView("clients")} /> : null}
      {view === "create" ? <ClientForm state={clientForm} onSubmit={(p) => void submitClient(p)} /> : null}
      {view === "add-doc" && client ? <DocumentForm state={docForm} onSubmit={(p) => void submitDocument(p)} /> : null}
      {view === "search" ? <SearchView results={results} error={searchError} onSearch={(q) => void doSearch(q)} /> : null}
      {view === "chat" ? <ChatView response={chatResponse} error={chatError} onAsk={(q) => void doChat(q)} /> : null}
    </main>
  );
}
