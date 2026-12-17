"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Attachment = {
  id: number;
  category: string;
  filename: string;
  customer_name: string | null;
  document_number: string | null;
  issue_date: string | null;
  supply_amount: number | null;
  vat_amount: number | null;
};
type Option = { id: number; name?: string; number?: string };

const categories: Record<string, string> = {
  tax_invoice: "세금계산서",
  quote: "견적서",
  delivery: "납품서",
  contract: "계약서",
  inspection: "검수확인서",
  other: "기타",
};
const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const money = (value: number | null) =>
  value === null ? "" : value.toLocaleString("ko-KR");

function Files({ user }: { user: User }) {
  const router = useRouter();
  const [items, setItems] = useState<Attachment[]>([]);
  const [customers, setCustomers] = useState<Option[]>([]);
  const [documents, setDocuments] = useState<Option[]>([]);
  const [category, setCategory] = useState("tax_invoice");
  const [filter, setFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const canDelete = user.role === "admin" || user.role === "executive";
  const isTax = category === "tax_invoice";

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (filter) params.set("category", filter);
      const response = await fetch(`/api/files?${params}`, { cache: "no-store" });
      if (response.status === 401) {
        router.replace("/login");
        return;
      }
      if (!response.ok) throw new Error("load failed");
      setItems(await response.json());
    } catch {
      setError("목록을 불러오지 못했습니다.");
    }
  }, [filter, offset, router]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    Promise.all(
      ["/api/customers?limit=100", "/api/documents?limit=100"].map(
        async (url) => {
          const response = await fetch(url, { cache: "no-store" });
          if (!response.ok) throw new Error("load failed");
          return response.json();
        },
      ),
    )
      .then(([c, d]) => {
        setCustomers(c);
        setDocuments(d);
      })
      .catch(() => setError("선택 목록을 불러오지 못했습니다."));
  }, []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const body = new FormData(formElement);
    // 비어 있는 선택 항목은 보내지 않음
    for (const [key, value] of Array.from(body.entries())) {
      if (value === "") body.delete(key);
    }
    setError("");
    setBusy(true);
    try {
      const response = await fetch("/api/files", { method: "POST", body });
      if (response.ok) {
        formElement.reset();
        await load();
      } else if (response.status === 401) router.replace("/login");
      else {
        const result = await response.json().catch(() => null);
        setError(
          typeof result?.detail === "string"
            ? result.detail
            : "업로드하지 못했습니다.",
        );
      }
    } catch {
      setError("서버에 연결할 수 없습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(item: Attachment) {
    if (!window.confirm(`'${item.filename}' 항목을 삭제할까요?`)) return;
    try {
      const response = await fetch(`/api/files/${item.id}`, { method: "DELETE" });
      if (!response.ok) throw new Error("delete failed");
      await load();
    } catch {
      setError("삭제하지 못했습니다.");
    }
  }

  return (
    <>
      {error && <p className="text-sm text-red-600">{error}</p>}

      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-4"
      >
        <label>
          구분
          <select
            name="category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className={inputStyle}
          >
            {Object.entries(categories).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          파일
          <input
            type="file"
            name="file"
            required
            accept=".pdf,.png,.jpg,.jpeg,.xlsx"
            className={inputStyle}
          />
        </label>
        <label>
          고객사
          <select name="customer_id" className={inputStyle}>
            <option value="">선택 안 함</option>
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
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
        <label>
          발행일
          <input type="date" name="issue_date" required={isTax} className={inputStyle} />
        </label>
        <label>
          공급가액
          <input type="number" name="supply_amount" min={0} required={isTax} className={inputStyle} />
        </label>
        <label>
          부가세
          <input type="number" name="vat_amount" min={0} required={isTax} className={inputStyle} />
        </label>
        <label>
          메모
          <input name="memo" maxLength={2000} className={inputStyle} />
        </label>
        <div>
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
          >
            {busy ? "올리는 중..." : "올리기"}
          </button>
        </div>
      </form>

      <select
        value={filter}
        onChange={(e) => {
          setFilter(e.target.value);
          setOffset(0);
        }}
        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
      >
        <option value="">전체 구분</option>
        {Object.entries(categories).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>
              {["구분", "파일명", "고객사", "문서", "발행일", "공급가액", "부가세", "관리"].map(
                (label) => (
                  <th key={label} className="p-3">
                    {label}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id} className="border-t border-slate-100">
                <td className="p-3">{categories[item.category]}</td>
                <td className="p-3">{item.filename}</td>
                <td className="p-3">{item.customer_name}</td>
                <td className="p-3">{item.document_number}</td>
                <td className="p-3">{item.issue_date}</td>
                <td className="p-3">{money(item.supply_amount)}</td>
                <td className="p-3">{money(item.vat_amount)}</td>
                <td className="space-x-2 p-3">
                  <a href={`/api/files/${item.id}/download`} className={buttonStyle}>
                    받기
                  </a>
                  {canDelete && (
                    <button onClick={() => remove(item)} className={`${buttonStyle} text-red-600`}>
                      삭제
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={8} className="p-6 text-center text-slate-500">
                  파일이 없습니다.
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
          disabled={items.length < PAGE_SIZE}
          className={buttonStyle}
        >
          다음
        </button>
      </div>
    </>
  );
}

export default function FilesPage() {
  return (
    <AppShell title="첨부·세금계산서">
      {(user) => <Files user={user} />}
    </AppShell>
  );
}