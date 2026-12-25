"use client";
import { useEffect, useState, FormEvent } from "react";
import AppShell from "../../components/AppShell";
import { toast } from "sonner";
type Row = {
  id: string;
  category: string;
  model: string;
  partner: string;
  ref: string;
  qty: number;
  price: number;
  start: string;
  end?: string;
  memo: string;
  by: string;
  updated: string;
};
type Project = {
  id: number;
  name: string;
  rows: Row[];
  history: Row[];
  totals: Record<string, number | null>;
};
type Report = {
  projects: Project[];
  prices: (Row & { pid: number })[];
  today: string;
};
const base = "/api/validator/operations";
const categories = [
  "매입",
  "판매",
  "비용",
  "발주",
  "납품",
  "장비",
  "라이선스",
  "유지보수",
  "RMA",
  "단종",
  "호환",
];
const tabs = [
  "프로젝트 손익",
  "공급사별 단가",
  "분할 납품",
  "자산·계약",
  "단종·호환",
];
const key = (s: string) => s.replace(/\s/g, "").toUpperCase();
const money = (n: number) => n.toLocaleString("ko-KR");
function days(date: string | undefined, today: string) {
  if (!date) return "—";
  const left = Math.round((Date.parse(date) - Date.parse(today)) / 86400000);
  return left < 0 ? "종료" : left === 0 ? "오늘 종료" : "D-" + left;
}
export default function Operations() {
  return <AppShell title="사업 관리">{() => <Panel />}</AppShell>;
}
function Panel() {
  const [data, set] = useState<Report>(),
    [pid, select] = useState(0),
    [cat, category] = useState("매입"),
    [editing, edit] = useState<Row>(),
    [busy, lock] = useState(false),
    [tab, show] = useState(0),
    [query, search] = useState(""),
    [part, component] = useState(""),
    [error, fail] = useState("");
  async function load() {
    try {
      const res = await fetch(base, { cache: "no-store" });
      if (!res.ok) throw Error();
      const result: Report = await res.json();
      select((prev) => prev || result.projects[0]?.id || 0);
      set(result);
      fail("");
    } catch {
      fail(
        "자료를 불러오지 못했습니다. 관리자·대표이사 권한과 연결 상태를 확인하세요.",
      );
    }
  }
  useEffect(() => {
    void load();
  }, []);
  const p = data?.projects.find((x) => x.id === pid) || data?.projects[0];
  if (error)
    return (
      <div role="alert">
        {error} <button onClick={load}>다시 조회</button>
      </div>
    );
  if (!data) return <p>자료 조회 중…</p>;
  if (!p) return <a href="/partners">먼저 거래처·프로젝트를 등록하세요 →</a>;
  const { rows, id } = p;
  const financial = categories.slice(0, 3).includes(cat);
  const all = data.projects.flatMap((x) =>
    x.rows
      .filter((r) => r.category === "매입")
      .map((r) => ({ ...r, pid: x.id })),
  );
  const prices = [...all, ...data.prices]
    .filter((x) => !query || key(x.model) === key(query))
    .sort((a, b) => Number(a.price) - Number(b.price));
  const lowest = new Map<string, number>();
  for (const x of prices)
    if (!lowest.has(key(x.model))) lowest.set(key(x.model), +x.price);
  const match = rows.find(
    (r) =>
      r.category === "호환" &&
      key(r.model) === key(query) &&
      key(r.ref) === key(part),
  );
  const orders = rows.filter((x) => ["발주", "납품"].includes(x.category));
  const pairs = Array.from(
    new Map(
      orders.map((x) => [JSON.stringify([key(x.ref), key(x.model)]), x]),
    ).values(),
  );
  const list = rows.filter((x) =>
    [
      categories.slice(0, 3),
      ["매입"],
      ["발주", "납품"],
      categories.slice(5, 9),
      categories.slice(9),
    ][tab].includes(x.category),
  );
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      f = new FormData(form);
    const entry = {
      ...Object.fromEntries(f),
      category: cat,
      qty: Number(f.get("qty")),
      price: Number(f.get("price")),
      end: f.get("end") || null,
    };
    lock(true);
    try {
      const res = await fetch(
        base + "/" + id + (editing ? "?replace=" + editing.id : ""),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(entry),
        },
      );
      if (!res.ok) return;
      form.reset();
      edit(undefined);
      await load();
    } catch {
      toast.error("저장 여부를 다시 조회하세요.");
    } finally {
      lock(false);
    }
  }
  return (
    <div className="dv space-y-5">
      <div className="flex flex-wrap gap-3 items-center">
        <select
          aria-label="프로젝트"
          disabled={busy}
          value={id}
          onChange={(e) => {
            select(+e.target.value);
            edit(undefined);
            search("");
            component("");
          }}
        >
          {data.projects.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
        <span>관리자 · 대표이사 전용　/　원화, VAT 제외</span>
      </div>
      <div className="flex gap-2 flex-wrap">
        {tabs.map((name, i) => (
          <button
            disabled={busy}
            key={name}
            className={i === tab ? "action" : ""}
            onClick={() => {
              show(i);
              category(["매입", "매입", "발주", "장비", "단종"][i]);
              edit(undefined);
              search("");
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {tab === 0 && (
        <section>
          <h3>프로젝트 손익</h3>
          <button
            className="mb-5"
            onClick={async () => {
              try {
                const res = await fetch("/api/validator/ledger.xlsx");
                if (!res.ok) return;
                const a = document.createElement("a");
                a.href = URL.createObjectURL(await res.blob());
                a.download = "ITNB-performance.xlsx";
                a.click();
                setTimeout(() => URL.revokeObjectURL(a.href), 30000);
                toast.success("실적 보고서 다운로드를 시작했습니다.");
              } catch {
                toast.error("실적 보고서를 내려받을 수 없습니다.");
              }
            }}
          >
            전체 월별·분기별 실적 Excel ↓
          </button>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-5">
            {Object.entries(p.totals).map(([k, v]) => (
              <div key={k}>
                {k}
                <strong className="block text-xl">
                  {v === null ? "—" : money(v) + (k === "이익률" ? "%" : "원")}
                </strong>
              </div>
            ))}
          </div>
          <p>
            등록한 판매액 − 매입액 − 부대비용 기준입니다. 검증 문서는 자동
            매출로 집계하지 않습니다.
          </p>
          {data.projects.map((x) => (
            <div key={x.id} className="my-3">
              <div className="flex justify-between">
                {x.name}
                <b>{money(x.totals.이익 || 0)}원</b>
              </div>
              <div className="h-2 bg-slate-100 rounded">
                <div
                  className="h-full rounded"
                  style={{
                    width:
                      (100 * Math.abs(x.totals.이익 || 0)) /
                        Math.max(
                          1,
                          ...data.projects.map((y) =>
                            Math.abs(y.totals.이익 || 0),
                          ),
                        ) +
                      "%",
                    background:
                      (x.totals.이익 || 0) < 0 ? "#dc5265" : "#0d9488",
                  }}
                />
              </div>
            </div>
          ))}
        </section>
      )}
      {tab === 1 && (
        <section>
          <h3>전체 프로젝트 · 과거 매입 단가</h3>
          <input
            placeholder="모델명 또는 제품번호 전체 입력"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <p>
            직접 등록한 매입과 최신 검토 완료 문서를 함께 표시합니다. 문서는
            검증 등록일 기준이며 사양·보증·세금 조건을 별도로 확인하세요.
          </p>
          <table>
            <thead>
              <tr>
                {[
                  "모델",
                  "공급사",
                  "단가",
                  "동일 모델 최저가 대비",
                  "일자",
                  "출처",
                  "프로젝트",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {prices.map((r, i) => (
                <tr key={i}>
                  <td>{r.model}</td>
                  <td>{r.partner || "미상"}</td>
                  <td>{money(+r.price)}</td>
                  <td>+{money(+r.price - (lowest.get(key(r.model)) ?? 0))}</td>
                  <td>{r.start}</td>
                  <td>{r.ref || "장부"}</td>
                  <td>{data.projects.find((p) => p.id === r.pid)?.name}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!prices.length && "일치하는 단가가 없습니다."}
        </section>
      )}
      {tab === 2 && (
        <section>
          <h3>발주번호별 납품 현황</h3>
          {!pairs.length && "발주와 납품을 같은 번호로 등록하세요."}
          {pairs.map((x, i) => {
            const group = orders.filter(
              (r) => key(r.ref) === key(x.ref) && key(r.model) === key(x.model),
            );
            const order = group.find((r) => r.category === "발주")?.qty || 0,
              done = group
                .filter((r) => r.category === "납품")
                .reduce((s, r) => s + r.qty, 0);
            return (
              <div key={i} className="my-4">
                {x.ref}　{x.model}　납품 {done} / 발주 {order}　
                <b>
                  {done > order
                    ? "초과 " + (done - order)
                    : "미납 " + (order - done)}
                </b>
                <progress
                  className="w-full accent-teal-600"
                  max={order || 1}
                  value={done}
                />
              </div>
            );
          })}
        </section>
      )}
      {tab === 3 && (
        <section>
          <h3>보증·계약 만료 예정</h3>
          {[30, 60, 90].map((n) => (
            <p key={n}>
              {n}일 이내　
              {
                list.filter(
                  (r) =>
                    r.end &&
                    r.end >= data.today &&
                    Date.parse(r.end) - Date.parse(data.today) <= n * 86400000,
                ).length
              }
              건
            </p>
          ))}
          <p>
            장비는 시리얼별로 한 건씩 등록하고 설치 위치와 교체 이력은 메모에
            기록하세요.
          </p>
        </section>
      )}
      {tab === 4 && (
        <section>
          <h3>등록된 제조사 기준 조회</h3>
          <div className="flex gap-3">
            <input
              placeholder="장비 모델"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
            <input
              placeholder="부품번호"
              value={part}
              onChange={(e) => component(e.target.value)}
            />
          </div>
          <p>
            호환성　{match ? match.partner + " · " + match.memo : "확인 불가"}
          </p>
          <p>
            단종　
            {rows
              .filter(
                (r) => r.category === "단종" && key(r.model) === key(query),
              )
              .map((r) =>
                r.end && r.end <= data.today
                  ? "지원 종료"
                  : r.start <= data.today
                    ? "판매 종료"
                    : "판매 종료 예정 " + r.start,
              )
              .join(", ") || "확인 불가"}
          </p>
        </section>
      )}
      <section id="entry">
        <h3>{editing ? "기록 수정" : "내역 등록"}</h3>
        <form key={id + cat + (editing?.id || "")} onSubmit={save}>
          <fieldset
            disabled={busy}
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
          >
            <label>
              유형
              <select
                disabled={!!editing}
                className="block w-full"
                value={cat}
                onChange={(e) => category(e.target.value)}
              >
                {[
                  categories.slice(0, 3),
                  ["매입"],
                  ["발주", "납품"],
                  categories.slice(5, 9),
                  categories.slice(9),
                ][tab].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <label>
              모델·제품번호 또는 비용명
              <input
                name="model"
                required
                maxLength={120}
                defaultValue={editing?.model}
              />
            </label>
            <label>
              {cat === "호환" ? "판정" : "거래처"}
              {cat === "호환" ? (
                <select
                  className="block"
                  name="partner"
                  defaultValue={editing?.partner}
                >
                  <option>호환</option>
                  <option>미지원</option>
                </select>
              ) : (
                <input
                  name="partner"
                  required={financial}
                  maxLength={120}
                  defaultValue={editing?.partner}
                />
              )}
            </label>
            <label>
              {cat === "호환"
                ? "부품번호"
                : cat === "장비" || cat === "RMA"
                  ? "시리얼번호"
                  : "발주번호·식별번호"}
              <input
                name="ref"
                required={["장비", "RMA", "발주", "납품", "호환"].includes(cat)}
                maxLength={120}
                defaultValue={editing?.ref}
              />
            </label>
            <label>
              수량
              <input
                type="number"
                name="qty"
                required
                min={1}
                max={cat === "장비" ? 1 : 1000000}
                defaultValue={editing?.qty || 1}
              />
            </label>
            {financial && (
              <label>
                단가 (원)
                <input
                  type="number"
                  required
                  name="price"
                  min={1}
                  max={999999999999}
                  defaultValue={editing?.price}
                />
              </label>
            )}
            <label>
              {cat === "단종" ? "판매 종료일" : "기준일·시작일"}
              <input
                required
                type="date"
                name="start"
                defaultValue={editing?.start || data.today}
              />
            </label>
            <label>
              {cat === "단종" ? "지원 종료일" : "만료일·종료일"}
              <input
                type="date"
                name="end"
                required={["단종", "유지보수", "라이선스"].includes(cat)}
                defaultValue={editing?.end}
              />
            </label>
            <label>
              {tab === 4 ? "제조사 자료 출처" : "메모 · 설치 위치 등"}
              <input
                required={tab === 4}
                name="memo"
                maxLength={300}
                defaultValue={editing?.memo}
              />
            </label>
            <button className="action">{busy ? "저장 중…" : "저장"}</button>
            {editing && (
              <button type="button" onClick={() => edit(undefined)}>
                취소
              </button>
            )}
          </fieldset>
        </form>
      </section>
      <section>
        <h3>선택 프로젝트 등록 내역</h3>
        <table>
          <thead>
            <tr>
              {[
                "유형",
                "모델",
                "거래처·판정",
                "번호",
                "수량",
                "단가",
                "기준일",
                "종료일",
                "메모",
                "작성자",
                "관리",
              ].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id}>
                {[
                  r.category,
                  r.model,
                  r.partner,
                  r.ref,
                  r.qty,
                  money(r.price),
                  r.start,
                  r.end ? r.end + " " + days(r.end, data.today) : "—",
                  r.memo,
                  r.by,
                ].map((x, i) => (
                  <td key={i}>{x}</td>
                ))}
                <td>
                  <button
                    disabled={busy}
                    onClick={() => {
                      category(r.category);
                      edit(r);
                      document.querySelector("#entry")?.scrollIntoView();
                    }}
                  >
                    수정
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!list.length && "등록된 내역이 없습니다."}
        <details>
          <summary>프로젝트 수정 전 기록 ({p.history.length})</summary>
          {p.history.map((x) => (
            <p key={x.id}>
              {x.updated.slice(0, 16).replace("T", " ")} · {x.by} · {x.category}{" "}
              · {x.model} · {x.partner} · {x.ref} · {x.qty}개 · {money(x.price)}
              원 · {x.start} ~ {x.end} · {x.memo}
            </p>
          ))}
        </details>
      </section>
    </div>
  );
}
