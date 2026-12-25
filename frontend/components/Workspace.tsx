"use client";
import { useState, useEffect, FormEvent } from "react";
import Link from "next/link";
import Charts from "./Charts";
import { toast } from "sonner";
import AppShell from "./AppShell";
type Grant = { role: string; price: string; download: boolean };
type Rule = {
  kind: string;
  required: string[];
  mapping: Record<string, string>;
  rate: number;
  rounding: string;
  partial: boolean;
  price: boolean;
  note: string;
  version: number;
  by: string;
  date: string;
};
type Project = {
  id: number;
  name: string;
  customer: string;
  supplier: string;
  contract: string;
  order: string;
  memo: string;
  members: Record<string, Grant>;
  rules: Rule[];
  version: number;
  grant: Grant;
};
type Info = {
  manage: boolean;
  projects: Project[];
  existing: Project[];
  users: { id: number; name: string; department: string }[];
  keys: string[];
  types: string[];
  storage: string;
  expiries?: {
    project: string;
    category: string;
    model: string;
    days: number;
  }[];
};
type Row = {
  id: number;
  project: number;
  previous: number;
  kind: string;
  name: string;
  scope: string;
  created: string;
  counts: Record<string, number>;
  errors: string[];
  review?: { by: string; note: string; date: string };
};
type Evidence = Record<string, { at: string; value: string }>;
type Detail = Row & {
  download: boolean;
  canReview: boolean;
  policy: Rule;
  docs: { name: string; hash: string; fields: Evidence; items: Evidence[] }[];
  checks: {
    status: string;
    key: string;
    at: string;
    actual: string;
    expected: string;
    source: string;
    hint: string;
  }[];
};
const base = "/api/validator";
const scopes = ["일반", "매입", "판매", "매입·판매"];
const statuses = ["오류", "주의", "확인 불가", "정상"];
const opts = (xs: string[]) => xs.map((x) => <option key={x}>{x}</option>);
const format = (s: string) =>
  new Date(s).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });
const day = (s: string) =>
  new Date(s).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
function state(r: Row) {
  return r.review
    ? "확인 완료"
    : r.counts.오류
      ? "오류"
      : r.counts["확인 불가"]
        ? "확인 불가"
        : r.counts.주의
          ? "주의"
          : "확인 대기";
}
async function api(path: string, init?: RequestInit) {
  const res = await fetch(base + path, { cache: "no-store", ...init });
  const data = await res.json().catch(() => null);
  if (!res.ok)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "입력값 또는 권한을 확인하세요.",
    );
  return data;
}
const json = (data: unknown, method = "POST") => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
export default function Workspace({
  mode,
  title,
}: {
  mode: string;
  title: string;
}) {
  return <AppShell title={title}>{() => <Panel mode={mode} />}</AppShell>;
}
function Panel({ mode }: { mode: string }) {
  const [info, I] = useState<Info>(),
    [rows, R] = useState<Row[]>([]),
    [pid, P] = useState(0),
    [kind, K] = useState("발주서"),
    [detail, D] = useState<Detail>(),
    [query, Q] = useState(""),
    [status, S] = useState(""),
    [busy, B] = useState(""),
    [error, E] = useState(""),
    [previous, V] = useState<Row>(),
    [scope, A] = useState("매입"),
    [edit, T] = useState<number>(0),
    [filter, F] = useState(""),
    [ref, H] = useState(0);
  const [preview, showPreview] =
    useState<Pick<Detail["docs"][number], "fields" | "items">>();
  const [changes, change] = useState<Record<string, string>>({});
  const [files, U] = useState<File[]>([]);
  useEffect(() => {
    showPreview(undefined);
    change({});
  }, [files, kind, pid, scope]);
  function readFile() {
    if (!p || !files.length) {
      toast.error("프로젝트와 파일을 먼저 선택하세요.");
      return;
    }
    const fd = new FormData();
    fd.append("pid", String(pid));
    fd.append("kind", kind);
    fd.append("scope", scope);
    fd.append("upload", files[0]);
    task("원본 읽는 중", async () => {
      const d = await api("/preview", { method: "POST", body: fd });
      showPreview(d);
      change({});
      if (!d.items.length)
        toast.warning("품목을 찾지 못했습니다. 양식과 검증 기준을 확인하세요.");
      else toast.success("품목 " + d.items.length + "건을 읽었습니다.");
    });
  }
  async function refresh() {
    const [info, rows] = await Promise.all([api("/workspace"), api("/runs")]);
    I(info);
    R(rows);
  }
  async function task(label: string, fn: () => Promise<void>) {
    E("");
    B(label);
    try {
      await fn();
    } catch (e) {
      E(e instanceof Error ? e.message : "처리 실패");
    } finally {
      B("");
    }
  }
  useEffect(() => {
    task("자료 조회 중", async () => {
      await refresh();
      const params = new URLSearchParams(location.search);
      const id = Number(params.get("run"));
      if (id) await open(id);
      const p = Number(params.get("project"));
      if (p) P(p);
    });
  }, []);
  async function open(id: number) {
    const d = await api("/runs/" + id);
    D(d);
    S("");
  }
  if (!info) return <p>{error || "불러오는 중…"}</p>;
  const data = info;
  const p = data.projects.find((x) => x.id === pid);
  const project = (id: number) => data.projects.find((x) => x.id === id);
  const label = (x: Project) => x.customer + " / " + x.name;
  const pick = (
    <select
      aria-label="프로젝트"
      value={pid}
      onChange={(e) => {
        P(+e.target.value);
        D(undefined);
        V(undefined);
        H(0);
        U([]);
      }}
    >
      <option value={0}>
        {mode === "archive" ? "모든 프로젝트" : "고객사 / 프로젝트 선택"}
      </option>
      {data.projects.map((x) => (
        <option value={x.id} key={x.id}>
          {label(x)}
        </option>
      ))}
    </select>
  );
  const now = day(new Date().toISOString());
  const latest = rows.filter((r) => !rows.some((a) => a.previous === r.id));
  const stats = [
    ["고객사", new Set(data.projects.map((x) => x.customer)).size],
    ["프로젝트", data.projects.length],
    ["오늘 검증", rows.filter((x) => day(x.created) === now).length],
    [
      "이번 달 검증",
      rows.filter((x) => day(x.created).slice(0, 7) === now.slice(0, 7)).length,
    ],
    ...["오류", "주의", "확인 불가", "확인 대기", "확인 완료"].map((x) => [
      x,
      latest.filter((r) => state(r) === x).length,
    ]),
    ["재검증", rows.filter((x) => x.previous).length],
  ];
  const errors = latest
    .flatMap((r) => r.errors)
    .reduce<Record<string, number>>((a, k) => {
      a[k] = (a[k] || 0) + 1;
      return a;
    }, {});
  const list = rows.filter(
    (r) =>
      (!pid || r.project === pid) &&
      (!filter || state(r) === filter) &&
      [
        r.name,
        r.kind,
        project(r.project)?.name,
        project(r.project)?.customer,
        r.id,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const editProject =
    data.projects.find((x) => x.id === edit) ||
    data.existing?.find((x) => x.id === edit);
  const rule = p?.rules.filter((r) => r.kind === kind).at(-1);
  function saveProject(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const members: Record<string, unknown> = {};
    for (const u of data.users)
      if (fd.has("m" + u.id))
        members[u.id] = {
          role: fd.get("r" + u.id),
          price: fd.get("p" + u.id),
          download: fd.has("d" + u.id),
        };
    task("접근 설정 저장 중", async () => {
      const result = await api(
        "/projects/" + edit,
        json(
          {
            ...Object.fromEntries(fd),
            members,
            version: editProject?.version || 0,
          },
          "PUT",
        ),
      );
      await refresh();
      T(result.id);
      toast.success("프로젝트 권한 저장 완료");
    });
  }
  function saveRule(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const mapping = Object.fromEntries(
      data.keys
        .filter((k) => f.get("map" + k))
        .map((k) => [k, f.get("map" + k)]),
    );
    publish({
      kind,
      required: f.getAll("required"),
      mapping,
      rate: Number(f.get("rate")),
      rounding: f.get("rounding"),
      partial: f.has("partial"),
      price: f.has("price"),
      note: f.get("note"),
    });
  }
  function publish(body: unknown) {
    task("기준 저장 중", async () => {
      await api("/rules/" + pid, json(body));
      await refresh();
      toast.success("새 기준 버전 등록 완료");
    });
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!p || !files.length) {
      toast.error("프로젝트와 대상 파일을 선택하세요.");
      return E("프로젝트와 대상 파일을 선택하세요.");
    }
    const fd = new FormData();
    for (const [k, v] of Object.entries({
      pid,
      kind,
      scope,
      previous: previous?.id || 0,
      reference: ref,
    }))
      fd.append(k, String(v));
    fd.append("corrections", JSON.stringify(changes));
    files.forEach((f) => fd.append("uploads", f));
    D(undefined);
    task("업로드 · 데이터 추출 · 규칙 검증 · 보관 중", async () => {
      const r = await api("/runs", { method: "POST", body: fd });
      V(undefined);
      U([]);
      H(0);
      await refresh();
      await open(r.id);
      if (r.counts.오류) toast.warning("오류 " + r.counts.오류 + "건 발견");
      else if (r.counts["확인 불가"] || r.counts.주의)
        toast.warning("저장 완료 · 주의 및 확인 불가 항목을 검토하세요.");
      else toast.success("검증 결과 저장 완료");
    });
  }
  function review(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = new FormData(e.currentTarget);
    task("검토 의견 저장 중", async () => {
      await api("/runs/" + detail?.id + "/review", { method: "POST", body });
      await refresh();
      await open(detail!.id);
      toast.success("담당자 확인 완료");
    });
  }
  async function download(idx: number, name: string) {
    const res = await fetch(base + "/runs/" + detail?.id + "/file/" + idx);
    if (!res.ok) throw Error("다운로드 실패");
    const href = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = href;
    a.download = name;
    a.click();
    toast.success("다운로드를 시작했습니다.");
    setTimeout(() => URL.revokeObjectURL(href), 30000);
  }
  function upload(fs: File[]) {
    if (
      !fs.length ||
      fs.some((f) => !f.size) ||
      fs.length > 6 ||
      fs.some(
        (f) =>
          f.size > 10485760 || !/[.](xlsx|xls|docx|pdf|csv|txt)$/i.test(f.name),
      )
    ) {
      toast.error("형식이나 용량을 확인하세요. 최대 6개, 각 10 MiB");
      return;
    }
    U(fs);
    toast.success(fs.length + "개 파일을 선택했습니다.");
  }
  const kinds = (
    <select
      aria-label="문서 유형"
      value={kind}
      onChange={(e) => {
        K(e.target.value);
        A(
          e.target.value === "견적서"
            ? "판매"
            : e.target.value === "발주서"
              ? "매입"
              : "일반",
        );
        V(undefined);
      }}
    >
      {opts(data.types)}
    </select>
  );
  return (
    <div className="dv">
      {error && (
        <div role="alert" className="rounded-xl bg-red-50 p-4 text-red-800">
          {error}
        </div>
      )}
      {busy && (
        <div
          role="status"
          className="sticky top-2 z-20 rounded-xl bg-sky-950 p-4 text-white"
        >
          {busy} <progress />
        </div>
      )}
      <fieldset disabled={!!busy} className="space-y-5 min-w-0">
        {mode === "home" && (
          <>
            <div className="rounded-2xl p-7 text-white bg-gradient-to-r from-[#102541] to-[#10675f] flex flex-wrap gap-5 items-center justify-between">
              <div>
                <div className="text-xs tracking-widest text-teal-200">
                  ITNB　/　DOCUMENT VALIDATOR
                </div>
                <h2 className="mt-3">
                  오늘 확인할 문서 {latest.filter((x) => !x.review).length}건
                </h2>
                <div className="mt-2 text-sm">
                  최신 버전 기준 · 담당자 확인 전
                </div>
              </div>
              <Link
                href="/validate"
                className="bg-white text-slate-900 rounded-lg px-5 py-3 font-semibold"
              >
                문서 검증 시작　→
              </Link>
            </div>
            {data.manage && !!data.expiries?.length && (
              <section>
                <h3>90일 이내 보증·계약·지원 종료　{data.expiries.length}건</h3>
                {data.expiries.slice(0, 5).map((x, i) => (
                  <p key={i}>
                    <b
                      className={
                        x.days <= 30
                          ? "text-rose-700"
                          : x.days <= 60
                            ? "text-amber-700"
                            : "text-blue-700"
                      }
                    >
                      {x.days ? "D-" + x.days : "오늘"}
                    </b>
                    　{x.project} · {x.category} · {x.model}
                  </p>
                ))}
                <Link href="/operations">사업 관리에서 확인 →</Link>
              </section>
            )}
            <Charts rows={rows} latest={latest} types={data.types} />
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
              {stats.map(([k, v]) => (
                <section key={k}>
                  <div className="text-slate-500">{k}</div>
                  <strong className="text-3xl">{v}</strong>
                </section>
              ))}
            </div>
            <section>
              <h3>주요 오류 유형</h3>
              {Object.entries(errors)
                .sort((a, b) => b[1] - a[1])
                .slice(0, 6)
                .map(([k, n]) => (
                  <span key={k} className="mr-4">
                    {k} · {n}건
                  </span>
                ))}
              {!Object.keys(errors).length && "현재 발견된 오류가 없습니다."}
              <hr className="my-4 border-slate-100" />
              {data.types.slice(2).map((k) => (
                <span className="mr-5" key={k}>
                  {k}　{latest.filter((x) => x.kind === k).length}건
                </span>
              ))}
            </section>
          </>
        )}
        {mode === "partners" && (
          <>
            <section>
              <h3>등록 프로젝트</h3>
              {data.projects.map((x) => (
                <div
                  key={x.id}
                  className="flex flex-wrap justify-between gap-2 py-3 border-b border-slate-100"
                >
                  <div>
                    <b>{label(x)}</b>
                    <p>
                      공급사 {x.supplier || "미지정"} · 계약 {x.contract || "—"}{" "}
                      · 발주 {x.order || "—"}
                    </p>
                    <p>{x.memo}</p>
                    <small>
                      {x.grant.role} · {x.grant.price}
                    </small>
                  </div>
                  <Link href={"/archive?project=" + x.id}>문서 보기 →</Link>
                </div>
              ))}
              {!data.projects.length && "배정된 프로젝트가 없습니다."}
            </section>
            {data.manage && (
              <form
                onSubmit={saveProject}
                key={edit + "-" + editProject?.version}
              >
                <section>
                  <h3>거래처 및 프로젝트 설정</h3>
                  <select value={edit} onChange={(e) => T(+e.target.value)}>
                    <option value={0}>새 프로젝트 만들기</option>
                    {[...data.projects, ...data.existing].map((x) => (
                      <option key={x.id} value={x.id}>
                        {label(x)} {x.version ? "" : "· 기존 자료 연결"}
                      </option>
                    ))}
                  </select>
                  <div className="grid sm:grid-cols-2 gap-4 my-4">
                    {(
                      [
                        ["customer", "고객사"],
                        ["name", "프로젝트명"],
                        ["supplier", "공급사"],
                        ["order", "발주번호"],
                        ["contract", "계약번호"],
                        ["memo", "장비·납품·검수 일정 메모 (가격 제외)"],
                      ] as const
                    ).map(([key, k], i) => (
                      <label key={key}>
                        {k}
                        <input
                          required={i < 2}
                          name={key}
                          defaultValue={editProject?.[key]}
                          readOnly={!!edit && i < 2}
                        />
                      </label>
                    ))}
                  </div>
                  <h3>참여자 및 문서 접근</h3>
                  <p>
                    관리자·대표이사는 모든 프로젝트에 접근합니다. 파일과 검증
                    결과에 같은 가격 등급이 적용됩니다.
                  </p>
                  <table>
                    <thead>
                      <tr>
                        {[
                          "참여",
                          "부서 · 이름",
                          "역할",
                          "가격 범위",
                          "다운로드",
                        ].map((x) => (
                          <th key={x}>{x}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {data.users.map((x) => {
                        const g = editProject?.members?.[x.id];
                        return (
                          <tr key={x.id}>
                            <td>
                              <input
                                type="checkbox"
                                name={"m" + x.id}
                                defaultChecked={!!g}
                              />
                            </td>
                            <td>
                              {x.department} {x.name}
                            </td>
                            <td>
                              <select name={"r" + x.id} defaultValue={g?.role}>
                                {opts([
                                  "담당자",
                                  "검토자",
                                  "부서 책임자",
                                  "임원",
                                ])}
                              </select>
                            </td>
                            <td>
                              <select name={"p" + x.id} defaultValue={g?.price}>
                                {opts(scopes)}
                              </select>
                            </td>
                            <td>
                              <input
                                type="checkbox"
                                name={"d" + x.id}
                                defaultChecked={g?.download}
                              />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                  <button className="action">프로젝트 저장</button>
                </section>
              </form>
            )}
          </>
        )}
        {mode === "criteria" && (
          <>
            <section>
              <div className="flex gap-3 flex-wrap">
                {pick}
                {kinds}
                {data.manage && (
                  <Link href="/templates">원본 양식 등록 · 버전 관리 →</Link>
                )}
              </div>
              <p>
                프로젝트와 문서 유형별로 최신 기준을 적용합니다. 원본 양식의
                자동 추천은 검증 기준에 자동 반영되지 않습니다.
              </p>
            </section>
            {p && (
              <section key={pid + kind + rule?.version}>
                <h3>
                  {rule ? "기준 v" + rule.version : "기본 기준"} · {kind}
                </h3>
                <form onSubmit={saveRule}>
                  <fieldset disabled={!data.manage}>
                    <p>
                      필수 항목을 체크하고 필요하면 단일 값의 위치를 입력하세요.
                      예시　발주서!C6 · 표1!B1 · 본문!B3
                    </p>
                    <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3 my-4">
                      {data.keys.map((k) => (
                        <div key={k} className="flex items-center gap-2">
                          <label className="min-w-28">
                            <input
                              type="checkbox"
                              name="required"
                              value={k}
                              defaultChecked={(
                                rule?.required ||
                                (["발주서", "견적서"].includes(kind)
                                  ? ["품명", "수량", "단가", "합계"]
                                  : ["품명", "수량"])
                              ).includes(k)}
                            />{" "}
                            {k}
                          </label>
                          <input
                            placeholder="자동 탐색"
                            pattern=".{1,80}![A-Z]{1,3}[1-9][0-9]{0,3}"
                            title="발주서!C6 또는 표1!B4"
                            name={"map" + k}
                            defaultValue={rule?.mapping[k]}
                          />
                        </div>
                      ))}
                    </div>
                    <div className="flex flex-wrap gap-4 items-center">
                      <label>
                        VAT{" "}
                        <select name="rate" defaultValue={rule?.rate ?? 10}>
                          <option value="10">10%</option>
                          <option value="0">0% / 면세</option>
                        </select>
                      </label>
                      <select name="rounding" defaultValue={rule?.rounding}>
                        {opts(["절사", "반올림"])}
                      </select>
                      <label>
                        <input
                          type="checkbox"
                          defaultChecked={rule?.partial ?? true}
                          name="partial"
                        />{" "}
                        분할 허용
                      </label>
                      <label>
                        <input
                          type="checkbox"
                          defaultChecked={rule?.price}
                          name="price"
                        />{" "}
                        동일 거래 기준 단가 비교
                      </label>
                    </div>
                    <input
                      className="my-4"
                      name="note"
                      placeholder="고객사 특이사항과 변경 사유"
                      defaultValue={rule?.note}
                    />
                    {data.manage && (
                      <button className="action">새 버전으로 저장</button>
                    )}
                  </fieldset>
                </form>
                {p.rules
                  .filter((x) => x.kind === kind)
                  .map((x) => (
                    <p key={x.version}>
                      v{x.version} · {format(x.date)} · {x.by} · {x.note}{" "}
                      {data.manage && (
                        <button onClick={() => publish(x)}>
                          이 기준으로 복원
                        </button>
                      )}
                    </p>
                  ))}
              </section>
            )}
          </>
        )}
        {mode === "validate" && (
          <form onSubmit={submit}>
            <section>
              <h3>01　검증 범위</h3>
              <div className="flex gap-3 flex-wrap">
                {pick}
                {kinds}
                <select
                  aria-label="가격 범위"
                  value={scope}
                  onChange={(e) => {
                    A(e.target.value);
                    V(undefined);
                  }}
                >
                  {opts(scopes)}
                </select>
              </div>
              <p>
                가격이 있는 모든 파일은 해당 등급을 선택하세요. 혼합 문서는
                매입·판매를 선택하세요.
              </p>
              {p && (
                <p>
                  {p.grant.role} · 가격 권한 {p.grant.price} ·{" "}
                  {rule ? "기준 v" + rule.version : "기본 기준"} {rule?.note}
                </p>
              )}
              {!data.projects.length && (
                <Link href="/partners">프로젝트 등록 또는 배정 필요 →</Link>
              )}
              {previous && (
                <p>
                  #{previous.id} 수정본 재검증 · 기준 문서도 다시 선택하세요.{" "}
                  <button type="button" onClick={() => V(undefined)}>
                    연결 취소
                  </button>
                </p>
              )}
            </section>
            <section className="mt-4">
              <h3>02　대상과 기준 문서</h3>
              <label
                className="block cursor-pointer rounded-xl border-2 border-dashed border-sky-200 bg-sky-50 text-center p-8"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  upload(Array.from(e.dataTransfer.files));
                }}
              >
                <b>파일을 끌어 놓거나 클릭해서 선택</b>
                <p>첫 파일이 검증 대상입니다. 추가 파일은 비교 기준입니다.</p>
                <small>
                  XLSX · XLS · DOCX · PDF · CSV · TXT　/　개별 10 MiB 이하
                </small>
                <input
                  className="sr-only"
                  type="file"
                  multiple
                  onChange={(e) => {
                    upload(Array.from(e.target.files || []));
                    e.target.value = "";
                  }}
                />
              </label>
              {preview && (
                <details open>
                  <summary>
                    대상 문서 추출값 · 변경 전 값은 이력에 보존됩니다
                  </summary>
                  <div className="grid sm:grid-cols-3 gap-3 max-h-80 overflow-auto p-2">
                    {[preview.fields, ...preview.items].map((row, i) =>
                      Object.entries(row).map(([k, c]) => (
                        <label key={i + k}>
                          {i ? i + "행 " : ""}
                          {k} · {c.at}
                          <input
                            value={changes[c.at] ?? c.value}
                            maxLength={200}
                            onChange={(e) => {
                              const next = { ...changes };
                              if (e.target.value === c.value) delete next[c.at];
                              else next[c.at] = e.target.value;
                              change(next);
                            }}
                          />
                        </label>
                      )),
                    )}
                  </div>
                  <p>
                    원본 파일은 변경되지 않습니다. 미리보기를 다시 실행하면
                    보정값이 초기화됩니다.
                  </p>
                </details>
              )}
              {files.map((f, i) => (
                <div className="my-2 flex gap-2 items-center" key={i}>
                  <b>{i ? "기준" : "대상"}</b>
                  {f.name}
                  {i > 0 && (
                    <button
                      type="button"
                      onClick={() => U([f, ...files.filter((x) => x !== f)])}
                    >
                      대상 지정
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => U(files.filter((x) => x !== f))}
                  >
                    제외
                  </button>
                </div>
              ))}
              <div className="my-4 flex justify-between flex-wrap gap-3">
                <select
                  className="max-w-full"
                  value={ref}
                  onChange={(e) => H(+e.target.value)}
                >
                  <option value={0}>보관함 기준 추가 (선택)</option>
                  {rows
                    .filter((x) => x.project === pid)
                    .map((x) => (
                      <option key={x.id} value={x.id}>
                        #{x.id} {x.name}
                      </option>
                    ))}
                </select>
                <button type="button" onClick={readFile}>
                  추출 미리보기
                </button>
                <button className="action">
                  {previous ? "수정본 재검증" : "검증 시작"}
                </button>
              </div>
            </section>
          </form>
        )}
        {["archive", "home"].includes(mode) && (
          <section>
            <h3>{mode === "home" ? "최근 검증" : "검증 이력 검색"}</h3>
            {mode === "archive" && (
              <div className="grid sm:grid-cols-3 gap-3">
                {pick}
                <input
                  placeholder="문서명 · 유형 · 거래처 · 번호"
                  value={query}
                  onChange={(e) => Q(e.target.value)}
                />
                <select value={filter} onChange={(e) => F(e.target.value)}>
                  <option value="">전체 상태</option>
                  {opts([
                    "오류",
                    "주의",
                    "확인 불가",
                    "확인 대기",
                    "확인 완료",
                  ])}
                </select>
              </div>
            )}
            <table>
              <thead>
                <tr>
                  {[
                    "번호",
                    "고객사 / 프로젝트",
                    "유형",
                    "대상 파일",
                    "상태",
                    "검증일",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.slice(0, mode === "home" ? 8 : undefined).map((r) => (
                  <tr key={r.id}>
                    <td>#{r.id}</td>
                    <td>
                      {project(r.project)?.customer} /{" "}
                      {project(r.project)?.name}
                    </td>
                    <td>{r.kind}</td>
                    <td>
                      <button
                        onClick={() => task("결과 조회 중", () => open(r.id))}
                      >
                        {r.name}
                      </button>
                    </td>
                    <td>
                      <b data-state={state(r)}>{state(r)}</b>
                    </td>
                    <td>{format(r.created)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!list.length && <p>표시할 검증 기록이 없습니다.</p>}
          </section>
        )}
        {detail && (
          <section
            key={detail.id}
            ref={(el) => {
              if (el && document.activeElement === document.body)
                el.scrollIntoView({ block: "nearest" });
            }}
          >
            <h3>
              #{detail.id}　{detail.name} · {detail.scope} · 기준 v
              {detail.policy.version}
            </h3>
            <div className="flex flex-wrap gap-2 my-4">
              <button onClick={() => S("")}>전체 {detail.checks.length}</button>
              {statuses.map((x) => (
                <button key={x} onClick={() => S(x)} data-state={x}>
                  {x} {detail.counts[x] || 0}
                </button>
              ))}
            </div>
            <table>
              <thead>
                <tr>
                  {[
                    "판정",
                    "항목",
                    "위치",
                    "실제값",
                    "기준값",
                    "근거",
                    "조치",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {detail.checks
                  .filter((x) => !status || x.status === status)
                  .map((x, i) => (
                    <tr key={i}>
                      <td data-state={x.status}>{x.status}</td>
                      <td>{x.key}</td>
                      <td>{x.at}</td>
                      <td>{x.actual}</td>
                      <td>{x.expected}</td>
                      <td>{x.source}</td>
                      <td>{x.hint}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
            {detail.docs.map((d, i) => (
              <details key={i}>
                <summary>
                  {i ? "기준" : "대상"} · {d.name}
                </summary>
                <small className="break-all">SHA-256　{d.hash}</small>
                {[d.fields, ...d.items].map((line, j) => (
                  <div className="flex flex-wrap gap-3 my-2" key={j}>
                    {Object.entries(line).map(([k, c]) => (
                      <span key={k}>
                        {k} <b>{c.value}</b> <small>{c.at}</small>
                      </span>
                    ))}
                  </div>
                ))}
                {detail.download && (
                  <button
                    onClick={() =>
                      task("원본 확인 중", () => download(i, d.name))
                    }
                  >
                    원본 다운로드
                  </button>
                )}
              </details>
            ))}
            <div className="flex flex-wrap gap-4 items-center my-4">
              {detail.download && (
                <button
                  onClick={() =>
                    task("결과 다운로드 중", () =>
                      download(-1, "검증결과-" + detail.id + ".xlsx"),
                    )
                  }
                >
                  Excel 결과 다운로드
                </button>
              )}
              <button onClick={() => window.print()}>인쇄 / PDF 저장</button>
              {detail.previous && (
                <button
                  onClick={() =>
                    task("이전 결과 조회", () => open(detail.previous))
                  }
                >
                  이전 결과 #{detail.previous}
                </button>
              )}
              {rows.find((x) => x.previous === detail.id) ? (
                <button
                  onClick={() =>
                    task("수정 이력 조회", () =>
                      open(rows.find((x) => x.previous === detail.id)!.id),
                    )
                  }
                >
                  수정 결과 보기
                </button>
              ) : mode === "validate" ? (
                <button
                  onClick={() => {
                    V(detail);
                    P(detail.project);
                    A(detail.scope);
                    K(detail.kind);
                    H(0);
                    U([]);
                    D(undefined);
                    window.scrollTo(0, 0);
                  }}
                >
                  재검증
                </button>
              ) : (
                <Link href={"/validate?run=" + detail.id}>재검증 화면 →</Link>
              )}
            </div>
            {detail.review ? (
              <p>
                담당자 확인 · {detail.review.by} · {format(detail.review.date)}{" "}
                · {detail.review.note}
              </p>
            ) : detail.canReview &&
              !detail.counts.오류 &&
              !detail.counts["확인 불가"] &&
              !rows.some((x) => x.previous === detail.id) ? (
              <form onSubmit={review} className="flex gap-2">
                <input
                  required
                  name="note"
                  placeholder="검토 의견 및 예외 사유"
                />
                <button className="action">검증 결과 확인</button>
              </form>
            ) : (
              <p>
                오류·확인 불가를 해소한 최신 결과는 작성자 외 검토자가 확인할 수
                있습니다.
              </p>
            )}
            <small>
              검증 확인은 발주·검수 승인이나 외부 제출을 수행하지 않습니다.
            </small>
          </section>
        )}
        {data.manage && mode === "home" && (
          <p>
            저장소　{data.storage}　·　사내 규칙 검증　·　외부 AI 사용 안 함
          </p>
        )}
      </fieldset>
    </div>
  );
}
