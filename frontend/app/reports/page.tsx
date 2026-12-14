"use client";

import { useState } from "react";
import AppShell from "../../components/AppShell";

function Reports() {
  const [report, setReport] = useState("");
  const [error, setError] = useState("");

  async function create() {
    setError("");
    try {
      const response = await fetch("/api/reports/weekly", { cache: "no-store" });
      if (!response.ok) throw new Error("report failed");
      setReport((await response.json()).text);
    } catch {
      setError("보고서를 만들지 못했습니다.");
    }
  }

  function download() {
    const url = URL.createObjectURL(
      new Blob([report], { type: "text/plain;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "weekly-report.txt";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="max-w-3xl space-y-3">
      <div className="flex gap-2">
        <button
          onClick={create}
          className="rounded-lg bg-blue-700 px-4 py-2 text-sm text-white"
        >
          주간 보고서 만들기
        </button>
        {report && (
          <button
            onClick={download}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm"
          >
            내려받기
          </button>
        )}
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {report && (
        <textarea
          value={report}
          onChange={(e) => setReport(e.target.value)}
          rows={25}
          className="w-full rounded-2xl border border-slate-200 bg-white p-4 text-sm"
        />
      )}
    </div>
  );
}

export default function ReportsPage() {
  return <AppShell title="AI 보고서·브리핑">{() => <Reports />}</AppShell>;
}