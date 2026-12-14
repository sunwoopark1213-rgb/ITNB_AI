"use client";

import { useState } from "react";

type Analysis = {
  summary: string;
  category: string;
  is_important: boolean;
  needs_reply: boolean;
  suspicious: boolean;
};

const categories: Record<string, string> = {
  quote: "견적",
  billing: "정산·세금",
  general: "일반",
};
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:opacity-40";

export default function AiPanel({
  mail,
  onUpdate,
}: {
  mail: { id: number; draft: string | null; needs_reply: boolean };
  onUpdate: (data: Record<string, unknown>) => void;
}) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [draft, setDraft] = useState(mail.draft ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function ask(action: "analyze" | "draft") {
    setError("");
    setBusy(true);
    try {
      const response = await fetch(`/api/emails/${mail.id}/${action}`, {
        method: "POST",
      });
      if (!response.ok) throw new Error("ai failed");
      const result = await response.json();
      if (action === "analyze") setAnalysis(result);
      else setDraft(result.draft);
    } catch {
      setError("AI 기능을 실행하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3 border-t border-slate-200 pt-3">
      <p className="text-xs text-slate-500">DEMO AI (키워드 규칙)</p>
      <div className="flex flex-wrap gap-2">
        <button onClick={() => ask("analyze")} disabled={busy} className={buttonStyle}>
          요약·분류 제안
        </button>
        <button onClick={() => ask("draft")} disabled={busy} className={buttonStyle}>
          답장 초안 만들기
        </button>
        {mail.needs_reply && (
          <button onClick={() => onUpdate({ needs_reply: false })} className={buttonStyle}>
            회신 완료 표시
          </button>
        )}
      </div>
      {error && <p className="text-red-600">{error}</p>}

      {analysis && (
        <div className="space-y-2 rounded-lg bg-slate-50 p-3">
          {analysis.suspicious && (
            <p className="font-semibold text-red-600">
              주의: 의심스러운 지시 문구가 있습니다.
            </p>
          )}
          <p>{analysis.summary}</p>
          <p>
            분류: {categories[analysis.category]} · 중요:{" "}
            {analysis.is_important ? "예" : "아니오"} · 회신 필요:{" "}
            {analysis.needs_reply ? "예" : "아니오"}
          </p>
          <button
            onClick={() =>
              onUpdate({
                category: analysis.category,
                is_important: analysis.is_important,
                needs_reply: analysis.needs_reply,
              })
            }
            className={buttonStyle}
          >
            제안 적용
          </button>
        </div>
      )}

      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        rows={7}
        maxLength={10000}
        placeholder="답장 초안 (발송되지 않습니다)"
        className="w-full rounded-lg border border-slate-300 p-3"
      />
      <button onClick={() => onUpdate({ draft })} className={buttonStyle}>
        초안 저장
      </button>
    </section>
  );
}