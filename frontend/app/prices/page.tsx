"use client";

import { useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";
import CrudPanel, { Field } from "../../components/CrudPanel";

type Result = {
  ok: boolean;
  issues: { level: "error" | "warning"; message: string }[];
};
type Target = "documents" | "files" | "orders";

const fields: Field[] = [
  { key: "name", label: "품명", type: "text", required: true, max: 200, table: true },
  { key: "spec", label: "규격", type: "text", max: 200, table: true },
  { key: "unit_price", label: "기준 단가", type: "text", required: true, numeric: true, table: true },
];
const selectStyle = "rounded-lg border border-slate-300 bg-white px-3 py-2";

function Verify() {
  const [target, setTarget] = useState<Target>("documents");
  const [options, setOptions] = useState<{ id: number; label: string }[]>([]);
  const [selected, setSelected] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let ignore = false;
    setSelected("");
    setResult(null);
    setOptions([]);
    const urls: Record<Target, string> = {
      documents: "/api/documents?limit=100",
      files: "/api/files?category=tax_invoice&limit=100",
      orders: "/api/purchase-orders?limit=100",
    };
    const url = urls[target];
    fetch(url, { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("load failed");
        const list: {
          id: number;
          number?: string;
          customer_name: string | null;
          filename?: string;
        }[] = await response.json();
        if (ignore) return;
        setOptions(
          list.map((item) => ({
            id: item.id,
            label: `${item.number ?? item.filename} ${item.customer_name ?? ""}`,
          })),
        );
      })
      .catch(() => setError("목록을 불러오지 못했습니다."));
    return () => {
      ignore = true;
    };
  }, [target]);

  async function verify() {
    setError("");
    setResult(null);
    try {
      const response = await fetch(`/api/checks/${target}/${selected}`, {
        cache: "no-store",
      });
      if (!response.ok) throw new Error("check failed");
      setResult(await response.json());
    } catch {
      setError("검증하지 못했습니다.");
    }
  }

  return (
    <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
      <h2 className="text-base font-semibold">검증</h2>
      <div className="flex flex-wrap gap-2">
        <select
          value={target}
          onChange={(e) => setTarget(e.target.value as Target)}
          className={selectStyle}
        >
          <option value="documents">견적·납품 문서</option>
          <option value="files">세금계산서</option>
          <option value="orders">발주서 (견적서 대조)</option>
        </select>
        <select
          value={selected}
          onChange={(e) => {
            setSelected(e.target.value);
            setResult(null);
          }}
          className={selectStyle}
        >
          <option value="">선택</option>
          {options.map((option) => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
        </select>
        <button
          onClick={verify}
          disabled={!selected}
          className="rounded-lg bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
        >
          검증
        </button>
      </div>
      {error && <p className="text-red-600">{error}</p>}
      {result?.ok && <p className="text-green-700">이상이 없습니다.</p>}
      <ul className="space-y-1">
        {result?.issues.map((issue, index) => (
          <li
            key={index}
            className={issue.level === "error" ? "text-red-600" : "text-amber-700"}
          >
            [{issue.level === "error" ? "오류" : "확인"}] {issue.message}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Prices({ user }: { user: User }) {
  return (
    <>
      <Verify />
      <h2 className="font-semibold">단가표</h2>
      <CrudPanel user={user} endpoint="/api/products" noun="품목" fields={fields} />
    </>
  );
}

export default function PricesPage() {
  return (
    <AppShell title="가격 및 VAT 검증">
      {(user) => <Prices user={user} />}
    </AppShell>
  );
}