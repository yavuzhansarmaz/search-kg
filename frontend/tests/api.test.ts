// Key-gate storage, header, 401 and 503 behaviour of lib/api.ts.
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../src/lib/api";
import { jsonResponse } from "./fixtures";
describe("api key handling", () => {
  beforeEach(() => { sessionStorage.clear(); localStorage.clear(); api.setFetcherForTests(null); api.setFetchRetryForTests(null); });
  it("stores the key only in sessionStorage, never localStorage", () => {
    api.setApiKey("test-key");
    expect(sessionStorage.getItem(api.API_KEY_STORAGE_KEY)).toBe("test-key");
    expect(localStorage.getItem(api.API_KEY_STORAGE_KEY)).toBeNull();
    expect(localStorage.length).toBe(0);
  });
  it("sends X-API-Key on every request", async () => {
    api.setApiKey("test-key"); const seen: string[] = [];
    api.setFetcherForTests(async (_url: any, init: any) => { seen.push((init.headers as Record<string, string>)["X-API-Key"]); return jsonResponse([]); });
    await api.listClients(); await api.search("x");
    api.setFetcherForTests(async (_url: any, init: any) => { seen.push((init.headers as Record<string, string>)["X-API-Key"]); return jsonResponse({ answer: "a", sources: [] }); });
    await api.chat("hi");
    expect(seen).toEqual(["test-key", "test-key", "test-key"]);
  });
  it("surfaces 401 as ApiError with status 401", async () => {
    api.setApiKey("bad"); api.setFetcherForTests(async () => jsonResponse({ detail: "invalid api key" }, 401));
    await expect(api.listClients()).rejects.toMatchObject({ status: 401, detail: "invalid api key" });
  });
  it("surfaces 503 detail naming the dependency", async () => {
    api.setApiKey("k"); api.setFetcherForTests(async () => jsonResponse({ detail: "embedding service unavailable" }, 503));
    await expect(api.search("x")).rejects.toMatchObject({ status: 503, detail: "embedding service unavailable" });
  });
  it("calls GET /health without an API key and returns its body", async () => {
    api.setApiKey("test-key"); const seen: any[] = [];
    api.setFetcherForTests(async (url: any, init: any) => { seen.push({ url: String(url), init }); return jsonResponse({ status: "ok", neo4j: "ok" }); });
    await expect(api.health()).resolves.toEqual({ status: "ok", neo4j: "ok" });
    expect(seen).toHaveLength(1); expect(seen[0].url).toMatch(/\/health$/);
    expect((seen[0].init?.headers as Record<string, string> | undefined)?.["X-API-Key"]).toBeUndefined();
    api.setFetcherForTests(async () => jsonResponse({ status: "unavailable", neo4j: "unavailable" }, 503));
    await expect(api.health()).resolves.toEqual({ status: "unavailable", neo4j: "unavailable" });
  });
  it("retries a thrown network error once then resolves", async () => {
    api.setFetchRetryForTests({ sleep: async () => {} });
    let calls = 0;
    api.setFetcherForTests(async () => { calls += 1; if (calls === 1) throw new TypeError("fetch failed"); return jsonResponse([]); });
    await expect(api.listClients()).resolves.toEqual([]);
    expect(calls).toBe(2);
  });
  it("retries health() on a thrown network error then resolves", async () => {
    api.setFetchRetryForTests({ sleep: async () => {} });
    let calls = 0;
    api.setFetcherForTests(async () => { calls += 1; if (calls === 1) throw new TypeError("fetch failed"); return jsonResponse({ status: "ok", neo4j: "ok" }); });
    await expect(api.health()).resolves.toEqual({ status: "ok", neo4j: "ok" });
    expect(calls).toBe(2);
  });
  it("gives up with ApiError 503 after 3 thrown attempts", async () => {
    const sleeps: number[] = [];
    api.setFetchRetryForTests({ sleep: async (ms) => { sleeps.push(ms); } });
    let calls = 0;
    api.setFetcherForTests(async () => { calls += 1; throw new TypeError("fetch failed"); });
    await expect(api.listClients()).rejects.toMatchObject({ status: 503, detail: "backend unavailable" });
    expect(calls).toBe(3);
    expect(sleeps).toEqual([2000, 5000]);
  });
  it("does not retry an HTTP 401 response", async () => {
    api.setFetchRetryForTests({ sleep: async () => {} });
    let calls = 0;
    api.setApiKey("bad");
    api.setFetcherForTests(async () => { calls += 1; return jsonResponse({ detail: "invalid api key" }, 401); });
    await expect(api.listClients()).rejects.toMatchObject({ status: 401, detail: "invalid api key" });
    expect(calls).toBe(1);
  });
  it("surfaces 409 with existing_id", async () => {
    api.setApiKey("k"); api.setFetcherForTests(async () => jsonResponse({ detail: "client with this email already exists", existing_id: "11111111-1111-4111-8111-111111111111" }, 409));
    await expect(api.createClient({ first_name: "John", last_name: "Doe", email: "john.doe@wealthplatform.com" })).rejects.toMatchObject({ status: 409, existingId: "11111111-1111-4111-8111-111111111111" });
  });
});
