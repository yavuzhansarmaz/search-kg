// Golden-dataset fixtures; expected ids and fields load from ../golden_dataset only.
import { readFileSync } from "fs";
import { resolve } from "path";
const load = (name: string) => JSON.parse(readFileSync(resolve(__dirname, "../../golden_dataset", name), "utf8"));
export const clientsJson = load("clients.json"); export const documentsJson = load("documents.json");
export const searchCases = load("search_cases.json"); export const chatCases = load("chat_cases.json");
export function goldenClient(id: string) { const c = clientsJson.clients.find((x: any) => x.id === id); if (!c) throw new Error(id); return c; }
export function goldenDoc(id: string) { const d = documentsJson.documents.find((x: any) => x.id === id); if (!d) throw new Error(id); return d; }
export function caseById(cases: any, id: string) { const c = cases.cases.find((x: any) => x.id === id); if (!c) throw new Error(id); return c; }
export function clientResult(id: string, score: number) { const c = goldenClient(id); return { kind: "client" as const, id: c.id, score, first_name: c.first_name, last_name: c.last_name, email: c.email, description: c.description, social_links: c.social_links }; }
export function docResult(id: string, score: number) {
  const d = goldenDoc(id);
  const owner = goldenClient(d.client_id);
  return { kind: "document" as const, id: d.id, score, client_id: d.client_id, client_name: `${owner.first_name} ${owner.last_name}`, title: d.title, type: d.type, summary: d.summary, created_at: d.created_at };
}
export function jsonResponse(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }); }
