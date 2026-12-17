"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";
import { toast } from "sonner";

type Delivery = {
  id: number;
  title: string;
  customer_id: number | null;
  customer_name: string | null;
  project_id: number | null;
  project_name: string | null;
  purchase_order_id: number | null;
  purchase_order_number: string | null;
  document_id: number | null;
  document_number: string | null;
  scheduled_date: string;
  delivered_date: string | null;
  status: string;
  inspection_status: string;
  inspection_scheduled_date: string | null;
  inspection_date: string | null;
  inspection_note: string | null;
  inspection_file_id: number | null;
  inspection_file_name: string | null;
  memo: string | null;
  is_delayed: boolean;
  inspection_overdue: boolean;
};
type Issue = { level: "error" | "warning" | "info"; message: string };
type Named = {
  id: number;
  name?: string;
  number?: string;
  filename?: string;
  customer_name?: string | null;
  supplier_name?: string;
};
type Choice = { id: number; label: string };

const statuses: Record<string, string> = {
  scheduled: "납품 예정",
  preparing: "준비 중",
  delivered: "납품 완료",
  cancelled: "취소",
};
const inspections: Record<string, string> = {
  not_required: "검수 불필요",
  scheduled: "검수 예정",
  in_progress: "검수 중",
  passed: "합격",
  failed: "불합격",
  reinspect: "재검수",
};
const flow: Record<string, string[]> = {
  not_required: ["scheduled"],
  scheduled: ["not_required", "in_progress", "passed", "failed"],
  in_progress: ["passed", "failed"],
  failed: ["reinspect"],
  reinspect: ["in_progress", "passed", "failed"],
  passed: [],
};
const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";

const labelOf = (item: Named) =>
  item.name ??
  (item.number
    ? [item.number, item.customer_name ?? item.supplier_name].filter(Boolean).join(" ")
    : (item.filename ?? ""));

function localDate() {
  const now = new Date();
  const local = now.getTime() - now.getTimezoneOffset() * 60000;
  return new Date(local).toISOString().slice(0, 10);
}

async function api(url: string, options?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(
      typeof result?.detail === "string" ? result.detail : "입력값을 확인해 주세요.",
    );
  }
  return response.json();
}

const post = (body?: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

const emptyForm = () => ({
  title: "",
  customer_id: "",
  project_id: "",
  purchase_order_id: "",
  document_id: "",
  scheduled_date: localDate(),
  inspection_required: true,
  inspection_scheduled_date: "",
  inspection_file_id: "",
  memo: "",
});

function Deliveries({ user }: { user: User }) {
  const canManage = user.role === "admin" || user.role === "executive";
  const [items, setItems] = useState<Delivery[]>([]);
  const [customers, setCustomers] = useState<Choice[]>([]);
  const [projects, setProjects] = useState<Choice[]>([]);
  const [orders, setOrders] = useState<Choice[]>([]);
  const [documents, setDocuments] = useState<Choice[]>([]);
  const [files, setFiles] = useState<Choice[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Delivery | null>(null);
  const [status, setStatus] = useState("");
  const [inspectionFilter, setInspectionFilter] = useState("");
  const [delayedOnly, setDelayedOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [checked, setChecked] = useState<{ id: number; ok: boolean; issues: Issue[] } | null>(null);
  const [inspecting, setInspecting] = useState<Delivery | null>(null);
  const [inspection, setInspection] = useState({ status: "", date: "", note: "", file_id: "" });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (status) params.set("status", status);
    if (inspectionFilter) params.set("inspection_status", inspectionFilter);
    if (delayedOnly) params.set("delayed", "true");
    api(`/api/deliveries?${params}`)
      .then(setItems)
      .catch(() => setMessage("목록을 불러오지 못했습니다."));
  }, [status, inspectionFilter, delayedOnly, offset, version]);

  useEffect(() => {
    const toChoices = (list: Named[]) => list.map((i) => ({ id: i.id, label: labelOf(i) }));
    Promise.all([
      api("/api/customers?limit=100"),
      api("/api/projects?limit=100"),
      api("/api/purchase-orders?limit=100"),
      api("/api/documents?kind=delivery&limit=100"),
      api("/api/files?category=inspection&limit=100"),
    ])
      .then(([c, p, o, d, f]) => {
        setCustomers(toChoices(c));
        setProjects(toChoices(p));
        setOrders(toChoices(o));
        setDocuments(toChoices(d));
        setFiles(toChoices(f));
      })
      .catch(() => setMessage("선택 목록을 불러오지 못했습니다."));
  }, [version]);

  const refresh = () => setVersion((v) => v + 1);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch {
      // 서버 오류는 토스트로 이미 안내됨
    } finally {
      setBusy(false);
    }
  }

  function resetForm() {
    setForm(emptyForm());
    setEditing(null);
  }

  function startEdit(item: Delivery) {
    setForm({
      title: item.title,
      customer_id: String(item.customer_id ?? ""),
      project_id: String(item.project_id ?? ""),
      purchase_order_id: String(item.purchase_order_id ?? ""),
      document_id: String(item.document_id ?? ""),
      scheduled_date: item.scheduled_date,
      inspection_required: item.inspection_status !== "not_required",
      inspection_scheduled_date: item.inspection_scheduled_date ?? "",
      inspection_file_id: String(item.inspection_file_id ?? ""),
      memo: item.memo ?? "",
    });
    setEditing(item);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const optional = (value: string) => (value ? Number(value) : null);
    const body = {
      title: form.title,
      customer_id: optional(form.customer_id),
      project_id: optional(form.project_id),
      purchase_order_id: optional(form.purchase_order_id),
      document_id: optional(form.document_id),
      scheduled_date: form.scheduled_date,
      inspection_required: form.inspection_required,
      inspection_scheduled_date: form.inspection_scheduled_date || null,
      inspection_file_id: optional(form.inspection_file_id),
      memo: form.memo || null,
    };
    run(async () => {
      const url = editing ? `/api/deliveries/${editing.id}` : "/api/deliveries";
      await api(url, { ...post(body), method: editing ? "PUT" : "POST" });
      resetForm();
      refresh();
    });
  }

  const deliver = (item: Delivery) =>
    run(async () => {
      const date = window.prompt("납품 완료일 (YYYY-MM-DD)", localDate());
      if (date === null) return;
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
        toast.error("납품 완료일 형식이 올바르지 않습니다. 예: 2026-12-16");
        return;
      }
      if (date > localDate()) {
        toast.error("납품 완료일에는 미래 날짜를 입력할 수 없습니다.");
        return;
      }
      await api(`/api/deliveries/${item.id}/deliver`, post({ delivered_date: date }));
      toast.success("납품 완료로 기록했습니다.");
      refresh();
    });

  const change = (item: Delivery, path: string, body?: unknown, ask?: string) =>
    run(async () => {
      if (ask && !window.confirm(ask)) return;
      await api(`/api/deliveries/${item.id}/${path}`, post(body));
      refresh();
    });

  const verify = (item: Delivery) =>
    run(async () => {
      const result = await api(`/api/checks/deliveries/${item.id}`);
      setChecked({ id: item.id, ...result });
    });

  function openInspection(item: Delivery) {
    setInspecting(item);
    setInspection({ status: flow[item.inspection_status][0] ?? "", date: "", note: "", file_id: "" });
  }

  function submitInspection(event: FormEvent) {
    event.preventDefault();
    if (!inspecting) return;
    if (!inspection.status) {
      toast.error("검수 상태를 선택하세요.");
      return;
    }
    const needsDate = inspection.status === "passed" || inspection.status === "failed";
    if (needsDate && !inspection.date) {
      toast.error("검수일을 입력하세요. 합격·불합격은 검수일이 필요합니다.");
      return;
    }
    const hasFile = Boolean(inspection.file_id) || inspecting.inspection_file_id !== null;
    run(async () => {
      await api(
        `/api/deliveries/${inspecting.id}/inspection`,
        post({
          status: inspection.status,
          inspection_date: inspection.date || null,
          note: inspection.note || null,
          file_id: inspection.file_id ? Number(inspection.file_id) : null,
        }),
      );
      toast.success("검수 결과를 기록했습니다.");
      if (inspection.status === "passed" && !hasFile) {
        toast.warning("검수확인서 파일이 아직 연결되지 않았습니다. '서류 점검'에서 누락으로 표시됩니다.");
      }
      setInspecting(null);
      refresh();
    });
  }

  const select = (
    label: string,
    key: "customer_id" | "project_id" | "purchase_order_id" | "document_id" | "inspection_file_id",
    list: Choice[],
  ) => (
    <label className="space-y-1">
      <span>{label}</span>
      <select value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className={inputStyle}>
        <option value="">선택 안 함</option>
        {list.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
      </select>
    </label>
  );

  return (
    <>

      <form onSubmit={handleSubmit} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-3">
        {editing && <p className="font-semibold sm:col-span-2 xl:col-span-3">수정 중: {editing.title}</p>}
        <label className="space-y-1">
          <span>납품 건명</span>
          <input required maxLength={200} value={form.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })} className={inputStyle} />
        </label>
        <label className="space-y-1">
          <span>납품 예정일</span>
          <input type="date" required value={form.scheduled_date}
            onChange={(e) => setForm({ ...form, scheduled_date: e.target.value })} className={inputStyle} />
        </label>
        <label className="space-y-1">
          <span>검수 예정일</span>
          <input type="date" value={form.inspection_scheduled_date}
            onChange={(e) => setForm({ ...form, inspection_scheduled_date: e.target.value })} className={inputStyle} />
        </label>
        {select("고객사", "customer_id", customers)}
        {select("프로젝트", "project_id", projects)}
        {select("연결 발주서", "purchase_order_id", orders)}
        {select("연결 납품서", "document_id", documents)}
        {select("검수확인서 파일", "inspection_file_id", files)}
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={form.inspection_required}
            onChange={(e) => setForm({ ...form, inspection_required: e.target.checked })} />
          검수 필요
        </label>
        <label className="space-y-1 sm:col-span-2 xl:col-span-3">
          <span>메모</span>
          <input maxLength={2000} value={form.memo}
            onChange={(e) => setForm({ ...form, memo: e.target.value })} className={inputStyle} />
        </label>
        <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
          <button type="submit" disabled={busy} className={primaryStyle}>
            {editing ? "수정 저장" : "납품 건 등록"}
          </button>
          {editing && <button type="button" onClick={resetForm} className={buttonStyle}>취소</button>}
        </div>
        <p className="text-xs text-slate-500 sm:col-span-2 xl:col-span-3">
          검수확인서는 &quot;첨부·세금계산서&quot; 화면에서 구분을 &quot;검수확인서&quot;로 올린 파일만 선택할 수 있습니다.
        </p>
      </form>

      <div className="flex flex-wrap items-center gap-2 text-sm">
        <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">전체 납품 상태</option>
          {Object.entries(statuses).map(([v, l]) => (<option key={v} value={v}>{l}</option>))}
        </select>
        <select value={inspectionFilter} onChange={(e) => { setInspectionFilter(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">전체 검수 상태</option>
          {Object.entries(inspections).map(([v, l]) => (<option key={v} value={v}>{l}</option>))}
        </select>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={delayedOnly}
            onChange={(e) => { setDelayedOnly(e.target.checked); setOffset(0); }} />
          납품 지연만
        </label>
      </div>

      {items.map((item) => (
        <article key={item.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">
            {item.title}{" "}
            {item.is_delayed && <span className="text-red-600">⚠ 납품 지연</span>}{" "}
            {item.inspection_overdue && <span className="text-red-600">⚠ 검수 지연</span>}
          </h2>
          <p className="text-slate-600">
            {statuses[item.status]} · 예정 {item.scheduled_date}
            {item.delivered_date && ` · 완료 ${item.delivered_date}`}
            {" · "}{inspections[item.inspection_status]}
            {item.inspection_date && ` (${item.inspection_date})`}
            {item.customer_name && ` · ${item.customer_name}`}
            {item.project_name && ` · ${item.project_name}`}
          </p>
          <p className="text-slate-500">
            발주서 {item.purchase_order_number ?? "-"} · 납품서 {item.document_number ?? "-"} · 검수확인서{" "}
            {item.inspection_file_name ?? "-"}
            {item.inspection_note && ` · 검수 메모: ${item.inspection_note}`}
          </p>
          <div className="flex flex-wrap gap-2">
            {item.status !== "cancelled" && (
              <button onClick={() => startEdit(item)} className={buttonStyle}>수정</button>
            )}
            {(item.status === "scheduled" || item.status === "preparing") && (
              <>
                <button disabled={busy} onClick={() => deliver(item)} className={buttonStyle}>납품 완료 기록</button>
                <button disabled={busy} onClick={() =>
                  change(item, "status", { status: item.status === "scheduled" ? "preparing" : "scheduled" })}
                  className={buttonStyle}>
                  {item.status === "scheduled" ? "준비 중으로" : "예정으로"}
                </button>
                {canManage && (
                  <button disabled={busy} onClick={() => change(item, "cancel", undefined, "이 납품 건을 취소할까요?")}
                    className={`${buttonStyle} text-red-600`}>취소</button>
                )}
              </>
            )}
            {flow[item.inspection_status].length > 0 && item.status !== "cancelled" && (
              <button onClick={() => openInspection(item)} className={buttonStyle}>검수 결과 기록</button>
            )}
            <button disabled={busy} onClick={() => verify(item)} className={buttonStyle}>서류 점검</button>
          </div>

          {checked?.id === item.id && (
            <div className="space-y-1">
              {checked.ok && <p className="text-green-700">누락·오류는 없습니다.</p>}
              <ul className="space-y-1">
                {checked.issues.map((issue, i) => (
                  <li
                    key={i}
                    className={
                      issue.level === "error"
                        ? "text-red-600"
                        : issue.level === "info"
                          ? "text-blue-700"
                          : "text-amber-700"
                    }
                  >
                    [{issue.level === "error" ? "오류" : issue.level === "info" ? "안내" : "확인"}]{" "}
                    {issue.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {inspecting?.id === item.id && (
            <form onSubmit={submitInspection} className="grid gap-2 rounded-lg border border-slate-200 p-3 sm:grid-cols-2">
              <label className="space-y-1">
                <span>검수 상태</span>
                <select value={inspection.status} onChange={(e) => setInspection({ ...inspection, status: e.target.value })} className={inputStyle}>
                  {flow[item.inspection_status].map((v) => (<option key={v} value={v}>{inspections[v]}</option>))}
                </select>
              </label>
              <label className="space-y-1">
                <span>검수일 (합격·불합격은 필수)</span>
                <input type="date" value={inspection.date}
                  onChange={(e) => setInspection({ ...inspection, date: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1">
                <span>검수확인서 파일</span>
                <select value={inspection.file_id} onChange={(e) => setInspection({ ...inspection, file_id: e.target.value })} className={inputStyle}>
                  <option value="">선택 안 함</option>
                  {files.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
                </select>
              </label>
              <label className="space-y-1">
                <span>검수 메모</span>
                <input maxLength={1000} value={inspection.note}
                  onChange={(e) => setInspection({ ...inspection, note: e.target.value })} className={inputStyle} />
              </label>
              <div className="flex gap-2 sm:col-span-2">
                <button type="submit" disabled={busy} className={primaryStyle}>기록</button>
                <button type="button" onClick={() => setInspecting(null)} className={buttonStyle}>닫기</button>
              </div>
            </form>
          )}
        </article>
      ))}
      {items.length === 0 && <p className="text-sm text-slate-500">표시할 납품 건이 없습니다.</p>}

      <div className="flex gap-2">
        <button onClick={() => setOffset(offset - PAGE_SIZE)} disabled={offset === 0} className={buttonStyle}>이전</button>
        <button onClick={() => setOffset(offset + PAGE_SIZE)} disabled={items.length < PAGE_SIZE} className={buttonStyle}>다음</button>
      </div>
    </>
  );
}

export default function DeliveriesPage() {
  return (
    <AppShell title="납품·검수">{(user) => <Deliveries user={user} />}</AppShell>
  );
}