"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Item = { name: string; spec: string; quantity: string; unit_price: string };
type Category = { id: number; group_name: string; name: string };
type Order = {
  id: number;
  number: string;
  order_date: string;
  supplier_id: number | null;
  supplier_name: string;
  customer_id: number | null;
  customer_name: string | null;
  project_id: number | null;
  project_name: string | null;
  tax_type: string;
  status: string;
  is_urgent: boolean;
  delivery_date: string | null;
  delivery_terms: string | null;
  total_amount: number;
  document_id?: number | null;
  memo: string | null;
  categories: Category[];
  items: { name: string; spec: string | null; quantity: number; unit_price: number }[];
};
type Option = { id: number; name: string };
type Quote = { id: number; number: string; customer_name: string; status: string };
type Summary = {
  period: string;
  source: string;
  note: string;
  order_count: number;
  total_amount: number;
  rows: { label: string; count: number; total: number }[];
};

const statuses: Record<string, string> = {
  draft: "작성 중",
  pending: "승인 대기",
  ordered: "발주 완료",
  awaiting_delivery: "납품 대기",
  partial: "부분 납품",
  delivered: "납품 완료",
  cancelled: "취소",
};
const transitions: Record<string, string[]> = {
  draft: ["pending", "cancelled"],
  pending: ["draft", "ordered", "cancelled"],
  ordered: ["awaiting_delivery", "partial", "delivered", "cancelled"],
  awaiting_delivery: ["partial", "delivered", "cancelled"],
  partial: ["delivered", "cancelled"],
  delivered: [],
  cancelled: [],
};
const managerOnly = ["ordered", "cancelled"];
const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const emptyItem: Item = { name: "", spec: "", quantity: "1", unit_price: "0" };
const won = (value: number) => `${value.toLocaleString("ko-KR")}원`;

function localDate(date = new Date()) {
  const local = date.getTime() - date.getTimezoneOffset() * 60000;
  return new Date(local).toISOString().slice(0, 10);
}

function emptyForm() {
  return {
    order_date: localDate(),
    supplier_id: "",
    customer_id: "",
    project_id: "",
    tax_type: "taxable",
    is_urgent: false,
    delivery_date: "",
    delivery_terms: "",
    memo: "",
    category_ids: [] as number[],
    items: [{ ...emptyItem }],
  };
}

async function api(url: string, options?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(
      typeof result?.detail === "string"
        ? result.detail
        : "입력값을 확인해 주세요.",
    );
  }
  return response.status === 204 ? null : response.json();
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function Orders({ user }: { user: User }) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [suppliers, setSuppliers] = useState<Option[]>([]);
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Order | null>(null);
  const [status, setStatus] = useState("");
  const [month, setMonth] = useState(localDate().slice(0, 7));
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [quoteId, setQuoteId] = useState("");
  const [quoteSupplier, setQuoteSupplier] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const canManage = user.role === "admin" || user.role === "executive";

  useEffect(() => {
    const params = new URLSearchParams({
      limit: String(PAGE_SIZE),
      offset: String(offset),
    });
    if (status) params.set("status", status);
    if (month) params.set("month", month);
    const summaryParams = new URLSearchParams(month ? { month } : {});
    Promise.all([
      api(`/api/purchase-orders?${params}`),
      api(`/api/purchase-orders/summary?${summaryParams}`),
    ])
      .then(([list, total]) => {
        setOrders(list);
        setSummary(total);
      })
      .catch(() => setMessage("목록을 불러오지 못했습니다."));
  }, [status, month, offset, version]);

  useEffect(() => {
    Promise.all([
      api("/api/suppliers?limit=100"),
      api("/api/customers?limit=100"),
      api("/api/projects?limit=100"),
      api("/api/categories?limit=100"),
      api("/api/documents?kind=quote&limit=100"),
    ])
      .then(([s, c, p, k, q]) => {
        setSuppliers(s);
        setCustomers(c);
        setProjects(p);
        setCategories(k);
        setQuotes(q.filter((quote: Quote) => quote.status === "issued"));
      })
      .catch(() => setMessage("선택 목록을 불러오지 못했습니다."));
  }, []);

  const refresh = () => setVersion((v) => v + 1);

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

  const supply = form.items.reduce(
    (sum, item) => sum + Number(item.quantity) * Number(item.unit_price),
    0,
  );
  const vat = form.tax_type === "taxable" ? Math.floor(supply / 10) : 0;

  function resetForm() {
    setForm(emptyForm());
    setEditing(null);
  }

  function startEdit(order: Order) {
    setForm({
      order_date: order.order_date,
      supplier_id: String(order.supplier_id ?? ""),
      customer_id: String(order.customer_id ?? ""),
      project_id: String(order.project_id ?? ""),
      tax_type: order.tax_type,
      is_urgent: order.is_urgent,
      delivery_date: order.delivery_date ?? "",
      delivery_terms: order.delivery_terms ?? "",
      memo: order.memo ?? "",
      category_ids: order.categories.map((category) => category.id),
      items: order.items.map((item) => ({
        name: item.name,
        spec: item.spec ?? "",
        quantity: String(item.quantity),
        unit_price: String(item.unit_price),
      })),
    });
    setEditing(order);
    setMessage("");
  }

  function setItem(index: number, key: keyof Item, value: string) {
    setForm({
      ...form,
      items: form.items.map((item, i) =>
        i === index ? { ...item, [key]: value } : item,
      ),
    });
  }

  function toggleCategory(id: number) {
    const ids = form.category_ids.includes(id)
      ? form.category_ids.filter((value) => value !== id)
      : [...form.category_ids, id];
    setForm({ ...form, category_ids: ids });
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const optional = (value: string) => (value ? Number(value) : null);
    const body = {
      ...form,
      supplier_id: Number(form.supplier_id),
      customer_id: optional(form.customer_id),
      project_id: optional(form.project_id),
      delivery_date: form.delivery_date || null,
      delivery_terms: form.delivery_terms || null,
      memo: form.memo || null,
      document_id: editing?.document_id ?? null,
      items: form.items.map((item) => ({
        name: item.name,
        spec: item.spec || null,
        quantity: Number(item.quantity),
        unit_price: Number(item.unit_price),
      })),
    };
    run(async () => {
      const url = editing ? `/api/purchase-orders/${editing.id}` : "/api/purchase-orders";
      await api(url, { ...json(body), method: editing ? "PUT" : "POST" });
      resetForm();
      refresh();
    });
  }

  const changeStatus = (order: Order, target: string) =>
    run(async () => {
      if (!window.confirm(`${order.number}\n'${statuses[target]}'(으)로 바꿀까요?`))
        return;
      await api(`/api/purchase-orders/${order.id}/status`, json({ status: target }));
      refresh();
    });

  const fromQuote = () =>
    run(async () => {
      const order: Order = await api(
        `/api/purchase-orders/from-quote/${quoteId}`,
        json({ supplier_id: Number(quoteSupplier) }),
      );
      startEdit(order);
      setMessage("단가는 0으로 만들어졌습니다. 매입 단가를 입력하고 저장하세요.");
      refresh();
    });

  const withFallback = (list: Option[], id: string, name?: string | null) =>
    id && name && !list.some((option) => String(option.id) === id)
      ? [...list, { id: Number(id), name }]
      : list;

  const select = (
    label: string,
    key: "supplier_id" | "customer_id" | "project_id",
    list: Option[],
    required = false,
    fallback?: string | null,
  ) => (
    <label className="space-y-1">
      <span>{label}</span>
      <select
        required={required}
        value={form[key]}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        className={inputStyle}
      >
        <option value="">{required ? "선택" : "선택 안 함"}</option>
        {withFallback(list, form[key], fallback).map((option) => (
          <option key={option.id} value={option.id}>
            {option.name}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <>
      {message && <p className="text-sm text-red-600">{message}</p>}

      <section className="flex flex-wrap items-end gap-2 rounded-2xl bg-white p-4 text-sm shadow-sm">
        <label className="space-y-1">
          <span>견적서에서 만들기</span>
          <select value={quoteId} onChange={(e) => setQuoteId(e.target.value)} className={inputStyle}>
            <option value="">발행된 견적서 선택</option>
            {quotes.map((quote) => (
              <option key={quote.id} value={quote.id}>
                {quote.number} {quote.customer_name}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1">
          <span>공급사</span>
          <select value={quoteSupplier} onChange={(e) => setQuoteSupplier(e.target.value)} className={inputStyle}>
            <option value="">선택</option>
            {suppliers.map((supplier) => (
              <option key={supplier.id} value={supplier.id}>
                {supplier.name}
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={fromQuote}
          disabled={busy || !quoteId || !quoteSupplier}
          className={buttonStyle}
        >
          발주서 초안 만들기
        </button>
      </section>

      <form onSubmit={handleSubmit} className="space-y-4 rounded-2xl bg-white p-5 text-sm shadow-sm">
        {editing && <p className="font-semibold">{editing.number} 수정 중</p>}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className="space-y-1">
            <span>발주일</span>
            <input type="date" required value={form.order_date}
              onChange={(e) => setForm({ ...form, order_date: e.target.value })} className={inputStyle} />
          </label>
          {select("공급사", "supplier_id", suppliers, true, editing?.supplier_name)}
          {select("고객사", "customer_id", customers, false, editing?.customer_name)}
          {select("프로젝트", "project_id", projects, false, editing?.project_name)}
          <label className="space-y-1">
            <span>과세 구분</span>
            <select value={form.tax_type} onChange={(e) => setForm({ ...form, tax_type: e.target.value })} className={inputStyle}>
              <option value="taxable">과세 (10%)</option>
              <option value="zero">영세율</option>
            </select>
          </label>
          <label className="space-y-1">
            <span>납기</span>
            <input type="date" value={form.delivery_date}
              onChange={(e) => setForm({ ...form, delivery_date: e.target.value })} className={inputStyle} />
          </label>
          <label className="space-y-1 sm:col-span-2">
            <span>납품 조건</span>
            <input maxLength={500} value={form.delivery_terms}
              onChange={(e) => setForm({ ...form, delivery_terms: e.target.value })} className={inputStyle} />
          </label>
        </div>

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={form.is_urgent}
            onChange={(e) => setForm({ ...form, is_urgent: e.target.checked })} />
          긴급 발주
        </label>

        <div className="flex flex-wrap gap-3">
          {categories.map((category) => (
            <label key={category.id} className="flex items-center gap-1">
              <input type="checkbox" checked={form.category_ids.includes(category.id)}
                onChange={() => toggleCategory(category.id)} />
              {category.group_name} / {category.name}
            </label>
          ))}
          {categories.length === 0 && <span className="text-slate-500">등록된 분류가 없습니다.</span>}
        </div>

        {form.items.map((item, index) => (
          <div key={index} className="grid gap-2 sm:grid-cols-[2fr_2fr_1fr_1fr_auto] sm:items-end">
            <label>품명
              <input required maxLength={200} value={item.name}
                onChange={(e) => setItem(index, "name", e.target.value)} className={inputStyle} />
            </label>
            <label>규격
              <input maxLength={200} value={item.spec}
                onChange={(e) => setItem(index, "spec", e.target.value)} className={inputStyle} />
            </label>
            <label>수량
              <input type="number" required min={1} max={10000} value={item.quantity}
                onChange={(e) => setItem(index, "quantity", e.target.value)} className={inputStyle} />
            </label>
            <label>매입 단가
              <input type="number" required min={0} max={1000000000} value={item.unit_price}
                onChange={(e) => setItem(index, "unit_price", e.target.value)} className={inputStyle} />
            </label>
            <button type="button" disabled={form.items.length === 1} className={buttonStyle}
              onClick={() => setForm({ ...form, items: form.items.filter((_, i) => i !== index) })}>
              빼기
            </button>
          </div>
        ))}
        <button type="button" disabled={form.items.length >= 100} className={buttonStyle}
          onClick={() => setForm({ ...form, items: [...form.items, { ...emptyItem }] })}>
          품목 추가
        </button>

        <label className="block">비고
          <input maxLength={2000} value={form.memo}
            onChange={(e) => setForm({ ...form, memo: e.target.value })} className={inputStyle} />
        </label>

        <p className="font-semibold">
          공급가액 {won(supply)} · 부가세 {won(vat)} · 합계 {won(supply + vat)}
        </p>
        <div className="flex gap-2">
          <button type="submit" disabled={busy}
            className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50">
            {editing ? "수정 저장" : "발주서 초안 저장"}
          </button>
          {editing && <button type="button" onClick={resetForm} className={buttonStyle}>취소</button>}
        </div>
      </form>

      <div className="flex flex-wrap gap-2 text-sm">
        <label className="flex items-center gap-2">
          조회 월
          <input type="month" value={month}
            onChange={(e) => { setMonth(e.target.value); setOffset(0); }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2" />
        </label>
        <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">전체 상태</option>
          {Object.entries(statuses).map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
      </div>

      {summary && (
        <section className="rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">
            분류별 집계 · {summary.period} · {summary.order_count}건 · {won(summary.total_amount)}
          </h2>
          <ul className="mt-2 space-y-1">
            {summary.rows.map((row) => (
              <li key={row.label}>{row.label}: {row.count}건 · {won(row.total)}</li>
            ))}
            {summary.rows.length === 0 && <li className="text-slate-500">발주서가 없습니다.</li>}
          </ul>
          <p className="mt-2 text-xs text-slate-500">출처: {summary.source} · {summary.note}</p>
        </section>
      )}

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>
              {["번호", "발주일", "공급사", "고객사", "분류", "합계", "상태", "관리"].map((label) => (
                <th key={label} className="p-3">{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {orders.map((order) => (
              <tr key={order.id} className="border-t border-slate-100">
                <td className="p-3">{order.is_urgent && "🔥 "}{order.number}</td>
                <td className="p-3">{order.order_date}</td>
                <td className="p-3">{order.supplier_name}</td>
                <td className="p-3">{order.customer_name}</td>
                <td className="p-3">{order.categories.map((c) => c.name).join(", ")}</td>
                <td className="p-3">{won(order.total_amount)}</td>
                <td className="p-3">{statuses[order.status]}</td>
                <td className="space-x-2 p-3">
                  <a href={`/api/purchase-orders/${order.id}/excel`} className={buttonStyle}>
                    Excel
                  </a>
                  <a href={`/api/purchase-orders/${order.id}/pdf`} className={buttonStyle}>
                    PDF
                  </a>
                  {order.status === "draft" && (
                    <button onClick={() => startEdit(order)} className={buttonStyle}>수정</button>
                  )}
                  {transitions[order.status]
                    .filter((target) => canManage || !managerOnly.includes(target))
                    .map((target) => (
                      <button key={target} disabled={busy} onClick={() => changeStatus(order, target)}
                        className={`${buttonStyle} ${target === "cancelled" ? "text-red-600" : ""}`}>
                        {statuses[target]}
                      </button>
                    ))}
                </td>
              </tr>
            ))}
            {orders.length === 0 && (
              <tr><td colSpan={8} className="p-6 text-center text-slate-500">표시할 발주서가 없습니다.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="flex gap-2">
        <button onClick={() => setOffset(offset - PAGE_SIZE)} disabled={offset === 0} className={buttonStyle}>이전</button>
        <button onClick={() => setOffset(offset + PAGE_SIZE)} disabled={orders.length < PAGE_SIZE} className={buttonStyle}>다음</button>
      </div>
    </>
  );
}

export default function OrdersPage() {
  return (
    <AppShell title="발주서">{(user) => <Orders user={user} />}</AppShell>
  );
}