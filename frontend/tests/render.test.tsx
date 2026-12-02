// Rendering tests built from golden gd-search-001/002 and gd-chat-001 fixtures.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Banner from "../src/components/Banner";
import ChatView from "../src/components/ChatView";
import ResultList from "../src/components/ResultList";
import SearchView from "../src/components/SearchView";
import { caseById, chatCases, clientResult, docResult, searchCases } from "./fixtures";
describe("search rendering", () => {
  it("renders mixed client/document results with kind and score (gd-search-001/002)", () => {
    const s1 = caseById(searchCases, "gd-search-001"); const s2 = caseById(searchCases, "gd-search-002");
    const results = [clientResult(s1.expected_top.id, 0.99), docResult(s2.must_include, 0.91)];
    render(<ResultList results={results as any} />);
    expect(screen.getByText("client")).toBeTruthy(); expect(screen.getByText("document")).toBeTruthy();
    expect(screen.getAllByText(/John Doe/).length).toBeGreaterThan(0); expect(screen.getByText(/John Doe · utility_bill/)).toBeTruthy();
    expect(screen.getByText(/Utility Bill - March 2024/)).toBeTruthy();
    expect(screen.getByText(/score 0\.990/)).toBeTruthy(); expect(screen.getByText(/score 0\.910/)).toBeTruthy();
    expect(screen.getByText(s1.expected_top.id)).toBeTruthy(); expect(screen.getByText(s2.must_include)).toBeTruthy();
  });
  it("shows only the top 5 search results in the search view", async () => {
    const ids = ["aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "dddddddd-dddd-4ddd-8ddd-dddddddddddd", "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee", "ffffffff-ffff-4fff-8fff-ffffffffffff", "12121212-1212-4121-8121-121212121212"];
    const results = ids.map((id, i) => docResult(id, 0.99 - i * 0.01));
    const { container } = render(<SearchView onSearch={async () => results as any} />);
    fireEvent.change(screen.getByLabelText("Search query"), { target: { value: "address proof" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await screen.findByText(/Utility Bill - March 2024/);
    expect(container.querySelectorAll(".result")).toHaveLength(5);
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
