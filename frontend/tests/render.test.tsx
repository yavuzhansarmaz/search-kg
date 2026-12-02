// Rendering tests built from golden gd-search-001/002 and gd-chat-001 fixtures.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Banner from "../src/components/Banner";
import ChatView from "../src/components/ChatView";
import ResultList from "../src/components/ResultList";
import { caseById, chatCases, clientResult, docResult, searchCases } from "./fixtures";
describe("search rendering", () => {
  it("renders mixed client/document results with kind and score (gd-search-001/002)", () => {
    const s1 = caseById(searchCases, "gd-search-001"); const s2 = caseById(searchCases, "gd-search-002");
    const results = [clientResult(s1.expected_top.id, 0.99), docResult(s2.must_include, 0.91)];
    render(<ResultList results={results as any} />);
    expect(screen.getByText("client")).toBeTruthy(); expect(screen.getByText("document")).toBeTruthy();
    expect(screen.getAllByText(/John Doe/).length).toBeGreaterThan(0); expect(screen.getByText(/Utility Bill - March 2024/)).toBeTruthy();
    expect(screen.getByText(/score 0\.990/)).toBeTruthy(); expect(screen.getByText(/score 0\.910/)).toBeTruthy();
    expect(screen.getByText(s1.expected_top.id)).toBeTruthy(); expect(screen.getByText(s2.must_include)).toBeTruthy();
  });
  it("renders the 503 banner naming the dependency", () => {
    render(<Banner detail="embedding service unavailable" />);
    expect(screen.getByRole("alert").textContent).toContain("embedding service unavailable");
  });
  it("renders chat answer with sources under it (gd-chat-001)", () => {
    const c = caseById(chatCases, "gd-chat-001"); const sourceId = c.expected_source_ids[0];
    const answer = `John Doe has a ${c.expected_answer_contains_any[1]} utility bill for 12 Baker Street.`;
    render(<ChatView response={{ answer, sources: [docResult(sourceId, 0.95)] as any }} onAsk={async () => ({ answer, sources: [] })} />);
    expect(screen.getByText(answer)).toBeTruthy(); expect(screen.getByText("Sources")).toBeTruthy();
    expect(screen.getByText(/Utility Bill - March 2024/)).toBeTruthy(); expect(screen.getByText(sourceId)).toBeTruthy();
  });
});
