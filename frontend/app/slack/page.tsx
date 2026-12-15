"use client";

import { useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

function Slack({ user }: { user: User }) {
  const [briefing, setBriefing] = useState<{
    text: string;
    slack_enabled: boolean;
  } | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/api/briefing", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("load failed");
        setBriefing(await response.json());
      })
      .catch(() => setMessage("브리핑을 불러오지 못했습니다."));
  }, []);

  async function send() {
    if (!window.confirm("Slack 채널로 브리핑을 보낼까요?")) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/briefing/send", { method: "POST" });
      setMessage(response.ok ? "보냈습니다." : "보내지 못했습니다.");
    } catch {
      setMessage("서버에 연결할 수 없습니다.");
    }
    setBusy(false);
  }

  const canSend = user.role !== "staff" && briefing?.slack_enabled;

  return (
    <div className="max-w-2xl space-y-3 text-sm">
      {briefing && (
        <>
          <p>Slack 연동: {briefing.slack_enabled ? "켜짐" : "꺼짐"}</p>
          <pre className="whitespace-pre-wrap rounded-2xl bg-white p-5 font-sans shadow-sm">
            {briefing.text}
          </pre>
        </>
      )}
      <button
        onClick={send}
        disabled={!canSend || busy}
        className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
      >
        지금 보내기
      </button>
      {message && <p>{message}</p>}
    </div>
  );
}

export default function SlackPage() {
  return (
    <AppShell title="Slack 알림">{(user) => <Slack user={user} />}</AppShell>
  );
}