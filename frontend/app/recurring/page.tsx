"use client";

import { FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import AppShell, { User } from "../../components/AppShell";

type Task = {
  id: number;
  title: string;
  target: string | null;
  customer_id: number | null;
  customer_name: string | null;
  project_id: number | null;
  assignee_id: number | null;
  assignee_name: string | null;
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  repeat_every: number;
  weekdays: number[];
  month_day: number | null;
  month: number | null;
  start_date: string;
  end_date: string | null;
  max_count: number | null;
  shift: "none" | "prev" | "next";
  lead_days: number[];
  repeat_alert_days: number | null;
  checklist: string[];
  memo: string | null;
  status: "active" | "paused" | "ended";
  next_due: string | null;
  is_overdue: boolean;
  days_until: number | null;
  done_count: number;
};
type Occurrence = {
  id: number;
  task_id: number;
  task_title: string;
  task_status: string;
  customer_name: string | null;
  assignee_id: number | null;
  assignee_name: string | null;
  seq: number;
  due_date: string;
  status: "pending" | "done" | "skipped" | "cancelled";
  is_overdue: boolean;
  days_until: number | null;
  completed_date: string | null;
  completed_by_name: string | null;
  result: string | null;
  note: string | null;
  checklist: string[];
  checklist_results: { item: string; checked: boolean }[] | null;
};
type Option = { id: number; name: string };
type Choice = { id: number; label: string };
type Holiday = { id: number; holiday_date: string; name: string };

const weekdayNames = ["월", "화", "수", "목", "금", "토", "일"];
const states = [
  ["pending", "예정 전체"],
  ["overdue", "지연"],
  ["today", "오늘 마감"],
  ["upcoming", "이후 예정"],
  ["done", "완료 이력"],
  ["skipped", "건너뜀"],
] as const;
const resultNames: Record<string, string> = { normal: "정상", action_needed: "조치 필요" };
const taskStatusNames = { active: "진행 중", paused: "일시중지", ended: "종료" };
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";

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

function summarize(task: Task) {
  const start = new Date(`${task.start_date}T00:00:00`);
  const every = task.repeat_every;
  const day = task.month_day ?? start.getDate();
  let text = "";
  if (task.frequency === "daily") text = every === 1 ? "매일" : `${every}일마다`;
  if (task.frequency === "weekly") {
    const days = task.weekdays.length ? task.weekdays : [(start.getDay() + 6) % 7];
    text = `${every === 1 ? "매주" : `${every}주마다`} ${days.map((d) => weekdayNames[d]).join("·")}`;
  }
  if (task.frequency === "monthly") text = `${every === 1 ? "매월" : `${every}개월마다`} ${day}일`;
  if (task.frequency === "yearly") {
    text = `${every === 1 ? "매년" : `${every}년마다`} ${task.month ?? start.getMonth() + 1}월 ${day}일`;
  }
  if (task.end_date) text += ` · ${task.end_date}까지`;
  if (task.max_count) text += ` · 총 ${task.max_count}회`;
  if (task.shift === "prev") text += " · 주말·공휴일은 앞 영업일로";
  if (task.shift === "next") text += " · 주말·공휴일은 뒤 영업일로";
  return text;
}

function dday(days: number | null) {
  if (days === null) return "";
  if (days < 0) return `${-days}일 지남`;
  return days === 0 ? "오늘" : `${days}일 남음`;
}

const emptyForm = () => ({
  title: "",
  target: "",
  customer_id: "",
  project_id: "",
  assignee_id: "",
  frequency: "monthly" as Task["frequency"],
  repeat_every: "1",
  weekdays: [] as number[],
  month_day: "",
  month: "",
  start_date: localDate(),
  end_date: "",
  max_count: "",
  shift: "none" as Task["shift"],
  lead_days: "1",
  repeat_alert_days: "",
  checklist: "",
  memo: "",
});

function Recurring({ user }: { user: User }) {
  const canManage = user.role !== "staff";
  const isAdmin = user.role === "admin";
  const [tab, setTab] = useState<"occurrences" | "tasks" | "holidays">("occurrences");
  const [state, setState] = useState<(typeof states)[number][0]>("pending");
  const [taskStatus, setTaskStatus] = useState("");
  const [occurrences, setOccurrences] = useState<Occurrence[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [holidays, setHolidays] = useState<Holiday[]>([]);
  const [users, setUsers] = useState<Option[]>([]);
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [documents, setDocuments] = useState<Choice[]>([]);
  const [files, setFiles] = useState<Choice[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Task | null>(null);
  const [completing, setCompleting] = useState<Occurrence | null>(null);
  const [done, setDone] = useState({
    date: localDate(), result: "normal", note: "", checked: [] as boolean[], document_id: "", file_id: "",
  });
  const [skipping, setSkipping] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [holidayForm, setHolidayForm] = useState({ date: "", name: "" });
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);

  const refresh = () => setVersion((v) => v + 1);

  useEffect(() => {
    api(`/api/recurring/occurrences?state=${state}&limit=100`).then(setOccurrences).catch(() => undefined);
  }, [state, version]);

  useEffect(() => {
    const params = new URLSearchParams({ limit: "100" });
    if (taskStatus) params.set("status", taskStatus);
    api(`/api/recurring/tasks?${params}`).then(setTasks).catch(() => undefined);
  }, [taskStatus, version]);

  useEffect(() => {
    api("/api/recurring/holidays").then(setHolidays).catch(() => undefined);
  }, [version]);

  useEffect(() => {
    Promise.all([
      api("/api/users"),
      api("/api/customers?limit=100"),
      api("/api/projects?limit=100"),
      api("/api/documents?limit=100"),
      api("/api/files?limit=100"),
    ])
      .then(([u, c, p, d, f]) => {
        setUsers(u);
        setCustomers(c);
        setProjects(p);
        setDocuments(d.map((x: { id: number; number: string; customer_name: string }) => ({ id: x.id, label: `${x.number} ${x.customer_name}` })));
        setFiles(f.map((x: { id: number; filename: string }) => ({ id: x.id, label: x.filename })));
      })
      .catch(() => undefined);
  }, []);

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

  function startEdit(task: Task) {
    setForm({
      title: task.title,
      target: task.target ?? "",
      customer_id: String(task.customer_id ?? ""),
      project_id: String(task.project_id ?? ""),
      assignee_id: String(task.assignee_id ?? ""),
      frequency: task.frequency,
      repeat_every: String(task.repeat_every),
      weekdays: task.weekdays,
      month_day: task.month_day === null ? "" : String(task.month_day),
      month: task.month === null ? "" : String(task.month),
      start_date: task.start_date,
      end_date: task.end_date ?? "",
      max_count: task.max_count === null ? "" : String(task.max_count),
      shift: task.shift,
      lead_days: task.lead_days.join(", "),
      repeat_alert_days: task.repeat_alert_days === null ? "" : String(task.repeat_alert_days),
      checklist: task.checklist.join("\n"),
      memo: task.memo ?? "",
    });
    setEditing(task);
    setTab("tasks");
  }

  function submitTask(event: FormEvent) {
    event.preventDefault();
    const leadDays = form.lead_days
      .split(/[,\s]+/)
      .filter(Boolean)
      .map(Number);
    if (leadDays.some((d) => !Number.isInteger(d) || d < 1 || d > 60)) {
      toast.error("미리 알림은 1~60 사이 숫자를 쉼표로 구분해 입력하세요. (예: 3, 1)");
      return;
    }
    if (form.end_date && form.end_date < form.start_date) {
      toast.error("종료일이 시작일보다 빠를 수 없습니다.");
      return;
    }
    const optional = (value: string) => (value ? Number(value) : null);
    const monthly = form.frequency === "monthly" || form.frequency === "yearly";
    const body = {
      title: form.title,
      target: form.target || null,
      customer_id: optional(form.customer_id),
      project_id: optional(form.project_id),
      assignee_id: optional(form.assignee_id),
      frequency: form.frequency,
      repeat_every: Number(form.repeat_every) || 1,
      weekdays: form.frequency === "weekly" ? form.weekdays : [],
      month_day: monthly ? optional(form.month_day) : null,
      month: form.frequency === "yearly" ? optional(form.month) : null,
      start_date: form.start_date,
      end_date: form.end_date || null,
      max_count: optional(form.max_count),
      shift: form.shift,
      lead_days: leadDays,
      repeat_alert_days: optional(form.repeat_alert_days),
      checklist: form.checklist.split("\n").map((s) => s.trim()).filter(Boolean),
      memo: form.memo || null,
    };
    run(async () => {
      await api(editing ? `/api/recurring/tasks/${editing.id}` : "/api/recurring/tasks", send(editing ? "PUT" : "POST", body));
      toast.success(editing ? "수정했습니다. 다음 예정일을 다시 계산했습니다." : "등록했습니다. 첫 예정일이 만들어졌습니다.");
      resetForm();
      refresh();
    });
  }

  const taskAction = (task: Task, action: "pause" | "resume" | "end") =>
    run(async () => {
      if (action === "end" && !window.confirm(`'${task.title}'을(를) 종료할까요? 남은 예정이 취소됩니다.`)) return;
      await api(`/api/recurring/tasks/${task.id}/${action}`, send("POST"));
      toast.success({ pause: "일시중지했습니다.", resume: "재개했습니다.", end: "종료했습니다." }[action]);
      refresh();
    });

  function openComplete(item: Occurrence) {
    setSkipping(null);
    setCompleting(item);
    setDone({ date: localDate(), result: "normal", note: "", checked: item.checklist.map(() => false), document_id: "", file_id: "" });
  }

  function submitDone(event: FormEvent) {
    event.preventDefault();
    if (!completing) return;
    if (done.date > localDate()) {
      toast.error("완료일에는 미래 날짜를 입력할 수 없습니다.");
      return;
    }
    const unchecked = completing.checklist.filter((_, i) => !done.checked[i]);
    if (unchecked.length > 0 && !done.note.trim()) {
      toast.error(`체크하지 않은 항목이 있습니다. 사유를 메모에 적으세요. (${unchecked.slice(0, 3).join(", ")})`);
      return;
    }
    if (done.result === "action_needed" && !done.note.trim()) {
      toast.error("조치가 필요한 내용을 메모에 적으세요.");
      return;
    }
    const target = completing;
    run(async () => {
      await api(
        `/api/recurring/occurrences/${target.id}/complete`,
        send("POST", {
          completed_date: done.date,
          result: done.result,
          note: done.note || null,
          checked: done.checked,
          document_id: done.document_id ? Number(done.document_id) : null,
          file_id: done.file_id ? Number(done.file_id) : null,
        }),
      );
      toast.success("점검 결과를 기록했습니다.");
      setCompleting(null);
      refresh();
    });
  }

  function submitSkip(event: FormEvent) {
    event.preventDefault();
    if (skipping === null) return;
    if (!reason.trim()) {
      toast.error("건너뛰는 사유를 입력하세요.");
      return;
    }
    const id = skipping;
    run(async () => {
      await api(`/api/recurring/occurrences/${id}/skip`, send("POST", { reason }));
      toast.success("건너뛰었습니다. 다음 예정이 만들어졌습니다.");
      setSkipping(null);
      setReason("");
      refresh();
    });
  }

  function submitHoliday(event: FormEvent) {
    event.preventDefault();
    if (!holidayForm.date || !holidayForm.name.trim()) {
      toast.error("날짜와 이름을 모두 입력하세요.");
      return;
    }
    run(async () => {
      await api("/api/recurring/holidays", send("POST", { holiday_date: holidayForm.date, name: holidayForm.name }));
      toast.success("공휴일을 등록했습니다.");
      setHolidayForm({ date: "", name: "" });
      refresh();
    });
  }

  const removeHoliday = (holiday: Holiday) =>
    run(async () => {
      if (!window.confirm(`${holiday.holiday_date} ${holiday.name}을(를) 삭제할까요?`)) return;
      await api(`/api/recurring/holidays/${holiday.id}`, send("DELETE"));
      toast.success("삭제했습니다.");
      refresh();
    });

  const canAct = (item: Occurrence) =>
    canManage || item.assignee_id === null || item.assignee_id === user.id;

  const select = (
    label: string,
    key: "customer_id" | "project_id" | "assignee_id",
    list: Option[],
  ) => (
    <label className="space-y-1">
      <span>{label}</span>
      <select value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} className={inputStyle}>
        <option value="">선택 안 함</option>
        {list.map((o) => (<option key={o.id} value={o.id}>{o.name}</option>))}
      </select>
    </label>
  );

  return (
    <>
      <div className="flex flex-wrap gap-2 text-sm">
        {([["occurrences", "일정"], ["tasks", "규칙 관리"], ["holidays", "공휴일"]] as const).map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={`rounded-lg px-4 py-2 ${tab === key ? "bg-blue-700 text-white" : "bg-white"}`}>
            {label}
          </button>
        ))}
      </div>

      {tab === "occurrences" && (
        <>
          <div className="flex flex-wrap gap-2 text-sm">
            {states.map(([key, label]) => (
              <button key={key} onClick={() => setState(key)}
                className={`rounded-full border px-3 py-1 ${state === key ? "border-blue-700 bg-blue-50" : "border-slate-300 bg-white"}`}>
                {label}
              </button>
            ))}
          </div>

          {occurrences.map((item) => (
            <article key={item.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
              <h2 className="font-semibold">
                {item.task_title} · {item.due_date} {item.status === "pending" && `(${dday(item.days_until)})`}{" "}
                {item.is_overdue && <span className="text-red-600">⚠ 지연</span>}
                {item.task_status === "paused" && <span className="text-amber-700"> (일시중지)</span>}
              </h2>
              <p className="text-slate-600">
                {item.customer_name && `${item.customer_name} · `}담당 {item.assignee_name ?? "미지정"} · {item.seq}회차
              </p>
              {item.status === "done" && (
                <div className="text-slate-600">
                  <p>
                    완료 {item.completed_date} · {item.completed_by_name} · {resultNames[item.result ?? ""] ?? item.result}
                    {item.note && ` · ${item.note}`}
                  </p>
                  {item.checklist_results && item.checklist_results.length > 0 && (
                    <ul className="mt-1">
                      {item.checklist_results.map((r) => (
                        <li key={r.item}>{r.checked ? "✔" : "✘"} {r.item}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              {item.status === "skipped" && <p className="text-slate-600">건너뜀 · {item.note}</p>}
              {item.status === "pending" && canAct(item) && (
                <div className="flex gap-2">
                  <button disabled={busy} onClick={() => openComplete(item)} className={buttonStyle}>완료 기록</button>
                  <button disabled={busy} onClick={() => { setCompleting(null); setSkipping(item.id); setReason(""); }} className={buttonStyle}>건너뛰기</button>
                </div>
              )}

              {completing?.id === item.id && (
                <form onSubmit={submitDone} className="grid gap-3 rounded-lg border border-slate-200 p-3 sm:grid-cols-2">
                  <label className="space-y-1"><span>완료일</span>
                    <input type="date" value={done.date} onChange={(e) => setDone({ ...done, date: e.target.value })} className={inputStyle} />
                  </label>
                  <label className="space-y-1"><span>점검 결과</span>
                    <select value={done.result} onChange={(e) => setDone({ ...done, result: e.target.value })} className={inputStyle}>
                      <option value="normal">정상</option>
                      <option value="action_needed">조치 필요</option>
                    </select>
                  </label>
                  {item.checklist.length > 0 && (
                    <div className="space-y-1 sm:col-span-2">
                      <span>점검표</span>
                      {item.checklist.map((text, index) => (
                        <label key={text} className="flex items-center gap-2">
                          <input type="checkbox" checked={done.checked[index] ?? false}
                            onChange={(e) => setDone({ ...done, checked: done.checked.map((c, i) => (i === index ? e.target.checked : c)) })} />
                          {text}
                        </label>
                      ))}
                    </div>
                  )}
                  <label className="space-y-1 sm:col-span-2"><span>메모 (미체크 항목·조치 필요 시 필수)</span>
                    <input maxLength={1000} value={done.note} onChange={(e) => setDone({ ...done, note: e.target.value })} className={inputStyle} />
                  </label>
                  <label className="space-y-1"><span>관련 문서</span>
                    <select value={done.document_id} onChange={(e) => setDone({ ...done, document_id: e.target.value })} className={inputStyle}>
                      <option value="">선택 안 함</option>
                      {documents.map((d) => (<option key={d.id} value={d.id}>{d.label}</option>))}
                    </select>
                  </label>
                  <label className="space-y-1"><span>점검 보고서 파일</span>
                    <select value={done.file_id} onChange={(e) => setDone({ ...done, file_id: e.target.value })} className={inputStyle}>
                      <option value="">선택 안 함</option>
                      {files.map((f) => (<option key={f.id} value={f.id}>{f.label}</option>))}
                    </select>
                  </label>
                  <div className="flex gap-2 sm:col-span-2">
                    <button type="submit" disabled={busy} className={primaryStyle}>기록</button>
                    <button type="button" onClick={() => setCompleting(null)} className={buttonStyle}>닫기</button>
                  </div>
                </form>
              )}

              {skipping === item.id && (
                <form onSubmit={submitSkip} className="flex flex-wrap items-end gap-2 rounded-lg border border-slate-200 p-3">
                  <label className="min-w-64 flex-1 space-y-1"><span>건너뛰는 사유</span>
                    <input maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} className={inputStyle} />
                  </label>
                  <button type="submit" disabled={busy} className={primaryStyle}>건너뛰기</button>
                  <button type="button" onClick={() => setSkipping(null)} className={buttonStyle}>닫기</button>
                </form>
              )}
            </article>
          ))}
          {occurrences.length === 0 && <p className="text-sm text-slate-500">해당하는 일정이 없습니다.</p>}
        </>
      )}

      {tab === "tasks" && (
        <>
          {canManage && (
            <form onSubmit={submitTask} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-3">
              {editing && <p className="font-semibold sm:col-span-2 xl:col-span-3">수정 중: {editing.title} (저장하면 다음 예정일을 다시 계산합니다)</p>}
              <label className="space-y-1"><span>업무명</span>
                <input required maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>대상 (장비·계약 등)</span>
                <input maxLength={200} value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} className={inputStyle} />
              </label>
              {select("담당자", "assignee_id", users)}
              {select("고객사", "customer_id", customers)}
              {select("프로젝트", "project_id", projects)}
              <label className="space-y-1"><span>반복</span>
                <select value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value as Task["frequency"] })} className={inputStyle}>
                  <option value="daily">매일 (N일마다)</option>
                  <option value="weekly">매주 (N주마다)</option>
                  <option value="monthly">매월 (N개월마다)</option>
                  <option value="yearly">매년 (N년마다)</option>
                </select>
              </label>
              <label className="space-y-1"><span>간격 (1이면 매번)</span>
                <input type="number" min={1} max={60} value={form.repeat_every} onChange={(e) => setForm({ ...form, repeat_every: e.target.value })} className={inputStyle} />
              </label>
              {form.frequency === "weekly" && (
                <div className="space-y-1">
                  <span>요일 (비우면 시작일의 요일)</span>
                  <div className="flex flex-wrap gap-2">
                    {weekdayNames.map((name, index) => (
                      <label key={name} className="flex items-center gap-1">
                        <input type="checkbox" checked={form.weekdays.includes(index)}
                          onChange={(e) => setForm({ ...form, weekdays: e.target.checked ? [...form.weekdays, index] : form.weekdays.filter((d) => d !== index) })} />
                        {name}
                      </label>
                    ))}
                  </div>
                </div>
              )}
              {form.frequency === "yearly" && (
                <label className="space-y-1"><span>월 (비우면 시작일의 월)</span>
                  <input type="number" min={1} max={12} value={form.month} onChange={(e) => setForm({ ...form, month: e.target.value })} className={inputStyle} />
                </label>
              )}
              {(form.frequency === "monthly" || form.frequency === "yearly") && (
                <label className="space-y-1"><span>일 (비우면 시작일의 일, 31은 말일)</span>
                  <input type="number" min={1} max={31} value={form.month_day} onChange={(e) => setForm({ ...form, month_day: e.target.value })} className={inputStyle} />
                </label>
              )}
              <label className="space-y-1"><span>시작일</span>
                <input type="date" required value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>종료일 (선택)</span>
                <input type="date" value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>총 횟수 (선택)</span>
                <input type="number" min={1} max={1000} value={form.max_count} onChange={(e) => setForm({ ...form, max_count: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>주말·공휴일 처리</span>
                <select value={form.shift} onChange={(e) => setForm({ ...form, shift: e.target.value as Task["shift"] })} className={inputStyle}>
                  <option value="none">그대로</option>
                  <option value="prev">앞 영업일로</option>
                  <option value="next">뒤 영업일로</option>
                </select>
              </label>
              <label className="space-y-1"><span>미리 알림 (며칠 전, 쉼표로 여러 개)</span>
                <input value={form.lead_days} onChange={(e) => setForm({ ...form, lead_days: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>지연 시 재알림 간격 (일, 선택)</span>
                <input type="number" min={1} max={30} value={form.repeat_alert_days} onChange={(e) => setForm({ ...form, repeat_alert_days: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1 sm:col-span-2"><span>점검표 (한 줄에 항목 하나)</span>
                <textarea rows={3} value={form.checklist} onChange={(e) => setForm({ ...form, checklist: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>메모</span>
                <input maxLength={2000} value={form.memo} onChange={(e) => setForm({ ...form, memo: e.target.value })} className={inputStyle} />
              </label>
              <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
                <button type="submit" disabled={busy} className={primaryStyle}>{editing ? "수정 저장" : "정기 업무 등록"}</button>
                {editing && <button type="button" onClick={resetForm} className={buttonStyle}>취소</button>}
              </div>
            </form>
          )}

          <select value={taskStatus} onChange={(e) => setTaskStatus(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
            <option value="">전체 상태</option>
            <option value="active">진행 중</option>
            <option value="paused">일시중지</option>
            <option value="ended">종료</option>
          </select>

          {tasks.map((task) => (
            <article key={task.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
              <h2 className="font-semibold">
                [{taskStatusNames[task.status]}] {task.title}{" "}
                {task.is_overdue && <span className="text-red-600">⚠ 지연</span>}
              </h2>
              <p className="text-slate-600">{summarize(task)}</p>
              <p className="text-slate-500">
                {task.target && `${task.target} · `}
                {task.customer_name && `${task.customer_name} · `}담당 {task.assignee_name ?? "미지정"} ·
                {" "}다음 예정 {task.next_due ?? "-"} {task.days_until !== null && `(${dday(task.days_until)})`} · 완료 {task.done_count}회
              </p>
              {canManage && task.status !== "ended" && (
                <div className="flex flex-wrap gap-2">
                  <button onClick={() => startEdit(task)} className={buttonStyle}>수정</button>
                  {task.status === "active" && <button disabled={busy} onClick={() => taskAction(task, "pause")} className={buttonStyle}>일시중지</button>}
                  {task.status === "paused" && <button disabled={busy} onClick={() => taskAction(task, "resume")} className={buttonStyle}>재개</button>}
                  <button disabled={busy} onClick={() => taskAction(task, "end")} className={`${buttonStyle} text-red-600`}>종료</button>
                </div>
              )}
            </article>
          ))}
          {tasks.length === 0 && <p className="text-sm text-slate-500">등록된 정기 업무가 없습니다.</p>}
        </>
      )}

      {tab === "holidays" && (
        <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <p className="text-slate-500">
            공휴일은 직접 등록합니다. 등록한 날짜는 앞으로 새로 계산되는 예정일부터 적용되며, 이미 만들어진 예정일은 바뀌지 않습니다.
          </p>
          {isAdmin && (
            <form onSubmit={submitHoliday} className="flex flex-wrap items-end gap-2">
              <label className="space-y-1"><span>날짜</span>
                <input type="date" value={holidayForm.date} onChange={(e) => setHolidayForm({ ...holidayForm, date: e.target.value })} className={inputStyle} />
              </label>
              <label className="space-y-1"><span>이름</span>
                <input maxLength={100} value={holidayForm.name} onChange={(e) => setHolidayForm({ ...holidayForm, name: e.target.value })} className={inputStyle} />
              </label>
              <button type="submit" disabled={busy} className={primaryStyle}>등록</button>
            </form>
          )}
          <ul className="space-y-1">
            {holidays.map((holiday) => (
              <li key={holiday.id} className="flex items-center gap-2">
                <span>{holiday.holiday_date} · {holiday.name}</span>
                {isAdmin && <button onClick={() => removeHoliday(holiday)} className={`${buttonStyle} text-red-600`}>삭제</button>}
              </li>
            ))}
            {holidays.length === 0 && <li className="text-slate-500">등록된 공휴일이 없습니다.</li>}
          </ul>
        </section>
      )}
    </>
  );
}

export default function RecurringPage() {
  return (
    <AppShell title="정기 업무">{(user) => <Recurring user={user} />}</AppShell>
  );
}