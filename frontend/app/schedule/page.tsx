"use client";

import { useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";
import CrudPanel, { Field, Option } from "../../components/CrudPanel";

async function loadOptions(url: string): Promise<Option[]> {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error("load failed");
  const list: { id: number; name: string }[] = await response.json();
  return list.map((item) => ({ value: String(item.id), label: item.name }));
}

function monthQuery(month: string) {
  if (!month) return "";
  const [year, number] = month.split("-").map(Number);
  return new URLSearchParams({
    start: new Date(year, number - 1, 1).toISOString(),
    end: new Date(year, number, 1).toISOString(),
  }).toString();
}

function Schedule({ user }: { user: User }) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  });
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      loadOptions("/api/customers?limit=100"),
      loadOptions("/api/projects?limit=100"),
    ])
      .then(([c, p]) => {
        setCustomers(c);
        setProjects(p);
      })
      .catch(() => setError("선택 목록을 불러오지 못했습니다."));
  }, []);

  const fields: Field[] = [
    { key: "title", label: "일정명", type: "text", required: true, max: 200, table: true },
    { key: "start_at", label: "시작", type: "datetime-local", required: true, table: true },
    { key: "end_at", label: "종료", type: "datetime-local", required: true, table: true },
    { key: "location", label: "장소", type: "text", max: 200, table: true },
    { key: "customer_id", label: "고객사", type: "select", options: customers, numeric: true, nameKey: "customer_name", table: true },
    { key: "project_id", label: "프로젝트", type: "select", options: projects, numeric: true, nameKey: "project_name", table: true },
    { key: "description", label: "설명", type: "text", max: 2000 },
  ];

  return (
    <>
      <label className="flex items-center gap-2 text-sm">
        조회 월
        <input
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2"
        />
      </label>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <CrudPanel
        key={month}
        user={user}
        endpoint="/api/events"
        noun="일정"
        fields={fields}
        queryString={monthQuery(month)}
      />
    </>
  );
}

export default function SchedulePage() {
  return (
    <AppShell title="일정 관리">
      {(user) => <Schedule user={user} />}
    </AppShell>
  );
}