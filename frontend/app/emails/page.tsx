"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import AppShell from "../../components/AppShell";
import AiPanel from "../../components/AiPanel";

type Mail = {
  id: number;
  sender_name: string;
  sender_address: string;
  subject: string;
  received_at: string | null;
  attachment_names: string[];
  customer_name: string | null;
  category: string;
  is_important: boolean;
};
type Detail = Mail & { body: string; draft: string | null; needs_reply: boolean };

const categories: Record<string, string> = {
  quote: "견적",
  billing: "정산·세금",
  general: "일반",
  other: "미분류",
};
const PAGE_SIZE = 20;
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:opacity-40";

function Emails() {
  const router = useRouter();
  const [mails, setMails] = useState<Mail[]>([]);
  const [selected, setSelected] = useState<Detail | null>(null);
  const [filter, setFilter] = useState("");
  const [unanswered, setUnanswered] = useState(false);
  const [offset, setOffset] = useState(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const request = useCallback(
    async (url: string, options?: RequestInit) => {
      const response = await fetch(url, { cache: "no-store", ...options });
      if (response.status === 401) router.replace("/login");
      if (!response.ok) {
        const result = await response.json().catch(() => null);
        throw new Error(
          typeof result?.detail === "string"
            ? result.detail
            : "처리하지 못했습니다.",
        );
      }
      return response.json();
    },
    [router],
  );

  const load = useCallback(async () => {
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE),
      offset: String(offset),
    });
    if (filter) params.set("category", filter);
    if (unanswered) params.set("needs_reply", "true");
    try {
      setMails(await request(`/api/emails?${params}`));
    } catch {
      setMessage("목록을 불러오지 못했습니다.");
    }
  }, [filter, unanswered, offset, request]);

  useEffect(() => {
    load();
  }, [load]);

  async function run(action: () => Promise<void>) {
    setMessage("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "처리하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  const sync = () =>
    run(async () => {
      const result = await request("/api/emails/sync", { method: "POST" });
      await load();
      setMessage(`새 메일 ${result.new}건, 실패 ${result.failed}건`);
    });

  const open = (id: number) =>
    run(async () => setSelected(await request(`/api/emails/${id}`)));

  const update = (data: Record<string, unknown>) =>
    run(async () => {
      if (!selected) return;
      setSelected(
        await request(`/api/emails/${selected.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }),
      );
      await load();
    });

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <button
          onClick={sync}
          disabled={busy}
          className="rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50"
        >
          {busy ? "처리 중..." : "메일 가져오기"}
        </button>
        <select
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            setOffset(0);
            setSelected(null);
          }}
          className={buttonStyle}
        >
          <option value="">전체 분류</option>
          {Object.entries(categories).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1 text-sm">
          <input
            type="checkbox"
            checked={unanswered}
            onChange={(e) => {
              setUnanswered(e.target.checked);
              setOffset(0);
              setSelected(null);
            }}
          />
          미회신만
        </label>
        {message && <p className="text-sm text-slate-700">{message}</p>}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <div className="space-y-2">
          {mails.map((mail) => (
            <button
              key={mail.id}
              onClick={() => open(mail.id)}
              className={`block w-full rounded-xl bg-white p-4 text-left text-sm shadow-sm ${
                selected?.id === mail.id ? "ring-2 ring-blue-700" : ""
              }`}
            >
              <p className="font-semibold">
                {mail.is_important && "★ "}
                {mail.subject || "(제목 없음)"}
              </p>
              <p className="text-slate-500">
                {mail.sender_name || mail.sender_address}
                {mail.customer_name && ` · ${mail.customer_name}`}
                {` · ${categories[mail.category]}`}
                {mail.attachment_names.length > 0 && " · 첨부"}
              </p>
            </button>
          ))}
          {mails.length === 0 && (
            <p className="text-sm text-slate-500">표시할 메일이 없습니다.</p>
          )}
          <div className="flex gap-2">
            <button
              onClick={() => setOffset(offset - PAGE_SIZE)}
              disabled={offset === 0}
              className={buttonStyle}
            >
              이전
            </button>
            <button
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={mails.length < PAGE_SIZE}
              className={buttonStyle}
            >
              다음
            </button>
          </div>
        </div>

        {selected && (
          <article className="min-w-0 space-y-3 self-start rounded-2xl bg-white p-5 text-sm shadow-sm">
            <h2 className="text-lg font-semibold">{selected.subject}</h2>
            <p className="break-all text-slate-500">
              {selected.sender_name} &lt;{selected.sender_address}&gt;
              <br />
              {selected.received_at &&
                new Date(selected.received_at).toLocaleString("ko-KR")}
            </p>
            <div className="flex gap-2">
              <select
                value={selected.category}
                onChange={(e) => update({ category: e.target.value })}
                className={buttonStyle}
              >
                {Object.entries(categories).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
              <button
                onClick={() => update({ is_important: !selected.is_important })}
                className={buttonStyle}
              >
                {selected.is_important ? "★ 중요 해제" : "☆ 중요 표시"}
              </button>
            </div>
            <p className="whitespace-pre-wrap break-words">{selected.body}</p>
            {selected.attachment_names.map((name, index) => (
              <a
                key={index}
                href={`/api/emails/${selected.id}/attachments/${index}`}
                className="block text-blue-700 underline"
              >
                {name}
              </a>
            ))}
            <AiPanel key={selected.id} mail={selected} onUpdate={update} />
          </article>
        )}
      </div>
    </>
  );
}

export default function EmailsPage() {
  return <AppShell title="이메일 AI 관리">{() => <Emails />}</AppShell>;
}