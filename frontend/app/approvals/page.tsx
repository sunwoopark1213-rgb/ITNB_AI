"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Approval = {
  id: number;
  title: string;
  content: string;
  amount: number | null;
  status: string;
  requester_id: number;
  requester_name: string | null;
  approver_id: number;
  approver_name: string | null;
  document_number: string | null;
  events: {
    actor_name: string | null;
    action: string;
    comment: string;
    created_at: string;
  }[];
};
type Option = { id: number; name?: string; number?: string };

const statuses: Record<string, string> = {
  pending: "대기",
  approved: "승인",
  rejected: "반려",
  cancelled: "취소",
};
const actions: Record<string, string> = {
  request: "요청",
  approve: "승인",
  reject: "반려",
  cancel: "취소",
};
const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";

function Approvals({ user }: { user: User }) {
  const [items, setItems] = useState<Approval[]>([]);
  const [approvers, setApprovers] = useState<Option[]>([]);
  const [documents, setDocuments] = useState<Option[]>([]);
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE),
      offset: String(offset),
    });
    if (status) params.set("status", status);
    try {
      const response = await fetch(`/api/approvals?${params}`, {
        cache: "no-store",
      });
      if (!response.ok) throw new Error("load failed");
      setItems(await response.json());
    } catch {
      setError("목록을 불러오지 못했습니다.");
    }
  }, [status, offset]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    Promise.all(
      ["/api/approvals/approvers", "/api/documents?limit=100"].map(async (url) => {
        const response = await fetch(url, { cache: "no-store" });
        if (!response.ok) throw new Error("load failed");
        return response.json();
      }),
    )
      .then(([a, d]) => {
        setApprovers(a);
        setDocuments(d);
      })
      .catch(() => setError("선택 목록을 불러오지 못했습니다."));
  }, []);

  async function post(url: string, body: unknown) {
    setError("");
    setBusy(true);
    let ok = false;
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      ok = response.ok;
      if (!ok) {
        const result = await response.json().catch(() => null);
        setError(
          typeof result?.detail === "string"
            ? result.detail
            : "입력값을 확인해 주세요.",
        );
      }
      await load();
    } catch {
      setError("서버에 연결할 수 없습니다.");
    }
    setBusy(false);
    return ok;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const optional = (key: string) =>
      data.get(key) ? Number(data.get(key)) : null;
    const ok = await post("/api/approvals", {
      title: data.get("title"),
      content: data.get("content"),
      approver_id: Number(data.get("approver_id")),
      amount: optional("amount"),
      document_id: optional("document_id"),
    });
    if (ok) form.reset();
  }

  async function decide(item: Approval, action: "approve" | "reject" | "cancel") {
    const comment =
      action === "reject"
        ? window.prompt("반려 사유를 입력하세요.")
        : window.confirm(`결재 #${item.id} ${actions[action]}할까요?`)
          ? ""
          : null;
    if (comment === null) return;
    await post(`/api/approvals/${item.id}/${action}`, { comment });
  }

  return (
    <>
      {error && <p className="text-sm text-red-600">{error}</p>}

      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2"
      >
        <label>
          제목
          <input name="title" required maxLength={200} className={inputStyle} />
        </label>
        <label>
          결재자
          <select name="approver_id" required className={inputStyle}>
            <option value="">선택</option>
            {approvers.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          금액
          <input type="number" name="amount" min={0} className={inputStyle} />
        </label>
        <label>
          연결 문서
          <select name="document_id" className={inputStyle}>
            <option value="">선택 안 함</option>
            {documents.map((d) => (
              <option key={d.id} value={d.id}>
                {d.number}
              </option>
            ))}
          </select>
        </label>
        <label className="sm:col-span-2">
          내용
          <textarea name="content" required maxLength={5000} rows={4} className={inputStyle} />
        </label>
        <div>
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
          >
            결재 요청
          </button>
        </div>
      </form>

      <select
        value={status}
        onChange={(e) => {
          setStatus(e.target.value);
          setOffset(0);
        }}
        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">전체 상태</option>
        {Object.entries(statuses).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>

      {items.map((item) => (
        <article key={item.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">
            #{item.id} [{statuses[item.status]}] {item.title}
          </h2>
          <p className="text-slate-500">
            {item.requester_name} → {item.approver_name}
            {item.amount !== null && ` · ${item.amount.toLocaleString("ko-KR")}원`}
            {item.document_number && ` · ${item.document_number}`}
          </p>
          <p className="whitespace-pre-wrap break-words">{item.content}</p>
          <ul className="text-slate-500">
            {item.events.map((event, index) => (
              <li key={index}>
                {new Date(event.created_at).toLocaleString("ko-KR")} · {event.actor_name}{" "}
                {actions[event.action]} {event.comment}
              </li>
            ))}
          </ul>
          {item.status === "pending" && (
            <div className="flex gap-2">
              {item.approver_id === user.id && (
                <>
                  <button disabled={busy} onClick={() => decide(item, "approve")} className={buttonStyle}>
                    승인
                  </button>
                  <button disabled={busy} onClick={() => decide(item, "reject")} className={`${buttonStyle} text-red-600`}>
                    반려
                  </button>
                </>
              )}
              {item.requester_id === user.id && (
                <button disabled={busy} onClick={() => decide(item, "cancel")} className={buttonStyle}>
                  요청 취소
                </button>
              )}
            </div>
          )}
        </article>
      ))}
      {items.length === 0 && <p className="text-sm text-slate-500">결재가 없습니다.</p>}

      <div className="flex gap-2">
        <button onClick={() => setOffset(offset - PAGE_SIZE)} disabled={offset === 0} className={buttonStyle}>
          이전
        </button>
        <button onClick={() => setOffset(offset + PAGE_SIZE)} disabled={items.length < PAGE_SIZE} className={buttonStyle}>
          다음
        </button>
      </div>
    </>
  );
}

export default function ApprovalsPage() {
  return (
    <AppShell title="결재 관리">{(user) => <Approvals user={user} />}</AppShell>
  );
}