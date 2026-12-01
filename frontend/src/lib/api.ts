// Typed backend client; the only module allowed to call fetch.
import type { ChatResponse, Client, ClientCreate, ClientRead, Document, DocumentCreate, DocumentRead, HealthResponse, SearchResult } from "./types";
export const API_KEY_STORAGE_KEY = "search-kg-api-key";
const baseUrl = () => (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");
export class ApiError extends Error {
  status: number; detail: string; existingId?: string;
  constructor(status: number, detail: string, existingId?: string) { super(detail); this.status = status; this.detail = detail; this.existingId = existingId; }
}
export function getApiKey(): string | null { try { return sessionStorage.getItem(API_KEY_STORAGE_KEY); } catch { return null; } }
export function setApiKey(key: string): void { sessionStorage.setItem(API_KEY_STORAGE_KEY, key); }
export function clearApiKey(): void { try { sessionStorage.removeItem(API_KEY_STORAGE_KEY); } catch { /* storage unavailable */ } }
type Fetcher = typeof fetch;
let fetcher: Fetcher = (...args) => fetch(...args);
export function setFetcherForTests(next: Fetcher | null): void { fetcher = next ?? ((...args) => fetch(...args)); }
export interface FetchRetryConfig { maxAttempts: number; delaysMs: number[]; sleep: (ms: number) => Promise<void>; }
export const defaultFetchRetryConfig: FetchRetryConfig = { maxAttempts: 3, delaysMs: [2000, 5000], sleep: (ms) => new Promise<void>((resolve) => setTimeout(resolve, ms)) };
let retryConfig: FetchRetryConfig = { ...defaultFetchRetryConfig, delaysMs: [...defaultFetchRetryConfig.delaysMs] };
export function setFetchRetryForTests(next: Partial<FetchRetryConfig> | null): void {
  retryConfig = next ? { ...defaultFetchRetryConfig, delaysMs: [...defaultFetchRetryConfig.delaysMs], ...next } : { ...defaultFetchRetryConfig, delaysMs: [...defaultFetchRetryConfig.delaysMs] };
}
async function fetchWithRetry(...args: Parameters<Fetcher>): Promise<Response> {
  const attempts = Math.max(1, Math.floor(retryConfig.maxAttempts) || 1);
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try { return await fetcher(...args); }
    catch {
      if (attempt === attempts - 1) throw new ApiError(503, "backend unavailable");
      await retryConfig.sleep(retryConfig.delaysMs[attempt] ?? retryConfig.delaysMs[retryConfig.delaysMs.length - 1] ?? 0);
    }
  }
  throw new ApiError(503, "backend unavailable");
}
async function request<T>(path: string, init: RequestInit = {}): Promise<{ status: number; data: T }> {
  const key = getApiKey();
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> | undefined) };
  if (init.body) headers["Content-Type"] = "application/json";
  if (key) headers["X-API-Key"] = key;
  const response = await fetchWithRetry(`${baseUrl()}${path}`, { ...init, headers });
  const text = await response.text();
  let parsed: unknown = null;
  try { parsed = text ? JSON.parse(text) : null; } catch { parsed = null; }
  if (!response.ok) {
    const body = (parsed ?? {}) as { detail?: string; existing_id?: string };
    throw new ApiError(response.status, body.detail ?? `request failed with status ${response.status}`, body.existing_id);
  }
  return { status: response.status, data: parsed as T };
}
export async function health(): Promise<HealthResponse> {
  // Unauthenticated endpoint: never send X-API-Key, and return the body even on 503 so callers can see neo4j status.
  const response = await fetchWithRetry(`${baseUrl()}/health`, {});
  const text = await response.text();
  let parsed: unknown = null;
  try { parsed = text ? JSON.parse(text) : null; } catch { parsed = null; }
  if (parsed && typeof parsed === "object") return parsed as HealthResponse;
  throw new ApiError(response.status, `request failed with status ${response.status}`);
}
export async function listClients(): Promise<ClientRead[]> { return (await request<ClientRead[]>("/clients")).data; }
export async function getClient(id: string): Promise<ClientRead> { return (await request<ClientRead>(`/clients/${encodeURIComponent(id)}`)).data; }
export async function listDocuments(clientId: string): Promise<DocumentRead[]> { return (await request<DocumentRead[]>(`/clients/${encodeURIComponent(clientId)}/documents`)).data; }
export async function createClient(payload: ClientCreate): Promise<Client> { return (await request<Client>("/clients", { method: "POST", body: JSON.stringify(payload) })).data; }
export async function createDocument(clientId: string, payload: DocumentCreate): Promise<{ status: number; document: Document }> {
  const result = await request<Document>(`/clients/${encodeURIComponent(clientId)}/documents`, { method: "POST", body: JSON.stringify(payload) });
  return { status: result.status, document: result.data };
}
export async function search(q: string): Promise<SearchResult[]> { return (await request<SearchResult[]>(`/search?q=${encodeURIComponent(q)}`)).data; }
export async function chat(question: string): Promise<ChatResponse> { return (await request<ChatResponse>("/chat", { method: "POST", body: JSON.stringify({ question }) })).data; }
