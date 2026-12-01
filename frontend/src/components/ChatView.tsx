"use client";
// Chat view: answer with its source results listed under it.
import { useState } from "react";
import type { ChatResponse } from "../lib/types";
import ResultList from "./ResultList";
export default function ChatView({ response, error, onAsk }: { response: ChatResponse | null; error?: string; onAsk: (q: string) => void }) {
  const [question, setQuestion] = useState("");
  return (
    <section>
      <form onSubmit={(e) => { e.preventDefault(); onAsk(question); }}>
        <p className="prompt">$ chat</p>
        <label>Question<input aria-label="Chat question" value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
        <button type="submit">Ask</button>
      </form>
      {error ? <p role="alert" className="error">{error}</p> : null}
      {response ? (<div><p className="answer">{response.answer}</p><h3>Sources</h3><ResultList results={response.sources} /></div>) : null}
    </section>
  );
}
