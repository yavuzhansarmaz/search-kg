// Page-level gate, 401, 503 and chat flows through the real lib/api.ts with a fake fetcher.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import Page from "../src/app/page";
import * as api from "../src/lib/api";
import { caseById, chatCases, docResult, goldenClient, goldenDoc, jsonResponse } from "./fixtures";
describe("page flows", () => {
  beforeEach(() => { sessionStorage.clear(); localStorage.clear(); api.setFetcherForTests(null); });
  it("shows the key gate first and stores the key only in sessionStorage", async () => {
    api.setFetcherForTests(async () => jsonResponse([]));
    render(<Page />);
    const input = await screen.findByLabelText("API key");
    fireEvent.change(input, { target: { value: "secret-key" } });
    fireEvent.click(screen.getByText("Unlock"));
    await waitFor(() => expect(sessionStorage.getItem(api.API_KEY_STORAGE_KEY)).toBe("secret-key"));
    expect(localStorage.length).toBe(0);
    expect(await screen.findByText("No clients.")).toBeTruthy();
  });
  it("returns to the gate on 401", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "bad");
    api.setFetcherForTests(async () => jsonResponse({ detail: "invalid api key" }, 401));
    render(<Page />);
    expect(await screen.findByLabelText("API key")).toBeTruthy();
    expect(sessionStorage.getItem(api.API_KEY_STORAGE_KEY)).toBeNull();
  });
  it("shows the 503 banner naming the dependency, with no degraded data", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "k");
    api.setFetcherForTests(async () => jsonResponse({ detail: "embedding service unavailable" }, 503));
    render(<Page />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("embedding service unavailable");
    expect(screen.queryByText(/John Doe/)).toBeNull();
    expect(screen.queryByText("No clients.")).toBeNull();
  });
  it("renders chat answer and sources from gd-chat-001", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "k");
    const c = caseById(chatCases, "gd-chat-001"); const source = docResult(c.expected_source_ids[0], 0.95);
    const answer = `John Doe has a ${c.expected_answer_contains_any[1]} utility bill.`;
    api.setFetcherForTests(async (url: any) => String(url).includes("/chat") ? jsonResponse({ answer, sources: [source] }) : jsonResponse([]));
    render(<Page />);
    fireEvent.click(await screen.findByText("Chat"));
    fireEvent.change(screen.getByLabelText("Chat question"), { target: { value: c.question } });
    fireEvent.click(screen.getByText("Ask"));
    expect(await screen.findByText(answer)).toBeTruthy();
    expect(await screen.findByText(/Utility Bill - March 2024/)).toBeTruthy();
  });
  it("clears previously loaded clients, search, chat and detail data on 503", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "k");
    const c = goldenClient("11111111-1111-4111-8111-111111111111"); const clientRead = { ...c, vector_status: "ACTIVE" };
    const d = goldenDoc("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa");
    const docRead = { id: d.id, client_id: d.client_id, title: d.title, type: d.type, summary: d.summary, extracted_fields: d.extracted_fields, created_at: d.created_at, vector_status: "ACTIVE" };
    const chatCase = caseById(chatCases, "gd-chat-001"); const answer = `John Doe has a ${chatCase.expected_answer_contains_any[1]} utility bill.`;
    let down = false;
    api.setFetcherForTests(async (url: any) => {
      if (down) return jsonResponse({ detail: "embedding service unavailable" }, 503);
      const u = String(url);
      if (u.includes("/chat")) return jsonResponse({ answer, sources: [docResult(d.id, 0.95)] });
      if (u.includes("/search")) return jsonResponse([docResult(d.id, 0.91)]);
      if (u.includes(`/clients/${c.id}/documents`)) return jsonResponse([docRead]);
      if (u.includes(`/clients/${c.id}`)) return jsonResponse(clientRead);
      if (u.includes("/clients")) return jsonResponse([clientRead]);
      return jsonResponse([]);
    });
    render(<Page />);
    expect(await screen.findByText("Doe, John")).toBeTruthy();
    fireEvent.click(screen.getByText("Doe, John"));
    expect(await screen.findByText(/Utility Bill - March 2024/)).toBeTruthy();
    expect(screen.getByText("John Doe")).toBeTruthy();
    fireEvent.click(screen.getByText("Search"));
    fireEvent.change(screen.getByLabelText("Search query"), { target: { value: "utility bill" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Search" })[1]);
    expect(await screen.findByText(/Utility Bill - March 2024/)).toBeTruthy();
    fireEvent.click(screen.getByText("Chat"));
    fireEvent.change(screen.getByLabelText("Chat question"), { target: { value: chatCase.question } });
    fireEvent.click(screen.getByText("Ask"));
    expect(await screen.findByText(answer)).toBeTruthy();
    expect(screen.getByText(/Utility Bill - March 2024/)).toBeTruthy();
    down = true;
    fireEvent.click(screen.getByText("Clients"));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("embedding service unavailable");
    await waitFor(() => expect(screen.queryByText("Doe, John")).toBeNull());
    expect(screen.queryByText("No clients.")).toBeNull();
    expect(screen.queryByText("John Doe")).toBeNull();
    fireEvent.click(screen.getByText("Search"));
    expect(screen.queryByText(/Utility Bill - March 2024/)).toBeNull();
    fireEvent.click(screen.getByText("Chat"));
    expect(screen.queryByText(answer)).toBeNull();
    expect(screen.queryByText(/Utility Bill - March 2024/)).toBeNull();
  });
  it("renders the 409 create-client state with existing_id", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "k");
    const existingId = "11111111-1111-4111-8111-111111111111";
    api.setFetcherForTests(async (url: any, init: any) => init?.method === "POST" && String(url).includes("/clients")
      ? jsonResponse({ detail: "client with this email already exists", existing_id: existingId }, 409) : jsonResponse([]));
    render(<Page />);
    fireEvent.click(await screen.findByText("New client"));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "John" } });
    fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "Doe" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "john.doe@wealthplatform.com" } });
    fireEvent.click(screen.getByText("Create client"));
    const notice = await screen.findByText(/already exists/);
    expect(notice.textContent).toContain(existingId);
    expect(screen.getByLabelText("Email")).toBeTruthy();
  });
  it("renders the 200 duplicate document state", async () => {
    sessionStorage.setItem(api.API_KEY_STORAGE_KEY, "k");
    const c = goldenClient("11111111-1111-4111-8111-111111111111"); const clientRead = { ...c, vector_status: "ACTIVE" };
    const d = goldenDoc("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa");
    const docRead = { id: d.id, client_id: d.client_id, title: d.title, type: d.type, summary: d.summary, extracted_fields: d.extracted_fields, created_at: d.created_at, vector_status: "ACTIVE" };
    api.setFetcherForTests(async (url: any, init: any) => {
      const u = String(url);
      if (init?.method === "POST" && u.includes("/documents")) return jsonResponse({ ...d, duplicate: true }, 200);
      if (u.includes(`/clients/${c.id}/documents`)) return jsonResponse([docRead]);
      if (u.includes(`/clients/${c.id}`)) return jsonResponse(clientRead);
      if (u.includes("/clients")) return jsonResponse([clientRead]);
      return jsonResponse([]);
    });
    render(<Page />);
    fireEvent.click(await screen.findByText("Doe, John"));
    fireEvent.click(await screen.findByText("Add document"));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: d.title } });
    fireEvent.change(screen.getByLabelText("Content"), { target: { value: d.content } });
    fireEvent.click(screen.getByText("Add document"));
    const notice = await screen.findByText(/Duplicate document: already exists as/);
    expect(notice.textContent).toContain(d.id);
    expect(screen.getByRole("status").textContent).toContain(d.id);
  });
});
