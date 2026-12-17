"use client";

import { useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Field = {
  label: string;
  required: boolean;
  type?: "text" | "number";
  role?: "supply" | "vat" | "total" | null;
};
type Template = {
  id: number;
  name: string;
  group_name: string;
  doc_type: string;
  current_version: { version_no: number } | null;
};
type Detail = Template & {
  versions: { id: number; is_current: boolean; fields: Field[] | null; analysis: { kind: string } }[];
};
type Issue = { level: "error" | "warning"; message: string };
type Row = { label: string; target: string; source: string; value: string; computed: boolean };
type Preview = {
  template_name: string;
  version_no: number;
  kind: string;
  rows: Row[];
  issues: Issue[];
  can_save: boolean;
};
type Generated = {
  id: number;
  title: string;
  template_name: string;
  version_no: number;
  kind: string;
  status: "verified" | "unverified";
  issues: Issue[];
  created_at: string;
  creator_name: string | null;
};
type Option = { id: number; name: string };

const docTypes = ["견적서", "발주서", "납품서", "검수확인서", "판매품의서", "구매품의서", "지출결의서", "세금계산서", "기타"];
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";
const sourceNames: Record<string, string> = { confirmed: "지정", suggested: "추정(확인 필요)" };

async function api(url: string, options?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(
      typeof result?.detail === "string" ? result.detail : "입력값을 확인해 주세요.",
    );
  }
  return response.json();
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function IssueList({ issues }: { issues: Issue[] }) {
  return (
    <ul className="space-y-1">
      {issues.map((item, index) => (
        <li key={index} className={item.level === "error" ? "text-red-600" : "text-amber-700"}>
          [{item.level === "error" ? "오류" : "확인"}] {item.message}
        </li>
      ))}
    </ul>
  );
}

function Compose({ user }: { user: User }) {
  const [groups, setGroups] = useState<Option[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [customers, setCustomers] = useState<Option[]>([]);
  const [projects, setProjects] = useState<Option[]>([]);
  const [history, setHistory] = useState<Generated[]>([]);
  const [q, setQ] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [taxType, setTaxType] = useState("taxable");
  const [title, setTitle] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewKey, setPreviewKey] = useState("");
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      api("/api/template-groups"),
      api("/api/customers?limit=100"),
      api("/api/projects?limit=100"),
    ])
      .then(([g, c, p]) => {
        setGroups(g);
        setCustomers(c);
        setProjects(p);
      })
      .catch(() => setMessage("선택 목록을 불러오지 못했습니다."));
  }, []);

  useEffect(() => {
    const params = new URLSearchParams({ limit: "100", is_active: "true" });
    if (q) params.set("q", q);
    if (groupFilter) params.set("group_id", groupFilter);
    if (typeFilter) params.set("doc_type", typeFilter);
    api(`/api/templates?${params}`)
      .then(setTemplates)
      .catch(() => setMessage("양식 목록을 불러오지 못했습니다."));
  }, [q, groupFilter, typeFilter]);

  useEffect(() => {
    api("/api/generated?limit=20")
      .then(setHistory)
      .catch(() => setMessage("작성 이력을 불러오지 못했습니다."));
  }, [version]);

  async function run(action: () => Promise<void>) {
    setMessage("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "처리하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  const choose = (id: number) =>
    run(async () => {
      setDetail(await api(`/api/templates/${id}`));
      setValues({});
      setPreview(null);
      setTitle("");
    });

  const current = detail?.versions.find((v) => v.is_current);
  const fields = current?.fields ?? null;
  const body = { template_id: detail?.id, values, tax_type: taxType };
  const key = JSON.stringify(body);
  const fresh = preview !== null && previewKey === key;

  const runPreview = () =>
    run(async () => {
      setPreview(await api("/api/generated/preview", post(body)));
      setPreviewKey(key);
    });

  const save = () =>
    run(async () => {
      if (!window.confirm("이 내용으로 파일을 만들고 저장할까요?")) return;
      await api(
        "/api/generated",
        post({
          ...body,
          title,
          customer_id: customerId ? Number(customerId) : null,
          project_id: projectId ? Number(projectId) : null,
        }),
      );
      setPreview(null);
      setValues({});
      setTitle("");
      setMessage("저장했습니다. 아래 작성 이력에서 내려받을 수 있습니다.");
      setVersion((v) => v + 1);
    });

  const select = (label: string, value: string, set: (v: string) => void, list: Option[]) => (
    <label className="space-y-1">
      <span>{label}</span>
      <select value={value} onChange={(e) => set(e.target.value)} className={inputStyle}>
        <option value="">선택 안 함</option>
        {list.map((item) => (
          <option key={item.id} value={item.id}>{item.name}</option>
        ))}
      </select>
    </label>
  );

  return (
    <>
      {message && <p className="text-sm text-red-600">{message}</p>}

      <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
        <h2 className="font-semibold">1. 양식 선택</h2>
        <div className="flex flex-wrap gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="양식명 검색"
            className="rounded-lg border border-slate-300 px-3 py-2" />
          <select value={groupFilter} onChange={(e) => setGroupFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2">
            <option value="">전체 그룹</option>
            {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
          </select>
          <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2">
            <option value="">전체 유형</option>
            {docTypes.map((t) => (<option key={t} value={t}>{t}</option>))}
          </select>
        </div>
        <ul className="space-y-1">
          {templates.map((t) => (
            <li key={t.id}>
              <button
                onClick={() => choose(t.id)}
                className={`w-full rounded-lg border p-2 text-left ${
                  detail?.id === t.id ? "border-blue-700 bg-blue-50" : "border-slate-200"
                }`}
              >
                {t.group_name} · {t.doc_type} · {t.name} (v{t.current_version?.version_no})
              </button>
            </li>
          ))}
          {templates.length === 0 && (
            <li className="text-slate-500">
              해당하는 양식이 없습니다. 다른 고객사 양식을 대신 쓰지 말고, 양식 관리에서 먼저 등록하세요.
            </li>
          )}
        </ul>
      </section>

      {detail && (
        <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">2. 내용 입력 · {detail.name}</h2>
          {fields === null ? (
            <p className="text-red-600">
              이 양식은 작성 항목이 확인되지 않았습니다. 양식 관리에서 항목을 확인하고 저장하세요.
            </p>
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {select("고객사", customerId, setCustomerId, customers)}
                {select("프로젝트", projectId, setProjectId, projects)}
                <label className="space-y-1">
                  <span>과세 구분 (금액 계산)</span>
                  <select value={taxType} onChange={(e) => setTaxType(e.target.value)} className={inputStyle}>
                    <option value="taxable">과세 (10%)</option>
                    <option value="zero">영세율</option>
                  </select>
                </label>
                {fields.map((field) => (
                  <label key={field.label} className="space-y-1">
                    <span>
                      {field.label}
                      {field.required && " (필수)"}
                      {(field.role === "vat" || field.role === "total") && " (비우면 자동 계산)"}
                    </span>
                    <input
                      value={values[field.label] ?? ""}
                      maxLength={2000}
                      inputMode={field.type === "number" || field.role ? "numeric" : "text"}
                      onChange={(e) => setValues({ ...values, [field.label]: e.target.value })}
                      className={inputStyle}
                    />
                  </label>
                ))}
              </div>
              <button onClick={runPreview} disabled={busy} className={primaryStyle}>
                3. 미리보기
              </button>
            </>
          )}
        </section>
      )}

      {preview && (
        <section className="space-y-3 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="font-semibold">
            미리보기 · {preview.template_name} v{preview.version_no} ({preview.kind})
          </h2>
          {!fresh && (
            <p className="text-amber-700">입력이 바뀌었습니다. 미리보기를 다시 확인하세요.</p>
          )}
          <IssueList issues={preview.issues} />
          <div className="overflow-x-auto">
            <table className="w-full whitespace-nowrap text-left">
              <thead className="bg-slate-50">
                <tr>{["항목", "입력 위치", "구분", "값"].map((h) => (<th key={h} className="p-2">{h}</th>))}</tr>
              </thead>
              <tbody>
                {preview.rows.map((row) => (
                  <tr key={row.label} className="border-t border-slate-100">
                    <td className="p-2">{row.label}</td>
                    <td className="p-2">{row.target}</td>
                    <td className="p-2">{sourceNames[row.source]}{row.computed && " · 자동 계산"}</td>
                    <td className="p-2">{row.value}</td>
                  </tr>
                ))}
                {preview.rows.length === 0 && (
                  <tr><td colSpan={4} className="p-3 text-slate-500">채워질 항목이 없습니다.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="space-y-1">
              <span>문서 제목</span>
              <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} className={inputStyle} />
            </label>
            <button
              onClick={save}
              disabled={busy || !fresh || !preview.can_save || !title.trim()}
              className={primaryStyle}
            >
              4. 확인 후 저장
            </button>
          </div>
        </section>
      )}

      <section className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
        <h2 className="font-semibold">
          작성 이력{user.role === "staff" ? " (내가 만든 문서)" : ""}
        </h2>
        {history.map((doc) => (
          <div key={doc.id} className="rounded-lg border border-slate-200 p-3">
            <p>
              <span className={doc.status === "verified" ? "text-green-700" : "text-red-600"}>
                [{doc.status === "verified" ? "검증됨" : "미검증"}]
              </span>{" "}
              {doc.title} · {doc.template_name} v{doc.version_no} ·{" "}
              {new Date(doc.created_at).toLocaleString("ko-KR")}
              {doc.creator_name && ` · ${doc.creator_name}`}
            </p>
            {doc.issues.length > 0 && <IssueList issues={doc.issues} />}
            <a href={`/api/generated/${doc.id}/download`} className={`${buttonStyle} mt-2 inline-block`}>
              받기
            </a>
          </div>
        ))}
        {history.length === 0 && <p className="text-slate-500">작성한 문서가 없습니다.</p>}
      </section>
    </>
  );
}

export default function ComposePage() {
  return <AppShell title="문서 작성">{(user) => <Compose user={user} />}</AppShell>;
}