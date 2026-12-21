"use client";

import { useEffect, useState } from "react";
import AppShell from "../components/AppShell";

type Dashboard = {
  customers: number;
  active_projects: number;
  open_tasks: number;
  overdue_tasks: number;
  pending_approvals: number;
  upcoming_deliveries: number;
  delayed_deliveries: number;
  pending_inspections: number;
  overdue_inspections: number;
  receivable_outstanding?: number | null;
  receivable_overdue_count?: number | null;
  receivable_overdue_amount?: number | null;
  payable_outstanding?: number | null;
  recurring_overdue: number;
  recurring_today: number;
  recurring_upcoming: number;
  today_events: {
    id: number;
    title: string;
    location: string | null;
    start_at: string;
  }[];
  my_tasks: { id: number; title: string; due_date: string | null }[];
};

function DashboardView() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/dashboard", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("load failed");
        setData(await response.json());
      })
      .catch(() => setError("대시보드를 불러오지 못했습니다."));
  }, []);

  if (!data) return <p>{error || "불러오는 중..."}</p>;

  const cards: { title: string; value: number | string }[] = [
    { title: "등록 고객사", value: data.customers },
    { title: "진행 중 프로젝트", value: data.active_projects },
    { title: "미완료 업무", value: data.open_tasks },
    { title: "지연 업무", value: data.overdue_tasks },
    { title: "내 결재 대기", value: data.pending_approvals },
    { title: "납품 예정 (7일)", value: data.upcoming_deliveries },
    { title: "납품 지연", value: data.delayed_deliveries },
    { title: "검수 대기", value: data.pending_inspections },
    { title: "검수 지연", value: data.overdue_inspections },
    { title: "정기 업무 지연", value: data.recurring_overdue },
    { title: "정기 업무 오늘 마감", value: data.recurring_today },
    { title: "정기 업무 7일 내", value: data.recurring_upcoming },
  ];
  const money = (value: number) => `${value.toLocaleString("ko-KR")}원`;
  if (data.receivable_outstanding != null) {
    cards.push(
      { title: "미수금 잔액", value: money(data.receivable_outstanding) },
      {
        title: "미수금 연체",
        value: `${data.receivable_overdue_count ?? 0}건 · ${money(data.receivable_overdue_amount ?? 0)}`,
      },
      { title: "미지급금 잔액", value: money(data.payable_outstanding ?? 0) },
    );
  }

  return (
    <>
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => (
          <div key={card.title} className="rounded-2xl bg-white p-5 shadow-sm">
            <p className="text-sm text-slate-500">{card.title}</p>
            <p className="mt-2 text-2xl font-semibold">{card.value}</p>
          </div>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl bg-white p-5 shadow-sm">
          <h2 className="mb-3 font-semibold">오늘 일정</h2>
          {data.today_events.length === 0 && (
            <p className="text-sm text-slate-500">오늘 일정이 없습니다.</p>
          )}
          <ul className="space-y-2 text-sm">
            {data.today_events.map((event) => (
              <li key={event.id}>
                {new Date(event.start_at).toLocaleString("ko-KR", {
                  dateStyle: "short",
                  timeStyle: "short",
                  timeZone: "Asia/Seoul",
                })}{" "}
                · {event.title}
                {event.location && ` (${event.location})`}
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-2xl bg-white p-5 shadow-sm">
          <h2 className="mb-3 font-semibold">내 업무</h2>
          {data.my_tasks.length === 0 && (
            <p className="text-sm text-slate-500">남은 업무가 없습니다.</p>
          )}
          <ul className="space-y-2 text-sm">
            {data.my_tasks.map((task) => (
              <li key={task.id} className="flex justify-between gap-3">
                <span>{task.title}</span>
                <span className="text-slate-500">
                  {task.due_date ?? "마감일 없음"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  );
}

export default function DashboardPage() {
  return <AppShell title="대시보드">{() => <DashboardView />}</AppShell>;
}