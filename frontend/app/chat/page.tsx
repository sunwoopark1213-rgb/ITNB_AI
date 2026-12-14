"use client";

import { FormEvent, useState } from "react";
import AppShell from "../../components/AppShell";

type Message = { from: "me" | "ai"; text: string };
const examples = ["지연 업무", "오늘 일정", "진행 프로젝트", "미회신 메일", "견적 현황"];

function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(question: string) {
    if (!question.trim() || busy) return;
    setBusy(true);
    setInput("");
    setMessages((list) => [...list, { from: "me", text: question }]);
    let text = "답변하지 못했습니다. 다시 시도해 주세요.";
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (response.ok) text = (await response.json()).text;
    } catch {
      // 기본 오류 문구 사용
    }
    setMessages((list) => [...list, { from: "ai", text }]);
    setBusy(false);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    send(input);
  }

  return (
    <div className="max-w-3xl space-y-4">
      <p className="text-xs text-slate-500">
        DEMO AI (키워드 규칙) · 대화는 저장되지 않습니다.
      </p>
      <div className="flex flex-wrap gap-2">
        {examples.map((example) => (
          <button
            key={example}
            onClick={() => send(example)}
            className="rounded-full border border-slate-300 bg-white px-3 py-1 text-sm"
          >
            {example}
          </button>
        ))}
      </div>
      {messages.map((message, index) => (
        <p
          key={index}
          className={`whitespace-pre-wrap rounded-2xl p-4 text-sm ${
            message.from === "me" ? "bg-blue-700 text-white" : "bg-white shadow-sm"
          }`}
        >
          {message.text}
        </p>
      ))}
      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          value={input}
          maxLength={500}
          onChange={(e) => setInput(e.target.value)}
          placeholder="질문을 입력하세요"
          className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2"
        />
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50"
        >
          보내기
        </button>
      </form>
    </div>
  );
}

export default function ChatPage() {
  return <AppShell title="AI 챗봇">{() => <Chat />}</AppShell>;
}