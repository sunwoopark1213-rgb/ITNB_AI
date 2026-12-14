"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

const fields = [
  { key: "name", label: "고객사명", type: "text", max: 200 },
  { key: "business_number", label: "사업자등록번호", type: "text", max: 20 },
  { key: "contact_name", label: "담당자", type: "text", max: 100 },
  { key: "phone", label: "전화번호", type: "tel", max: 50 },
  { key: "email", label: "이메일", type: "email", max: 255 },
  { key: "memo", label: "메모", type: "text", max: 2000 },
] as const;

type Key = (typeof fields)[number]["key"];
type Form = Record<Key, string>;
type Customer = Record<Key, string | null> & { id: number };

const emptyForm: Form = {
  name: "",
  business_number: "",
  contact_name: "",
  phone: "",
  email: "",
  memo: "",
};
const PAGE_SIZE = 20;
const buttonStyle = "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm";

function Customers({ user }: { user: User }) {
  const router = useRouter();
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [form, setForm] = useState<Form>(emptyForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const canDelete = user.role === "admin" || user.role === "executive";

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({
        q: query,
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      const response = await fetch(`/api/customers?${params}`, {
        cache: "no-store",
      });
      if (response.status === 401) {
        router.replace("/login");
        return;
      }
      if (!response.ok) throw new Error("load failed");
      setCustomers(await response.json());
    } catch {
      setError("목록을 불러오지 못했습니다.");
    }
  }, [query, offset, router]);

  useEffect(() => {
    load();
  }, [load]);

  function resetForm() {
    setForm(emptyForm);
    setEditingId(null);
  }

  function startEdit(customer: Customer) {
    const next = { ...emptyForm };
    for (const field of fields) next[field.key] = customer[field.key] ?? "";
    setForm(next);
    setEditingId(customer.id);
    setError("");
  }

  async function send(url: string, options: RequestInit) {
    setError("");
    setSaving(true);
    try {
      const response = await fetch(url, options);
      if (response.ok) return true;
      if (response.status === 401) router.replace("/login");
      else if (response.status === 403) setError("권한이 없습니다.");
      else if (response.status === 409)
        setError("이미 등록된 사업자등록번호입니다(삭제된 고객사 포함).");
      else if (response.status === 422) setError("입력값을 확인해 주세요.");
      else setError("처리하지 못했습니다.");
    } catch {
      setError("서버에 연결할 수 없습니다.");
    } finally {
      setSaving(false);
    }
    return false;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const url = editingId ? `/api/customers/${editingId}` : "/api/customers";
    const ok = await send(url, {
      method: editingId ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(form),
    });
    if (ok) {
      resetForm();
      await load();
    }
  }

  async function remove(customer: Customer) {
    if (!window.confirm(`'${customer.name}' 고객사를 삭제할까요?`)) return;
    const ok = await send(`/api/customers/${customer.id}`, { method: "DELETE" });
    if (ok) {
      if (editingId === customer.id) resetForm();
      await load();
    }
  }

  return (
    <>
      {error && <p className="text-sm text-red-600">{error}</p>}

      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-2xl bg-white p-5 shadow-sm sm:grid-cols-2 xl:grid-cols-3"
      >
        {fields.map((field) => (
          <label key={field.key} className="space-y-1 text-sm">
            <span>{field.label}</span>
            <input
              type={field.type}
              maxLength={field.max}
              required={field.key === "name"}
              value={form[field.key]}
              onChange={(e) => setForm({ ...form, [field.key]: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            />
          </label>
        ))}
        <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            {editingId ? "수정 저장" : "고객사 등록"}
          </button>
          {editingId && (
            <button type="button" onClick={resetForm} className={buttonStyle}>
              취소
            </button>
          )}
        </div>
      </form>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          setError("");
          setOffset(0);
          setQuery(search.trim());
        }}
        className="flex gap-2"
      >
        <input
          value={search}
          maxLength={100}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="고객사명 검색"
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        />
        <button type="submit" className={buttonStyle}>
          검색
        </button>
      </form>

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>
              <th className="p-3">고객사명</th>
              <th className="p-3">담당자</th>
              <th className="p-3">전화번호</th>
              <th className="p-3">이메일</th>
              <th className="p-3">관리</th>
            </tr>
          </thead>
          <tbody>
            {customers.map((customer) => (
              <tr key={customer.id} className="border-t border-slate-100">
                <td className="p-3">{customer.name}</td>
                <td className="p-3">{customer.contact_name}</td>
                <td className="p-3">{customer.phone}</td>
                <td className="p-3">{customer.email}</td>
                <td className="space-x-2 p-3">
                  <button onClick={() => startEdit(customer)} className={buttonStyle}>
                    수정
                  </button>
                  {canDelete && (
                    <button
                      onClick={() => remove(customer)}
                      disabled={saving}
                      className={`${buttonStyle} text-red-600`}
                    >
                      삭제
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {customers.length === 0 && (
              <tr>
                <td colSpan={5} className="p-6 text-center text-slate-500">
                  표시할 고객사가 없습니다.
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
          className={`${buttonStyle} disabled:opacity-40`}
        >
          이전
        </button>
        <button
          onClick={() => setOffset(offset + PAGE_SIZE)}
          disabled={customers.length < PAGE_SIZE}
          className={`${buttonStyle} disabled:opacity-40`}
        >
          다음
        </button>
      </div>
    </>
  );
}

export default function CustomersPage() {
  return (
    <AppShell title="고객사 관리">
      {(user) => <Customers user={user} />}
    </AppShell>
  );
}