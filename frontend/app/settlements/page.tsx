"use client";

import { FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import AppShell, { User } from "../../components/AppShell";

type Tx = {
  id: number;
  tx_date: string;
  direction: "deposit" | "withdrawal";
  amount: number;
  counterparty: string;
  settlement_id: number | null;
  settlement_title: string | null;
  evidence_file_id: number | null;
  evidence_file_name: string | null;
  memo: string | null;
};
type Settlement = {
  id: number;
  kind: "receivable" | "payable";
  title: string;
  customer_id: number | null;
  supplier_id: number | null;
  counterparty_name: string;
  document_id: number | null;
  document_number: string | null;
  purchase_order_id: number | null;
  purchase_order_number: string | null;
  invoice_file_id: number | null;
  invoice_file_name: string | null;
  amount: number;
  paid_amount: number;
  outstanding: number;
  state: string;
  is_overdue: boolean;
  due_date: string | null;
  status: string;
  memo: string | null;
  transactions?: Tx[];
};
type KindSummary = { count: number; amount: number; paid: number; outstanding: number; overdue_outstanding: number };
type Summary = {
  as_of: string;
  source: string;
  receivable: KindSummary;
  payable: KindSummary;
  aging: { label: string; count: number; outstanding: number }[];
  top_receivables: { name: string; outstanding: number; overdue: number }[];
};
type Issue = { level: "error" | "warning" | "info"; message: string };
type Choice = { id: number; label: string };

const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";
const won = (value: number) => `${value.toLocaleString("ko-KR")}원`;
const stateNames: Record<string, Record<string, string>> = {
  receivable: { unpaid: "미입금", partial: "일부 입금", paid: "입금 완료", cancelled: "취소" },
  payable: { unpaid: "미지급", partial: "일부 지급", paid: "지급 완료", cancelled: "취소" },
};

function localDate() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

async function api(url: string, options?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) throw new Error("request failed");
  return response.status === 204 ? null : response.json();
}

const send = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

const parseMoney = (text: string) => {
  const cleaned = text.replace(/[,\s원]/g, "");
  return /^\d{1,13}$/.test(cleaned) ? Number(cleaned) : null;
};

const emptyForm = () => ({
  kind: "receivable" as "receivable" | "payable",
  title: "",
  customer_id: "",
  supplier_id: "",
  document_id: "",
  purchase_order_id: "",
  invoice_file_id: "",
  amount: "",
  due_date: "",
  memo: "",
});

function Settlements({ user }: { user: User }) {
  const [tab, setTab] = useState<"settlements" | "transactions">("settlements");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [items, setItems] = useState<Settlement[]>([]);
  const [txs, setTxs] = useState<Tx[]>([]);
  const [customers, setCustomers] = useState<Choice[]>([]);
  const [suppliers, setSuppliers] = useState<Choice[]>([]);
  const [documents, setDocuments] = useState<Choice[]>([]);
  const [orders, setOrders] = useState<Choice[]>([]);
  const [invoices, setInvoices] = useState<Choice[]>([]);
  const [evidence, setEvidence] = useState<Choice[]>([]);
  const [openSettlements, setOpenSettlements] = useState<Choice[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Settlement | null>(null);
  const [kindFilter, setKindFilter] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [detail, setDetail] = useState<Settlement | null>(null);
  const [checked, setChecked] = useState<{ id: number; ok: boolean; issues: Issue[] } | null>(null);
  const [pay, setPay] = useState({ date: localDate(), amount: "", file: "", memo: "" });
  const [txForm, setTxForm] = useState({
    direction: "deposit", date: localDate(), amount: "", counterparty: "",
    settlement: "", file: "", memo: "",
  });
  const [txDirection, setTxDirection] = useState("");
  const [txMonth, setTxMonth] = useState("");
  const [unlinkedOnly, setUnlinkedOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  const refresh = () => setVersion((v) => v + 1);

  useEffect(() => {
    api("/api/settlements/summary").then(setSummary).catch(() => undefined);
  }, [version]);

  useEffect(() => {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (kindFilter) params.set("kind", kindFilter);
    if (stateFilter) params.set("state", stateFilter);
    if (overdueOnly) params.set("overdue", "true");
    api(`/api/settlements?${params}`).then(setItems).catch(() => undefined);
  }, [kindFilter, stateFilter, overdueOnly, offset, version]);

  useEffect(() => {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (txDirection) params.set("direction", txDirection);
    if (txMonth) params.set("month", txMonth);
    if (unlinkedOnly) params.set("unlinked", "true");
    api(`/api/transactions?${params}`).then(setTxs).catch(() => undefined);
  }, [txDirection, txMonth, unlinkedOnly, offset, version, tab]);

  useEffect(() => {
    const choices = (list: { id: number; name?: string; number?: string; customer_name?: string | null; supplier_name?: string; filename?: string; title?: string; counterparty_name?: string }[]) =>
      list.map((i) => ({
        id: i.id,
        label: i.name ?? i.filename ?? (i.title ? `${i.title} · ${i.counterparty_name}` : `${i.number} ${i.customer_name ?? i.supplier_name ?? ""}`),
      }));
    Promise.all([
      api("/api/customers?limit=100"),
      api("/api/suppliers?limit=100"),
      api("/api/documents?limit=100"),
      api("/api/purchase-orders?limit=100"),
      api("/api/files?category=tax_invoice&limit=100"),
      api("/api/files?limit=100"),
      api("/api/settlements?limit=100"),
    ])
      .then(([c, s, d, o, i, e, st]) => {
        setCustomers(choices(c));
        setSuppliers(choices(s));
        setDocuments(choices(d));
        setOrders(choices(o));
        setInvoices(choices(i));
        setEvidence(choices(e));
        setOpenSettlements(choices(st));
      })
      .catch(() => undefined);
  }, [version]);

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

  function startEdit(item: Settlement) {
    setForm({
      kind: item.kind,
      title: item.title,
      customer_id: String(item.customer_id ?? ""),
      supplier_id: String(item.supplier_id ?? ""),
      document_id: String(item.document_id ?? ""),
      purchase_order_id: String(item.purchase_order_id ?? ""),
      invoice_file_id: String(item.invoice_file_id ?? ""),
      amount: String(item.amount),
      due_date: item.due_date ?? "",
      memo: item.memo ?? "",
    });
    setEditing(item);
  }

  function submitSettlement(event: FormEvent) {
    event.preventDefault();
    const optional = (value: string) => (value ? Number(value) : null);
    let amount: number | null = null;
    if (form.amount.trim()) {
      amount = parseMoney(form.amount);
      if (amount === null || amount <= 0) {
        toast.error("금액은 0보다 큰 숫자로 입력하세요.");
        return;
      }
    }
    const body = {
      kind: form.kind,
      title: form.title,
      amount,
      due_date: form.due_date || null,
      memo: form.memo || null,
      invoice_file_id: optional(form.invoice_file_id),
      ...(form.kind === "receivable"
        ? { customer_id: optional(form.customer_id), document_id: optional(form.document_id) }
        : { supplier_id: optional(form.supplier_id), purchase_order_id: optional(form.purchase_order_id) }),
    };
    run(async () => {
      await api(editing ? `/api/settlements/${editing.id}` : "/api/settlements", send(editing ? "PUT" : "POST", body));
      toast.success("저장했습니다.");
      resetForm();
      refresh();
    });
  }

  const openDetail = (item: Settlement) =>
    run(async () => {
      setDetail(await api(`/api/settlements/${item.id}`));
      setPay({ date: localDate(), amount: String(item.outstanding || ""), file: "", memo: "" });
    });

  const verify = (item: Settlement) =>
    run(async () => {
      setChecked({ id: item.id, ...(await api(`/api/settlements/${item.id}/check`)) });
    });

  const cancel = (item: Settlement) =>
    run(async () => {
      if (!window.confirm(`'${item.title}' 정산 대상을 취소할까요?`)) return;
      await api(`/api/settlements/${item.id}/cancel`, send("POST"));
      toast.success("취소했습니다.");
      setDetail(null);
      refresh();
    });

  function submitPayment(event: FormEvent) {
    event.preventDefault();
    if (!detail) return;
    const amount = parseMoney(pay.amount);
    if (amount === null || amount <= 0) {
      toast.error("금액은 0보다 큰 숫자로 입력하세요.");
      return;
    }
    if (!pay.date) {
      toast.error("거래일을 입력하세요.");
      return;
    }
    run(async () => {
      await api("/api/transactions", send("POST", {
        tx_date: pay.date,
        direction: detail.kind === "receivable" ? "deposit" : "withdrawal",
        amount,
        settlement_id: detail.id,
        evidence_file_id: pay.file ? Number(pay.file) : null,
        memo: pay.memo || null,
      }));
      toast.success(detail.kind === "receivable" ? "입금을 기록했습니다." : "지급을 기록했습니다.");
      setDetail(await api(`/api/settlements/${detail.id}`));
      refresh();
    });
  }

  const removeTx = (tx: Tx) =>
    run(async () => {
      if (!window.confirm(`${tx.tx_date} ${won(tx.amount)} 내역을 삭제할까요?`)) return;
      await api(`/api/transactions/${tx.id}`, send("DELETE"));
      toast.success("삭제했습니다.");
      if (detail) setDetail(await api(`/api/settlements/${detail.id}`));
      refresh();
    });

  function submitTx(event: FormEvent) {
    event.preventDefault();
    const amount = parseMoney(txForm.amount);
    if (amount === null || amount <= 0) {
      toast.error("금액은 0보다 큰 숫자로 입력하세요.");
      return;
    }
    if (!txForm.date) {
      toast.error("거래일을 입력하세요.");
      return;
    }
    if (!txForm.settlement && !txForm.counterparty.trim()) {
      toast.error("거래 상대방을 입력하세요.");
      return;
    }
    run(async () => {
      await api("/api/transactions", send("POST", {
        tx_date: txForm.date,
        direction: txForm.direction,
        amount,
        counterparty: txForm.counterparty || null,
        settlement_id: txForm.settlement ? Number(txForm.settlement) : null,
        evidence_file_id: txForm.file ? Number(txForm.file) : null,
        memo: txForm.memo || null,
      }));
      toast.success("기록했습니다.");
      setTxForm({ ...txForm, amount: "", counterparty: "", memo: "" });
      refresh();
    });
  }

  const linkTx = (tx: Tx, settlementId: string) =>
    run(async () => {
      await api(`/api/transactions/${tx.id}`, send("PUT", {
        tx_date: tx.tx_date,
        direction: tx.direction,
        amount: tx.amount,
        counterparty: tx.counterparty,
        evidence_file_id: tx.evidence_file_id,
        memo: tx.memo,
        settlement_id: settlementId ? Number(settlementId) : null,
      }));
      toast.success("연결을 바꿨습니다.");
      refresh();
    });

  const select = (
    label: string,
    key: "customer_id" | "supplier_id" | "document_id" | "purchase_order_id" | "invoice_file_id",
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

  const card = (title: string, value: string) => (
    <div key={title} className="rounded-2xl bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-500">{title}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );

  return (
    <>
      {summary && (
        <section className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {card("미수금 잔액", won(summary.receivable.outstanding))}
            {card("미수금 연체", won(summary.receivable.overdue_outstanding))}
            {card("미지급금 잔액", won(summary.payable.outstanding))}
            {card("미지급금 연체", won(summary.payable.overdue_outstanding))}
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            <div className="rounded-2xl bg-white p-4 text-sm shadow-sm">
              <h2 className="mb-2 font-semibold">미수금 연체 구간</h2>
              {summary.aging.map((row) => (
                <p key={row.label}>{row.label}: {row.count}건 · {won(row.outstanding)}</p>
              ))}
            </div>
            <div className="rounded-2xl bg-white p-4 text-sm shadow-sm">
              <h2 className="mb-2 font-semibold">고객사별 미수금 (상위 5)</h2>
              {summary.top_receivables.map((row) => (
                <p key={row.name}>{row.name}: {won(row.outstanding)} (연체 {won(row.overdue)})</p>
              ))}
              {summary.top_receivables.length === 0 && <p className="text-slate-500">미수금이 없습니다.</p>}
            </div>
          </div>
          <p className="text-xs text-slate-500">기준일 {summary.as_of} · 출처: {summary.source}</p>
        </section>
      )}

      <div className="flex gap-2">
        {(["settlements", "transactions"] as const).map((name) => (
          <button key={name} onClick={() => { setTab(name); setOffset(0); }}
            className={`rounded-lg px-4 py-2 text-sm ${tab === name ? "bg-blue-700 text-white" : "bg-white"}`}>
            {name === "settlements" ? "정산 대상" : "입출금 내역"}
          </button>
        ))}
      </div>

      {tab === "settlements" && (
        <>
          <form onSubmit={submitSettlement} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-3">
            {editing && <p className="font-semibold sm:col-span-2 xl:col-span-3">수정 중: {editing.title}</p>}
            <label className="space-y-1">
              <span>구분</span>
              <select value={form.kind} disabled={editing !== null}
                onChange={(e) => setForm({ ...form, kind: e.target.value as "receivable" | "payable" })} className={inputStyle}>
                <option value="receivable">받을 돈 (미수금)</option>
                <option value="payable">줄 돈 (미지급금)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span>건명</span>
              <input required maxLength={200} value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })} className={inputStyle} />
            </label>
            <label className="space-y-1">
              <span>금액 (비우면 연결한 문서·발주서 합계)</span>
              <input inputMode="numeric" value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })} className={inputStyle} />
            </label>
            {form.kind === "receivable" ? (
              <>
                {select("고객사 (문서를 연결하면 자동)", "customer_id", customers)}
                {select("연결 문서 (견적·납품서)", "document_id", documents)}
              </>
            ) : (
              <>
                {select("공급사 (발주서를 연결하면 자동)", "supplier_id", suppliers)}
                {select("연결 발주서", "purchase_order_id", orders)}
              </>
            )}
            {select("세금계산서 파일", "invoice_file_id", invoices)}
            <label className="space-y-1">
              <span>{form.kind === "receivable" ? "입금 기한" : "지급 기한"}</span>
              <input type="date" value={form.due_date}
                onChange={(e) => setForm({ ...form, due_date: e.target.value })} className={inputStyle} />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span>메모</span>
              <input maxLength={2000} value={form.memo}
                onChange={(e) => setForm({ ...form, memo: e.target.value })} className={inputStyle} />
            </label>
            <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
              <button type="submit" disabled={busy} className={primaryStyle}>{editing ? "수정 저장" : "정산 대상 등록"}</button>
              {editing && <button type="button" onClick={resetForm} className={buttonStyle}>취소</button>}
            </div>
          </form>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            <select value={kindFilter} onChange={(e) => { setKindFilter(e.target.value); setOffset(0); }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2">
              <option value="">받을 돈·줄 돈 전체</option>
              <option value="receivable">받을 돈</option>
              <option value="payable">줄 돈</option>
            </select>
            <select value={stateFilter} onChange={(e) => { setStateFilter(e.target.value); setOffset(0); }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2">
              <option value="">전체 상태</option>
              <option value="unpaid">미처리</option>
              <option value="partial">일부 처리</option>
              <option value="paid">완료</option>
              <option value="cancelled">취소</option>
            </select>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={overdueOnly}
                onChange={(e) => { setOverdueOnly(e.target.checked); setOffset(0); }} />
              기한 지난 건만
            </label>
          </div>

          {items.map((item) => (
            <article key={item.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
              <h2 className="font-semibold">
                [{item.kind === "receivable" ? "받을 돈" : "줄 돈"}] {item.title}{" "}
                {item.is_overdue && <span className="text-red-600">⚠ 기한 지남</span>}
              </h2>
              <p className="text-slate-600">
                {item.counterparty_name} · 금액 {won(item.amount)} · 처리 {won(item.paid_amount)} · 남은 금액 {won(item.outstanding)} ·{" "}
                {stateNames[item.kind][item.state]}
                {item.due_date && ` · 기한 ${item.due_date}`}
              </p>
              <p className="text-slate-500">
                {item.document_number && `문서 ${item.document_number} · `}
                {item.purchase_order_number && `발주서 ${item.purchase_order_number} · `}
                세금계산서 {item.invoice_file_name ?? "-"}
              </p>
              <div className="flex flex-wrap gap-2">
                <button disabled={busy} onClick={() => openDetail(item)} className={buttonStyle}>내역·기록</button>
                <button disabled={busy} onClick={() => verify(item)} className={buttonStyle}>서류 점검</button>
                {item.status === "open" && <button onClick={() => startEdit(item)} className={buttonStyle}>수정</button>}
                {item.status === "open" && (
                  <button disabled={busy} onClick={() => cancel(item)} className={`${buttonStyle} text-red-600`}>취소</button>
                )}
              </div>

              {checked?.id === item.id && (
                <div className="space-y-1">
                  {checked.ok && <p className="text-green-700">누락·오류는 없습니다.</p>}
                  <ul className="space-y-1">
                    {checked.issues.map((issue, i) => (
                      <li key={i} className={issue.level === "error" ? "text-red-600" : issue.level === "info" ? "text-blue-700" : "text-amber-700"}>
                        [{issue.level === "error" ? "오류" : issue.level === "info" ? "안내" : "확인"}] {issue.message}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {detail?.id === item.id && (
                <div className="space-y-3 rounded-lg border border-slate-200 p-3">
                  <ul className="space-y-1">
                    {(detail.transactions ?? []).map((tx) => (
                      <li key={tx.id} className="flex flex-wrap items-center gap-2">
                        <span>
                          {tx.tx_date} · {tx.direction === "deposit" ? "입금" : "출금"} {won(tx.amount)}
                          {tx.evidence_file_name && ` · 증빙 ${tx.evidence_file_name}`}
                          {tx.memo && ` · ${tx.memo}`}
                        </span>
                        <button onClick={() => removeTx(tx)} className={`${buttonStyle} text-red-600`}>삭제</button>
                      </li>
                    ))}
                    {(detail.transactions ?? []).length === 0 && <li className="text-slate-500">연결된 내역이 없습니다.</li>}
                  </ul>
                  {item.status === "open" && (
                    <form onSubmit={submitPayment} className="flex flex-wrap items-end gap-2">
                      <label className="space-y-1"><span>거래일</span>
                        <input type="date" value={pay.date} onChange={(e) => setPay({ ...pay, date: e.target.value })} className={inputStyle} />
                      </label>
                      <label className="space-y-1"><span>{item.kind === "receivable" ? "입금액" : "지급액"}</span>
                        <input inputMode="numeric" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} className={inputStyle} />
                      </label>
                      <label className="space-y-1"><span>증빙 파일</span>
                        <select value={pay.file} onChange={(e) => setPay({ ...pay, file: e.target.value })} className={inputStyle}>
                          <option value="">선택 안 함</option>
                          {evidence.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
                        </select>
                      </label>
                      <label className="space-y-1"><span>메모</span>
                        <input maxLength={2000} value={pay.memo} onChange={(e) => setPay({ ...pay, memo: e.target.value })} className={inputStyle} />
                      </label>
                      <button type="submit" disabled={busy} className={primaryStyle}>
                        {item.kind === "receivable" ? "입금 기록" : "지급 기록"}
                      </button>
                    </form>
                  )}
                </div>
              )}
            </article>
          ))}
          {items.length === 0 && <p className="text-sm text-slate-500">표시할 정산 대상이 없습니다.</p>}
        </>
      )}

      {tab === "transactions" && (
        <>
          <form onSubmit={submitTx} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-3">
            <label className="space-y-1"><span>구분</span>
              <select value={txForm.direction} onChange={(e) => setTxForm({ ...txForm, direction: e.target.value })} className={inputStyle}>
                <option value="deposit">입금</option>
                <option value="withdrawal">출금</option>
              </select>
            </label>
            <label className="space-y-1"><span>거래일</span>
              <input type="date" value={txForm.date} onChange={(e) => setTxForm({ ...txForm, date: e.target.value })} className={inputStyle} />
            </label>
            <label className="space-y-1"><span>금액</span>
              <input inputMode="numeric" value={txForm.amount} onChange={(e) => setTxForm({ ...txForm, amount: e.target.value })} className={inputStyle} />
            </label>
            <label className="space-y-1"><span>거래 상대방 (정산 대상 연결 시 자동)</span>
              <input maxLength={200} value={txForm.counterparty} onChange={(e) => setTxForm({ ...txForm, counterparty: e.target.value })} className={inputStyle} />
            </label>
            <label className="space-y-1"><span>정산 대상 연결</span>
              <select value={txForm.settlement} onChange={(e) => setTxForm({ ...txForm, settlement: e.target.value })} className={inputStyle}>
                <option value="">연결 안 함</option>
                {openSettlements.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
              </select>
            </label>
            <label className="space-y-1"><span>증빙 파일</span>
              <select value={txForm.file} onChange={(e) => setTxForm({ ...txForm, file: e.target.value })} className={inputStyle}>
                <option value="">선택 안 함</option>
                {evidence.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
              </select>
            </label>
            <label className="space-y-1 sm:col-span-2"><span>메모</span>
              <input maxLength={2000} value={txForm.memo} onChange={(e) => setTxForm({ ...txForm, memo: e.target.value })} className={inputStyle} />
            </label>
            <div><button type="submit" disabled={busy} className={primaryStyle}>내역 기록</button></div>
          </form>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            <select value={txDirection} onChange={(e) => { setTxDirection(e.target.value); setOffset(0); }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2">
              <option value="">입금·출금 전체</option>
              <option value="deposit">입금</option>
              <option value="withdrawal">출금</option>
            </select>
            <input type="month" value={txMonth} onChange={(e) => { setTxMonth(e.target.value); setOffset(0); }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2" />
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={unlinkedOnly}
                onChange={(e) => { setUnlinkedOnly(e.target.checked); setOffset(0); }} />
              연결 안 된 내역만
            </label>
          </div>

          <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
            <table className="w-full whitespace-nowrap text-left text-sm">
              <thead className="bg-slate-50">
                <tr>{["거래일", "구분", "금액", "상대방", "정산 대상", "증빙", ""].map((h) => (<th key={h} className="p-3">{h}</th>))}</tr>
              </thead>
              <tbody>
                {txs.map((tx) => (
                  <tr key={tx.id} className="border-t border-slate-100">
                    <td className="p-3">{tx.tx_date}</td>
                    <td className="p-3">{tx.direction === "deposit" ? "입금" : "출금"}</td>
                    <td className="p-3">{won(tx.amount)}</td>
                    <td className="p-3">{tx.counterparty}</td>
                    <td className="p-3">
                      <select value={tx.settlement_id ?? ""} disabled={busy}
                        onChange={(e) => linkTx(tx, e.target.value)} className={buttonStyle}>
                        <option value="">연결 안 됨</option>
                        {openSettlements.map((c) => (<option key={c.id} value={c.id}>{c.label}</option>))}
                      </select>
                    </td>
                    <td className="p-3">{tx.evidence_file_name}</td>
                    <td className="p-3"><button onClick={() => removeTx(tx)} className={`${buttonStyle} text-red-600`}>삭제</button></td>
                  </tr>
                ))}
                {txs.length === 0 && (
                  <tr><td colSpan={7} className="p-6 text-center text-slate-500">표시할 내역이 없습니다.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="flex gap-2">
        <button onClick={() => setOffset(offset - PAGE_SIZE)} disabled={offset === 0} className={buttonStyle}>이전</button>
        <button onClick={() => setOffset(offset + PAGE_SIZE)}
          disabled={(tab === "settlements" ? items.length : txs.length) < PAGE_SIZE} className={buttonStyle}>다음</button>
      </div>
    </>
  );
}

export default function SettlementsPage() {
  return (
    <AppShell title="정산·입출금">
      {(user) =>
        user.role === "staff" ? (
          <p className="text-sm text-slate-600">정산 정보는 관리자·임원만 볼 수 있습니다.</p>
        ) : (
          <Settlements user={user} />
        )
      }
    </AppShell>
  );
}