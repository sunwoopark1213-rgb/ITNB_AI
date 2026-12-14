"use client";

import { useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";
import CrudPanel, { Field, Option } from "../../components/CrudPanel";

const projectStatus: Option[] = [
  { value: "planned", label: "예정" },
  { value: "active", label: "진행 중" },
  { value: "on_hold", label: "보류" },
  { value: "done", label: "완료" },
];
const taskStatus: Option[] = [
  { value: "todo", label: "할 일" },
  { value: "doing", label: "진행 중" },
  { value: "done", label: "완료" },
];
const priorities: Option[] = [
  { value: "low", label: "낮음" },
  { value: "normal", label: "보통" },
  { value: "high", label: "높음" },
];

async function loadOptions(url: string): Promise<Option[]> {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error("load failed");
  const list: { id: number; name: string }[] = await response.json();
  return list.map((item) => ({ value: String(item.id), label: item.name }));
}

function Work({ user }: { user: User }) {
  const [tab, setTab] = useState<"projects" | "tasks">("projects");
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [users, setUsers] = useState<Option[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      loadOptions("/api/customers?limit=100"),
      loadOptions("/api/projects?limit=100"),
      loadOptions("/api/users"),
    ])
      .then(([c, p, u]) => {
        setCustomers(c);
        setProjects(p);
        setUsers(u);
      })
      .catch(() => setError("선택 목록을 불러오지 못했습니다."));
  }, [tab]);

  const projectFields: Field[] = [
    { key: "name", label: "프로젝트명", type: "text", required: true, max: 200, table: true },
    { key: "customer_id", label: "고객사", type: "select", options: customers, numeric: true, nameKey: "customer_name", table: true },
    { key: "status", label: "상태", type: "select", options: projectStatus, defaultValue: "planned", table: true },
    { key: "start_date", label: "시작일", type: "date", table: true },
    { key: "due_date", label: "마감일", type: "date", table: true },
    { key: "description", label: "설명", type: "text", max: 2000 },
  ];

  const taskFields: Field[] = [
    { key: "title", label: "업무명", type: "text", required: true, max: 200, table: true },
    { key: "project_id", label: "프로젝트", type: "select", options: projects, numeric: true, nameKey: "project_name", table: true },
    { key: "assignee_id", label: "담당자", type: "select", options: users, numeric: true, nameKey: "assignee_name", table: true },
    { key: "status", label: "상태", type: "select", options: taskStatus, defaultValue: "todo", table: true },
    { key: "priority", label: "우선순위", type: "select", options: priorities, defaultValue: "normal", table: true },
    { key: "due_date", label: "마감일", type: "date", table: true },
    { key: "description", label: "설명", type: "text", max: 2000 },
  ];

  return (
    <>
      <div className="flex gap-2">
        {(["projects", "tasks"] as const).map((name) => (
          <button
            key={name}
            onClick={() => setTab(name)}
            className={`rounded-lg px-4 py-2 text-sm ${
              tab === name ? "bg-blue-700 text-white" : "bg-white"
            }`}
          >
            {name === "projects" ? "프로젝트" : "업무"}
          </button>
        ))}
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <CrudPanel
        key={tab}
        user={user}
        endpoint={`/api/${tab}`}
        noun={tab === "projects" ? "프로젝트" : "업무"}
        fields={tab === "projects" ? projectFields : taskFields}
      />
    </>
  );
}

export default function WorkPage() {
  return (
    <AppShell title="프로젝트 및 업무">
      {(user) => <Work user={user} />}
    </AppShell>
  );
}