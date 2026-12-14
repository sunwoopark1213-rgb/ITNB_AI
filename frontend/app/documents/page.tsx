"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Item = { name: string; spec: string; quantity: string; unit_price: string };

type Doc = {
  id: number;
  kind: "quote" | "delivery";
  number: string;
  customer_id: number | null;
  customer_name: string;
  issue_date: string;
  tax_type: "taxable" | "zero";
  status: "draft" | "issued";
  total_amount: number;
  memo: string | null;
  items: {
    name: string;
    spec: string | null;
    quantity: number;
    unit_price: number;
  }[];
};

const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const emptyItem: Item = { name: "", spec: "", quantity: "1", unit_price: "0" };
const kindNames = { quote: "견적서", delivery: "납품서" };

function today() {
  const now = new Date();
  const local = now.getTime() - now.getTimezoneOffset() * 60000;
  return new Date(local).toISOString().slice(0, 10);
}

function emptyForm() {
  return {
    kind: "quote",
    customer_id: "",
    issue_date: today(),
    tax_type: "taxable",
    memo: "",
    items: [{ ...emptyItem }],
  };
}

const won = (value: number) => `${value.toLocaleString("ko-KR")}원`;

function Documents({ user }: { user: User }) {
  const router = useRouter();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [customers, setCustomers] = useState<{ id: number; name: string }[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Doc | null>(null);
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const canManage = user.role === "admin" || user.role === "executive";

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (kind) params.set("kind", kind);
      const response = await fetch(`/api/documents?${params}`, {
        cache: "no-store",
      });
      if (response.status === 401) {
        router.replace("/login");
        return;
      }
      if (!response.ok) throw new Error("load failed");
      setDocs(await response.json());
    } catch {
      setError("목록을 불러오지 못했습니다.");
    }
  }, [kind, offset, router]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    fetch("/api/customers?limit=100", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("load failed");
        setCustomers(await response.json());
      })
      .catch(() => setError("고객사 목록을 불러오지 못했습니다."));
  }, []);

  const supply = form.items.reduce(
    (sum, item) => sum + Number(item.quantity) * Number(item.unit_price),
    0,
  );
  const vat = form.tax_type === "taxable" ? Math.floor(supply / 10) : 0;

  function resetForm() {
    setForm(emptyForm());
    setEditing(null);
  }

  function startEdit(doc: Doc) {
    setForm({
      kind: doc.kind,
      customer_id: String(doc.customer_id ?? ""),
      issue_date: doc.issue_date,
      tax_type: doc.tax_type,
      memo: doc.memo ?? "",
      items: doc.items.map((item) => ({
        name: item.name,
        spec: item.spec ?? "",
        quantity: String(item.quantity),
        unit_price: String(item.unit_price),
      })),
    });
    setEditing(doc);
    setError("");
  }

  function setItem(index: number, key: keyof Item, value: string) {
    setForm({
      ...form,
      items: form.items.map((item, i) =>
        i === index ? { ...item, [key]: value } : item,
      ),
    });
  }

  async function send(url: string, method: string, body?: unknown) {
    setError("");
    setBusy(true);
    try {
      const response = await fetch(url, {
        method,
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      if (response.ok) return true;
      if (response.status === 401) router.replace("/login");
      else if (response.status === 403) setError("권한이 없습니다.");
      else if (response.status === 409) setError((await response.json()).detail);
      else if (response.status === 422) setError("입력값을 확인해 주세요.");
      else setError("처리하지 못했습니다.");
    } catch {
      setError("서버에 연결할 수 없습니다.");
    } finally {
      setBusy(false);
    }
    return false;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const body = {
      ...form,
      customer_id: Number(form.customer_id),
      memo: form.memo || null,
      items: form.items.map((item) => ({
        name: item.name,
        spec: item.spec || null,
        quantity: Number(item.quantity),
        unit_price: Number(item.unit_price),
      })),
    };
    const ok = await send(
      editing ? `/api/documents/${editing.id}` : "/api/documents",
      editing ? "PUT" : "POST",
      body,
    );
    if (ok) {
      resetForm();
      await load();
    }
  }

  async function act(doc: Doc, action: "issue" | "delivery" | "delete") {
    const messages = {
      issue: "발행하면 수정할 수 없습니다. 발행할까요?",
      delivery: "이 견적서로 납품서 초안을 만들까요?",
      delete: "이 초안을 삭제할까요?",
    };
    if (!window.confirm(`${doc.number}\n${messages[action]}`)) return;
    const ok =
      action === "delete"
        ? await send(`/api/documents/${doc.id}`, "DELETE")
        : await send(`/api/documents/${doc.id}/${action}`, "POST");
    if (ok) {
      if (editing?.id === doc.id) resetForm();
      await load();
    }
  }

  const missingCustomer =
    editing?.customer_id &&
    !customers.some((customer) => customer.id === editing.customer_id);

  return (
    <>
      {error && <p className="text-sm text-red-600">{error}</p>}

      <form
        onSubmit={handleSubmit}
        className="space-y-4 rounded-2xl bg-white p-5 text-sm shadow-sm"
      >
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className="space-y-1">
            <span>문서 종류</span>
            <select
              value={form.kind}
              disabled={editing !== null}
              onChange={(e) => setForm({ ...form, kind: e.target.value })}
              className={inputStyle}
            >
              <option value="quote">견적서</option>
              <option value="delivery">납품서</option>
            </select>
          </label>
          <label className="space-y-1">
            <span>고객사</span>
            <select
              required
              value={form.customer_id}
              onChange={(e) => setForm({ ...form, customer_id: e.target.value })}
              className={inputStyle}
            >
              <option value="">선택</option>
              {customers.map((customer) => (
                <option key={customer.id} value={customer.id}>
                  {customer.name}
                </option>
              ))}
              {missingCustomer && (
                <option value={String(editing.customer_id)}>
                  {editing.customer_name}
                </option>
              )}
            </select>
          </label>
          <label className="space-y-1">
            <span>작성일</span>
            <input
              type="date"
              required
              value={form.issue_date}
              onChange={(e) => setForm({ ...form, issue_date: e.target.value })}
              className={inputStyle}
            />
          </label>
          <label className="space-y-1">
            <span>과세 구분</span>
            <select
              value={form.tax_type}
              onChange={(e) => setForm({ ...form, tax_type: e.target.value })}
              className={inputStyle}
            >
              <option value="taxable">과세 (10%)</option>
              <option value="zero">영세율</option>
            </select>
          </label>
        </div>

        {form.items.map((item, index) => (
          <div
            key={index}
            className="grid gap-2 sm:grid-cols-[2fr_2fr_1fr_1fr_auto] sm:items-end"
          >
            <label>
              품명
              <input
                required
                maxLength={200}
                value={item.name}
                onChange={(e) => setItem(index, "name", e.target.value)}
                className={inputStyle}
              />
            </label>
            <label>
              규격
              <input
                maxLength={200}
                value={item.spec}
                onChange={(e) => setItem(index, "spec", e.target.value)}
                className={inputStyle}
              />
            </label>
            <label>
              수량
              <input
                type="number"
                required
                min={1}
                max={10000}
                value={item.quantity}
                onChange={(e) => setItem(index, "quantity", e.target.value)}
                className={inputStyle}
              />
            </label>
            <label>
              단가
              <input
                type="number"
                required
                min={0}
                max={1000000000}
                value={item.unit_price}
                onChange={(e) => setItem(index, "unit_price", e.target.value)}
                className={inputStyle}
              />
            </label>
            <button
              type="button"
              disabled={form.items.length === 1}
              onClick={() =>
                setForm({
                  ...form,
                  items: form.items.filter((_, i) => i !== index),
                })
              }
              className={buttonStyle}
            >
              빼기
            </button>
          </div>
        ))}

        <button
          type="button"
          disabled={form.items.length >= 100}
          onClick={() =>
            setForm({ ...form, items: [...form.items, { ...emptyItem }] })
          }
          className={buttonStyle}
        >
          품목 추가
        </button>

        <label className="block">
          비고
          <input
            maxLength={2000}
            value={form.memo}
            onChange={(e) => setForm({ ...form, memo: e.target.value })}
            className={inputStyle}
          />
        </label>

        <p className="font-semibold">
          공급가액 {won(supply)} · 부가세 {won(vat)} · 합계 {won(supply + vat)}
        </p>

        <div className="flex gap-2">
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
          >
            {editing ? "수정 저장" : "초안 저장"}
          </button>
          {editing && (
            <button type="button" onClick={resetForm} className={buttonStyle}>
              취소
            </button>
          )}
        </div>
      </form>

      <select
        value={kind}
        onChange={(e) => {
          setKind(e.target.value);
          setOffset(0);
        }}
        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">전체 문서</option>
        <option value="quote">견적서</option>
        <option value="delivery">납품서</option>
      </select>

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>
              {["문서번호", "종류", "고객사", "작성일", "합계", "상태", "관리"].map(
                (label) => (
                  <th key={label} className="p-3">
                    {label}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {docs.map((doc) => (
              <tr key={doc.id} className="border-t border-slate-100">
                <td className="p-3">{doc.number}</td>
                <td className="p-3">{kindNames[doc.kind]}</td>
                <td className="p-3">{doc.customer_name}</td>
                <td className="p-3">{doc.issue_date}</td>
                <td className="p-3">{won(doc.total_amount)}</td>
                <td className="p-3">
                  {doc.status === "draft" ? "초안" : "발행"}
                </td>
                <td className="space-x-2 p-3">
                  <a href={`/api/documents/${doc.id}/excel`} className={buttonStyle}>
                    엑셀
                  </a>
                  <a href={`/api/documents/${doc.id}/pdf`} className={buttonStyle}>
                    PDF
                  </a>
                  {doc.status === "draft" && (
                    <button onClick={() => startEdit(doc)} className={buttonStyle}>
                      수정
                    </button>
                  )}
                  {doc.status === "draft" && canManage && (
                    <>
                      <button
                        disabled={busy}
                        onClick={() => act(doc, "issue")}
                        className={buttonStyle}
                      >
                        발행
                      </button>
                      <button
                        disabled={busy}
                        onClick={() => act(doc, "delete")}
                        className={`${buttonStyle} text-red-600`}
                      >
                        삭제
                      </button>
                    </>
                  )}
                  {doc.status === "issued" && doc.kind === "quote" && (
                    <button
                      disabled={busy}
                      onClick={() => act(doc, "delivery")}
                      className={buttonStyle}
                    >
                      납품서 만들기
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {docs.length === 0 && (
              <tr>
                <td colSpan={7} className="p-6 text-center text-slate-500">
                  표시할 문서가 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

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
          disabled={docs.length < PAGE_SIZE}
          className={buttonStyle}
        >
          다음
        </button>
      </div>
    </>
  );
}

export default function DocumentsPage() {
  return (
    <AppShell title="견적·납품 문서">
      {(user) => <Documents user={user} />}
    </AppShell>
  );
}