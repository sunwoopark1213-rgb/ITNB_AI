"use client";

import { FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import AppShell, { User } from "../../components/AppShell";

type Period = {
  label: string;
  revenue_target: number | null;
  revenue: number;
  revenue_rate: number | null;
  order_target: number | null;
  orders: number;
  order_rate: number | null;
  gross_profit_target: number | null;
  gross_profit: number;
  gross_profit_rate: number | null;
};
type Summary = {
  year: number;
  mode: string;
  mode_label: string;
  as_of: string;
  basis: string;
  source: string;
  has_data: boolean;
  annual: Period;
  quarters: Period[];
  months: Period[];
  backlog: number;
  backlog_count: number;
  by_customer: { name: string; orders: number; revenue: number; gross_profit: number }[];
  reference: { pipeline_count: number; reference_size_total: number; participation_total: number; note: string };
};
type Revenue = { id: number; rev_date: string; amount: number; cost_amount: number; note: string | null };
type Deal = {
  id: number;
  title: string;
  customer_id: number | null;
  customer_name: string;
  project_id: number | null;
  project_name: string | null;
  status: "pipeline" | "ordered" | "cancelled";
  reference_size: number | null;
  participation_amount: number | null;
  order_amount: number | null;
  order_date: string | null;
  memo: string | null;
  is_demo: boolean;
  revenue_total: number;
  gross_profit: number;
  margin: number | null;
  backlog: number | null;
  revenues: Revenue[];
};
type Option = { id: number; name: string };

const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";
const statusNames = { pipeline: "수주 전", ordered: "수주", cancelled: "취소" };
const metrics = [
  { key: "revenue", label: "매출 목표" },
  { key: "orders", label: "수주 목표" },
  { key: "gross_profit", label: "매출총이익 목표" },
] as const;
const targetRows = [
  { type: "year", period: 0, label: "연" },
  ...[1, 2, 3, 4].map((q) => ({ type: "quarter", period: q, label: `${q}분기` })),
  ...Array.from({ length: 12 }, (_, i) => ({ type: "month", period: i + 1, label: `${i + 1}월` })),
];

const won = (value: number | null) => {
  if (value === null) return "-";
  const base = `${value.toLocaleString("ko-KR")}원`;
  return Math.abs(value) >= 1e8 ? `${base} (약 ${Number((value / 1e8).toFixed(2))}억)` : base;
};
const percent = (value: number | null) => (value === null ? "목표 없음" : `${value}%`);

// "150억", "3,000만", "1500000" 모두 입력 가능. 빈 칸은 null, 잘못된 값은 NaN
function parseWon(text: string): number | null {
  const cleaned = text.replace(/[,\s원]/g, "");
  if (!cleaned) return null;
  const match = cleaned.match(/^(\d+(?:\.\d+)?)(억|만)?$/);
  if (!match) return NaN;
  const unit = match[2] === "억" ? 1e8 : match[2] === "만" ? 1e4 : 1;
  const value = Math.round(Number(match[1]) * unit);
  return Number.isSafeInteger(value) ? value : NaN;
}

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

const emptyDeal = () => ({
  title: "",
  customer_id: "",
  project_id: "",
  status: "ordered" as "pipeline" | "ordered",
  reference_size: "",
  participation_amount: "",
  order_amount: "",
  order_date: "",
  memo: "",
});

function Business({ user }: { user: User }) {
  const isAdmin = user.role === "admin";
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [mode, setMode] = useState<"actual" | "demo">("actual");
  const [tab, setTab] = useState<"summary" | "deals" | "targets">("summary");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [grid, setGrid] = useState<Record<string, string>>({});
  const [version, setVersion] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [dealForm, setDealForm] = useState(emptyDeal);
  const [editing, setEditing] = useState<Deal | null>(null);
  const [revenueFor, setRevenueFor] = useState<number | null>(null);
  const [revenue, setRevenue] = useState({ date: localDate(), amount: "", cost: "", note: "" });
  const [reportMonth, setReportMonth] = useState(new Date().getMonth() + 1);
  const [report, setReport] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = () => setVersion((v) => v + 1);

  useEffect(() => {
    api(`/api/business/summary?year=${year}&mode=${mode}`).then(setSummary).catch(() => undefined);
  }, [year, mode, version]);

  useEffect(() => {
    const params = new URLSearchParams({ mode, limit: "100" });
    if (statusFilter) params.set("status", statusFilter);
    api(`/api/business/deals?${params}`).then(setDeals).catch(() => undefined);
  }, [mode, statusFilter, version]);

  useEffect(() => {
    Promise.all([api("/api/customers?limit=100"), api("/api/projects?limit=100")])
      .then(([c, p]) => {
        setCustomers(c);
        setProjects(p);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    api(`/api/business/targets?year=${year}`)
      .then((list: { period_type: string; period: number; metric: string; amount: number }[]) => {
        const next: Record<string, string> = {};
        for (const t of list) next[`${t.period_type}:${t.period}:${t.metric}`] = String(t.amount);
        setGrid(next);
      })
      .catch(() => undefined);
  }, [year, version]);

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

  function resetDeal() {
    setDealForm(emptyDeal());
    setEditing(null);
  }

  function startEdit(deal: Deal) {
    setDealForm({
      title: deal.title,
      customer_id: String(deal.customer_id ?? ""),
      project_id: String(deal.project_id ?? ""),
      status: deal.status === "cancelled" ? "ordered" : deal.status,
      reference_size: deal.reference_size === null ? "" : String(deal.reference_size),
      participation_amount: deal.participation_amount === null ? "" : String(deal.participation_amount),
      order_amount: deal.order_amount === null ? "" : String(deal.order_amount),
      order_date: deal.order_date ?? "",
      memo: deal.memo ?? "",
    });
    setEditing(deal);
    setTab("deals");
  }

  function submitDeal(event: FormEvent) {
    event.preventDefault();
    const amounts = {
      reference_size: parseWon(dealForm.reference_size),
      participation_amount: parseWon(dealForm.participation_amount),
      order_amount: parseWon(dealForm.order_amount),
    };
    const names: Record<string, string> = {
      reference_size: "참고 규모",
      participation_amount: "ITNB 참여 금액",
      order_amount: "수주금액",
    };
    for (const [key, value] of Object.entries(amounts)) {
      if (Number.isNaN(value)) {
        toast.error(`${names[key]}을(를) 숫자로 입력하세요. (예: 150억, 3000만, 1500000)`);
        return;
      }
    }
    if (!dealForm.customer_id) {
      toast.error("고객사를 선택하세요.");
      return;
    }
    if (dealForm.status === "ordered") {
      if (!amounts.order_amount || !dealForm.order_date) {
        toast.error("수주 건에는 수주금액과 수주일이 필요합니다.");
        return;
      }
    }
    const ordered = dealForm.status === "ordered";
    const body = {
      title: dealForm.title,
      customer_id: Number(dealForm.customer_id),
      project_id: dealForm.project_id ? Number(dealForm.project_id) : null,
      status: dealForm.status,
      reference_size: amounts.reference_size,
      participation_amount: amounts.participation_amount,
      order_amount: ordered ? amounts.order_amount : null,
      order_date: ordered ? dealForm.order_date : null,
      memo: dealForm.memo || null,
      ...(editing ? {} : { is_demo: mode === "demo" }),
    };
    run(async () => {
      await api(editing ? `/api/business/deals/${editing.id}` : "/api/business/deals", send(editing ? "PUT" : "POST", body));
      toast.success("저장했습니다.");
      resetDeal();
      refresh();
    });
  }

  const cancelDeal = (deal: Deal) =>
    run(async () => {
      if (!window.confirm(`'${deal.title}' 거래를 취소할까요?`)) return;
      await api(`/api/business/deals/${deal.id}/cancel`, send("POST"));
      toast.success("취소했습니다.");
      refresh();
    });

  function submitRevenue(event: FormEvent) {
    event.preventDefault();
    if (revenueFor === null) return;
    const amount = parseWon(revenue.amount);
    const cost = parseWon(revenue.cost) ?? 0;
    if (!revenue.date) {
      toast.error("매출일을 입력하세요.");
      return;
    }
    if (!amount || Number.isNaN(amount) || amount <= 0) {
      toast.error("매출액을 0보다 큰 숫자로 입력하세요.");
      return;
    }
    if (Number.isNaN(cost)) {
      toast.error("매입원가를 숫자로 입력하세요. 없으면 비워 두세요.");
      return;
    }
    run(async () => {
      await api(
        `/api/business/deals/${revenueFor}/revenues`,
        send("POST", { rev_date: revenue.date, amount, cost_amount: cost, note: revenue.note || null }),
      );
      toast.success("매출을 기록했습니다.");
      setRevenue({ date: localDate(), amount: "", cost: "", note: "" });
      refresh();
    });
  }

  const deleteRevenue = (item: Revenue) =>
    run(async () => {
      if (!window.confirm(`${item.rev_date} ${won(item.amount)} 매출 기록을 삭제할까요?`)) return;
      await api(`/api/business/revenues/${item.id}`, send("DELETE"));
      toast.success("삭제했습니다.");
      refresh();
    });

  function saveTargets() {
    const items: { period_type: string; period: number; metric: string; amount: number | null }[] = [];
    for (const row of targetRows) {
      for (const metric of metrics) {
        const value = parseWon(grid[`${row.type}:${row.period}:${metric.key}`] ?? "");
        if (Number.isNaN(value)) {
          toast.error(`${row.label} ${metric.label}을(를) 숫자로 입력하세요. (예: 150억)`);
          return;
        }
        items.push({ period_type: row.type, period: row.period, metric: metric.key, amount: value });
      }
    }
    run(async () => {
      await api(`/api/business/targets/${year}`, send("PUT", { items }));
      toast.success("목표를 저장했습니다.");
      refresh();
    });
  }

  const makeReport = () =>
    run(async () => {
      const result = await api(`/api/business/report?year=${year}&month=${reportMonth}&mode=${mode}`);
      setReport(result.text);
    });

  function download() {
    const url = URL.createObjectURL(new Blob([report], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `business-report-${year}-${reportMonth}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const periodRow = (p: Period) => (
    <tr key={p.label} className="border-t border-slate-100">
      <td className="p-2">{p.label}</td>
      <td className="p-2">{won(p.revenue_target)}</td>
      <td className="p-2">{won(p.revenue)}</td>
      <td className="p-2">
        <div className="flex items-center gap-2">
          <div className="h-2 w-20 rounded bg-slate-200">
            <div className="h-2 rounded bg-blue-700" style={{ width: `${Math.min(p.revenue_rate ?? 0, 100)}%` }} />
          </div>
          {percent(p.revenue_rate)}
        </div>
      </td>
      <td className="p-2">{won(p.orders)}</td>
      <td className="p-2">{percent(p.order_rate)}</td>
      <td className="p-2">{won(p.gross_profit)}</td>
    </tr>
  );
  const periodHead = (
    <thead className="bg-slate-50">
      <tr>
        {["기간", "매출 목표", "매출", "매출 달성률", "수주", "수주 달성률", "매출총이익"].map((h) => (
          <th key={h} className="p-2">{h}</th>
        ))}
      </tr>
    </thead>
  );
  const select = (label: string, key: "customer_id" | "project_id", list: Option[], required = false) => (
    <label className="space-y-1">
      <span>{label}</span>
      <select value={dealForm[key]} required={required}
        onChange={(e) => setDealForm({ ...dealForm, [key]: e.target.value })} className={inputStyle}>
        <option value="">{required ? "선택" : "선택 안 함"}</option>
        {list.map((o) => (<option key={o.id} value={o.id}>{o.name}</option>))}
      </select>
    </label>
  );
  const money = (label: string, key: "reference_size" | "participation_amount" | "order_amount") => (
    <label className="space-y-1">
      <span>{label}</span>
      <input value={dealForm[key]} inputMode="decimal" placeholder="예: 150억, 3000만"
        onChange={(e) => setDealForm({ ...dealForm, [key]: e.target.value })} className={inputStyle} />
    </label>
  );

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label className="flex items-center gap-2">
          연도
          <input type="number" min={2000} max={2100} value={year}
            onChange={(e) => setYear(Number(e.target.value) || thisYear)}
            className="w-24 rounded-lg border border-slate-300 bg-white px-3 py-2" />
        </label>
        <select value={mode} onChange={(e) => setMode(e.target.value as "actual" | "demo")}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="actual">실제 실적</option>
          <option value="demo">DEMO 실적</option>
        </select>
        {(["summary", "deals", "targets"] as const).map((name) => (
          <button key={name} onClick={() => setTab(name)}
            className={`rounded-lg px-4 py-2 ${tab === name ? "bg-blue-700 text-white" : "bg-white"}`}>
            {name === "summary" ? "요약" : name === "deals" ? "거래·매출" : "목표 설정"}
          </button>
        ))}
      </div>
      {mode === "demo" && (
        <p className="rounded-lg bg-amber-100 p-3 text-sm text-amber-800">
          DEMO 실적입니다. 실제 경영 실적이 아니며 실제 실적과 합산되지 않습니다.
        </p>
      )}

      {tab === "summary" && summary && (
        <section className="space-y-4">
          <p className="text-xs text-slate-500">
            {summary.mode_label} · {summary.basis} · 기준일 {summary.as_of} · 출처: {summary.source}
          </p>
          {!summary.has_data && (
            <p className="rounded-lg bg-white p-4 text-sm text-slate-600">
              입력된 거래·매출 데이터가 없습니다. &quot;거래·매출&quot; 탭에서 입력하면 반영됩니다.
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {[
              { title: `${summary.year}년 매출`, value: won(summary.annual.revenue), sub: `목표 ${won(summary.annual.revenue_target)} · 달성률 ${percent(summary.annual.revenue_rate)}` },
              { title: "수주", value: won(summary.annual.orders), sub: `목표 ${won(summary.annual.order_target)} · 달성률 ${percent(summary.annual.order_rate)}` },
              { title: "매출총이익", value: won(summary.annual.gross_profit), sub: `목표 ${won(summary.annual.gross_profit_target)} · 달성률 ${percent(summary.annual.gross_profit_rate)}` },
              { title: "수주잔고", value: won(summary.backlog), sub: `${summary.backlog_count}건 (수주금액 − 기록된 매출)` },
            ].map((card) => (
              <div key={card.title} className="rounded-2xl bg-white p-4 text-sm shadow-sm">
                <p className="text-slate-500">{card.title}</p>
                <p className="mt-1 text-lg font-semibold">{card.value}</p>
                <p className="mt-1 text-xs text-slate-500">{card.sub}</p>
              </div>
            ))}
          </div>

          <div className="overflow-x-auto rounded-2xl bg-white p-3 shadow-sm">
            <table className="w-full whitespace-nowrap text-left text-sm">
              {periodHead}
              <tbody>
                {summary.quarters.map(periodRow)}
                {summary.months.map(periodRow)}
              </tbody>
            </table>
          </div>

          <div className="grid gap-3 lg:grid-cols-2">
            <div className="rounded-2xl bg-white p-4 text-sm shadow-sm">
              <h2 className="mb-2 font-semibold">고객사별 (연간, 상위 10)</h2>
              {summary.by_customer.map((row) => (
                <p key={row.name}>{row.name}: 수주 {won(row.orders)} · 매출 {won(row.revenue)} · 매출총이익 {won(row.gross_profit)}</p>
              ))}
              {summary.by_customer.length === 0 && <p className="text-slate-500">데이터 없음</p>}
            </div>
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm shadow-sm">
              <h2 className="mb-2 font-semibold">참고 (합산하지 않음)</h2>
              <p>수주 전 {summary.reference.pipeline_count}건</p>
              <p>전체 프로젝트 규모 합계 {won(summary.reference.reference_size_total)}</p>
              <p>ITNB 참여 금액 합계 {won(summary.reference.participation_total)}</p>
              <p className="mt-2 text-xs text-slate-600">{summary.reference.note}</p>
            </div>
          </div>

          <div className="space-y-2 rounded-2xl bg-white p-4 text-sm shadow-sm">
            <h2 className="font-semibold">월간 경영 보고서</h2>
            <div className="flex flex-wrap items-center gap-2">
              <select value={reportMonth} onChange={(e) => setReportMonth(Number(e.target.value))}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2">
                {Array.from({ length: 12 }, (_, i) => (<option key={i} value={i + 1}>{i + 1}월</option>))}
              </select>
              <button onClick={makeReport} disabled={busy} className={primaryStyle}>보고서 만들기</button>
              {report && <button onClick={download} className={buttonStyle}>내려받기</button>}
            </div>
            {report && (
              <textarea value={report} onChange={(e) => setReport(e.target.value)} rows={22}
                className="w-full rounded-lg border border-slate-300 bg-white p-3" />
            )}
          </div>
        </section>
      )}

      {tab === "deals" && (
        <>
          <form onSubmit={submitDeal} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2 xl:grid-cols-3">
            {editing && <p className="font-semibold sm:col-span-2 xl:col-span-3">수정 중: {editing.title}</p>}
            <label className="space-y-1">
              <span>건명</span>
              <input required maxLength={200} value={dealForm.title}
                onChange={(e) => setDealForm({ ...dealForm, title: e.target.value })} className={inputStyle} />
            </label>
            {select("고객사", "customer_id", customers, true)}
            {select("프로젝트", "project_id", projects)}
            <label className="space-y-1">
              <span>단계</span>
              <select value={dealForm.status}
                onChange={(e) => setDealForm({ ...dealForm, status: e.target.value as "pipeline" | "ordered" })}
                className={inputStyle}>
                <option value="ordered">수주</option>
                <option value="pipeline">수주 전 (전망·영업 중)</option>
              </select>
            </label>
            {dealForm.status === "ordered" ? (
              <>
                {money("수주금액 (부가세 제외)", "order_amount")}
                <label className="space-y-1">
                  <span>수주일</span>
                  <input type="date" value={dealForm.order_date}
                    onChange={(e) => setDealForm({ ...dealForm, order_date: e.target.value })} className={inputStyle} />
                </label>
              </>
            ) : (
              <>
                {money("전체 프로젝트 규모 (참고)", "reference_size")}
                {money("ITNB 참여 금액 (참고)", "participation_amount")}
              </>
            )}
            <label className="space-y-1 sm:col-span-2 xl:col-span-3">
              <span>메모</span>
              <input maxLength={2000} value={dealForm.memo}
                onChange={(e) => setDealForm({ ...dealForm, memo: e.target.value })} className={inputStyle} />
            </label>
            <p className="text-xs text-slate-500 sm:col-span-2 xl:col-span-3">
              {editing
                ? "저장 구분(실제/DEMO)은 만든 뒤 바꿀 수 없습니다."
                : `지금 선택한 '${mode === "demo" ? "DEMO 실적" : "실제 실적"}'으로 저장됩니다.`}
              {" "}수주 전 건의 참고 규모는 수주·매출에 합산되지 않습니다.
            </p>
            <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
              <button type="submit" disabled={busy} className={primaryStyle}>{editing ? "수정 저장" : "거래 등록"}</button>
              {editing && <button type="button" onClick={resetDeal} className={buttonStyle}>취소</button>}
            </div>
          </form>

          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
            <option value="">전체 단계</option>
            <option value="pipeline">수주 전</option>
            <option value="ordered">수주</option>
            <option value="cancelled">취소</option>
          </select>

          {deals.map((deal) => (
            <article key={deal.id} className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
              <h2 className="font-semibold">[{statusNames[deal.status]}] {deal.title} · {deal.customer_name}</h2>
              {deal.status === "pipeline" ? (
                <p className="text-slate-600">
                  전체 규모 {won(deal.reference_size)} · 참여 금액 {won(deal.participation_amount)} (참고, 합산 안 함)
                </p>
              ) : (
                <p className="text-slate-600">
                  수주 {won(deal.order_amount)} ({deal.order_date}) · 매출 {won(deal.revenue_total)} · 매출총이익{" "}
                  {won(deal.gross_profit)}{deal.margin !== null && ` (${deal.margin}%)`} · 수주잔고 {won(deal.backlog)}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                {deal.status !== "cancelled" && <button onClick={() => startEdit(deal)} className={buttonStyle}>수정</button>}
                {deal.status === "ordered" && (
                  <button onClick={() => setRevenueFor(revenueFor === deal.id ? null : deal.id)} className={buttonStyle}>
                    매출 기록
                  </button>
                )}
                {deal.status !== "cancelled" && (
                  <button disabled={busy} onClick={() => cancelDeal(deal)} className={`${buttonStyle} text-red-600`}>취소</button>
                )}
              </div>
              {revenueFor === deal.id && (
                <div className="space-y-2 rounded-lg border border-slate-200 p-3">
                  <ul className="space-y-1">
                    {deal.revenues.map((item) => (
                      <li key={item.id} className="flex flex-wrap items-center gap-2">
                        <span>
                          {item.rev_date} · 매출 {won(item.amount)} · 원가 {won(item.cost_amount)}
                          {item.note && ` · ${item.note}`}
                        </span>
                        <button onClick={() => deleteRevenue(item)} className={`${buttonStyle} text-red-600`}>삭제</button>
                      </li>
                    ))}
                    {deal.revenues.length === 0 && <li className="text-slate-500">기록된 매출이 없습니다.</li>}
                  </ul>
                  <form onSubmit={submitRevenue} className="flex flex-wrap items-end gap-2">
                    <label className="space-y-1"><span>매출일</span>
                      <input type="date" value={revenue.date} onChange={(e) => setRevenue({ ...revenue, date: e.target.value })} className={inputStyle} />
                    </label>
                    <label className="space-y-1"><span>매출액 (부가세 제외)</span>
                      <input value={revenue.amount} onChange={(e) => setRevenue({ ...revenue, amount: e.target.value })} className={inputStyle} />
                    </label>
                    <label className="space-y-1"><span>매입원가</span>
                      <input value={revenue.cost} onChange={(e) => setRevenue({ ...revenue, cost: e.target.value })} className={inputStyle} />
                    </label>
                    <label className="space-y-1"><span>메모</span>
                      <input maxLength={500} value={revenue.note} onChange={(e) => setRevenue({ ...revenue, note: e.target.value })} className={inputStyle} />
                    </label>
                    <button type="submit" disabled={busy} className={primaryStyle}>매출 기록</button>
                  </form>
                </div>
              )}
            </article>
          ))}
          {deals.length === 0 && <p className="text-sm text-slate-500">표시할 거래가 없습니다.</p>}
        </>
      )}

      {tab === "targets" && (
        <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">{year}년 목표</h2>
          <p className="text-slate-500">
            분기·연 목표를 비워 두면 아래 단계(월·분기) 목표의 합계를 씁니다. 금액은 부가세 제외이고, 비운 칸은 목표 없음입니다.
            {!isAdmin && " 목표는 관리자만 수정할 수 있습니다."}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full whitespace-nowrap text-left">
              <thead className="bg-slate-50">
                <tr><th className="p-2">기간</th>{metrics.map((m) => (<th key={m.key} className="p-2">{m.label}</th>))}</tr>
              </thead>
              <tbody>
                {targetRows.map((row) => (
                  <tr key={`${row.type}${row.period}`} className="border-t border-slate-100">
                    <td className="p-2">{row.label}</td>
                    {metrics.map((m) => {
                      const key = `${row.type}:${row.period}:${m.key}`;
                      return (
                        <td key={key} className="p-1">
                          <input value={grid[key] ?? ""} disabled={!isAdmin}
                            onChange={(e) => setGrid({ ...grid, [key]: e.target.value })}
                            className="w-44 rounded-lg border border-slate-300 bg-white px-2 py-1" />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {isAdmin && <button onClick={saveTargets} disabled={busy} className={primaryStyle}>목표 저장</button>}
        </section>
      )}
    </>
  );
}

export default function BusinessPage() {
  return (
    <AppShell title="경영·영업 실적">
      {(user) =>
        user.role === "staff" ? (
          <p className="text-sm text-slate-600">경영 실적은 관리자·임원만 볼 수 있습니다.</p>
        ) : (
          <Business user={user} />
        )
      }
    </AppShell>
  );
}