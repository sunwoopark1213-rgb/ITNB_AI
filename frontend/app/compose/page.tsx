"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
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
type ItemTable = { capacity: number; columns: { name: string }[] };
type Detail = Template & {
  versions: {
    id: number;
    is_current: boolean;
    fields: Field[] | null;
    analysis: { kind: string; item_placeholders?: ItemTable[] };
  }[];
};
type Issue = { level: "error" | "warning" | "info"; message: string };
type Row = { label: string; target: string; source: string; value: string; computed: boolean };
type ItemCell = { column: string; value: string; computed: boolean };
type Preview = {
  template_name: string;
  version_no: number;
  kind: string;
  rows: Row[];
  item_rows: { cells: ItemCell[] }[];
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
  source_label: string | null;
};
type Option = { id: number; name: string };
type SourceOption = { id: number; label: string };

const docTypes = ["견적서", "발주서", "납품서", "검수확인서", "판매품의서", "구매품의서", "지출결의서", "세금계산서", "기타"];
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";
const sourceNames: Record<string, string> = {
  confirmed: "지정",
  suggested: "추정(확인 필요)",
  placeholder: "양식 표시",
};

const isAuto = (name: string) => name.replace(/\s/g, "").toUpperCase() === "NO";
const isAmount = (name: string) => /합계|금액/.test(name);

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
  const color = { error: "text-red-600", warning: "text-amber-700", info: "text-blue-700" };
  const name = { error: "오류", warning: "확인", info: "안내" };
  return (
    <ul className="space-y-1">
      {issues.map((item, index) => (
        <li key={index} className={color[item.level]}>
          [{name[item.level]}] {item.message}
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
  const [items, setItems] = useState<Record<string, string>[]>([{}]);
  const [taxType, setTaxType] = useState("taxable");
  const [title, setTitle] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewKey, setPreviewKey] = useState("");
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [orders, setOrders] = useState<SourceOption[]>([]);
  const [mails, setMails] = useState<SourceOption[]>([]);
  const [importKind, setImportKind] = useState<"order" | "email">("order");
  const [importId, setImportId] = useState("");
  const [importNotes, setImportNotes] = useState<string[]>([]);
  const [source, setSource] = useState<{ type: "order" | "email"; id: number } | null>(null);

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
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    Promise.all([api("/api/purchase-orders?limit=100"), api("/api/emails?limit=50")])
      .then(([o, m]) => {
        setOrders(
          o.map((x: { id: number; number: string; supplier_name: string }) => ({
            id: x.id,
            label: `${x.number} ${x.supplier_name}`,
          })),
        );
        setMails(
          m.map((x: { id: number; subject: string; sender_name: string }) => ({
            id: x.id,
            label: `${x.subject} (${x.sender_name})`,
          })),
        );
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams({ limit: "100", is_active: "true" });
    if (q) params.set("q", q);
    if (groupFilter) params.set("group_id", groupFilter);
    if (typeFilter) params.set("doc_type", typeFilter);
    api(`/api/templates?${params}`)
      .then(setTemplates)
      .catch(() => undefined);
  }, [q, groupFilter, typeFilter]);

  useEffect(() => {
    api("/api/generated?limit=20")
      .then(setHistory)
      .catch(() => undefined);
  }, [version]);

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

  const choose = (id: number) =>
    run(async () => {
      setDetail(await api(`/api/templates/${id}`));
      setValues({});
      setItems([{}]);
      setPreview(null);
      setTitle("");
      setSource(null);
      setImportNotes([]);
    });

  const current = detail?.versions.find((v) => v.is_current);
  const fields = current?.fields ?? null;
  const itemTable = current?.analysis.item_placeholders?.[0];
  const itemColumns = itemTable?.columns.map((c) => c.name) ?? [];
  const body = { template_id: detail?.id, values, items, tax_type: taxType };
  const key = JSON.stringify(body);
  const fresh = preview !== null && previewKey === key;

  const runPreview = () =>
    run(async () => {
      setPreview(await api("/api/generated/preview", post(body)));
      setPreviewKey(key);
    });

  const importValues = () =>
    run(async () => {
      if (!detail || !importId) return;
      const filled =
        Object.values(values).some((v) => v) ||
        items.some((row) => Object.values(row).some((v) => v));
      if (filled && !window.confirm("입력한 내용을 가져온 내용으로 바꿀까요?")) return;
      const result = await api(
        `/api/suggest/${importKind}`,
        post({ template_id: detail.id, source_id: Number(importId) }),
      );
      setValues(result.values);
      setItems(result.items.length > 0 ? result.items : [{}]);
      if (result.tax_type) setTaxType(result.tax_type);
      setImportNotes(result.notes);
      setSource({ type: importKind, id: Number(importId) });
      setPreview(null);
      toast.success("가져왔습니다. 내용을 확인하고 고친 뒤 미리보기를 누르세요.");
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
          source_type: source?.type ?? null,
          source_id: source?.id ?? null,
        }),
      );
      setPreview(null);
      setValues({});
      setItems([{}]);
      setTitle("");
      setSource(null);
      setImportNotes([]);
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
              <div className="flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3">
                <label className="space-y-1">
                  <span>자동으로 채울 자료</span>
                  <select
                    value={importKind}
                    onChange={(e) => {
                      setImportKind(e.target.value as "order" | "email");
                      setImportId("");
                    }}
                    className={inputStyle}
                  >
                    <option value="order">발주서</option>
                    <option value="email">이메일</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span>{importKind === "order" ? "발주서 선택" : "메일 선택"}</span>
                  <select value={importId} onChange={(e) => setImportId(e.target.value)} className={inputStyle}>
                    <option value="">선택</option>
                    {(importKind === "order" ? orders : mails).map((o) => (
                      <option key={o.id} value={o.id}>{o.label}</option>
                    ))}
                  </select>
                </label>
                <button onClick={importValues} disabled={busy || !importId} className={buttonStyle}>
                  가져오기
                </button>
              </div>
              {importNotes.length > 0 && (
                <ul className="list-disc pl-5 text-amber-700">
                  {importNotes.map((note) => (<li key={note}>{note}</li>))}
                </ul>
              )}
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
                      {field.role === "supply" && itemColumns.length > 0 && " (비우면 품목 합계)"}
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

              {itemTable && (
                <div className="space-y-2">
                  <p className="font-semibold">품목 (최대 {itemTable.capacity}줄)</p>
                  {items.map((item, index) => (
                    <div key={index} className="flex flex-wrap items-end gap-2">
                      <span className="pb-2 text-slate-500">{index + 1}</span>
                      {itemColumns.filter((name) => !isAuto(name)).map((name) => (
                        <label key={name} className="space-y-1">
                          <span>
                            {name}
                            {isAmount(name) && " (비우면 자동)"}
                          </span>
                          <input
                            value={item[name] ?? ""}
                            maxLength={2000}
                            onChange={(e) =>
                              setItems(items.map((row, i) =>
                                i === index ? { ...row, [name]: e.target.value } : row,
                              ))
                            }
                            className="w-36 rounded-lg border border-slate-300 bg-white px-3 py-2"
                          />
                        </label>
                      ))}
                      <button
                        className={buttonStyle}
                        disabled={items.length === 1}
                        onClick={() => setItems(items.filter((_, i) => i !== index))}
                      >
                        빼기
                      </button>
                    </div>
                  ))}
                  <button
                    className={buttonStyle}
                    disabled={items.length >= itemTable.capacity}
                    onClick={() => setItems([...items, {}])}
                  >
                    품목 추가
                  </button>
                </div>
              )}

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
          {!fresh && <p className="text-amber-700">입력이 바뀌었습니다. 미리보기를 다시 확인하세요.</p>}
          <IssueList issues={preview.issues} />
          <div className="overflow-x-auto">
            <table className="w-full whitespace-nowrap text-left">
              <thead className="bg-slate-50">
                <tr>{["항목", "입력 위치", "구분", "값"].map((h) => (<th key={h} className="p-2">{h}</th>))}</tr>
              </thead>
              <tbody>
                {preview.rows.map((row, index) => (
                  <tr key={`${row.label}${index}`} className="border-t border-slate-100">
                    <td className="p-2">{row.label}</td>
                    <td className="p-2">{row.target}</td>
                    <td className="p-2">{sourceNames[row.source]}{row.computed && " · 자동 계산"}</td>
                    <td className="p-2">{row.value}</td>
                  </tr>
                ))}
                {preview.rows.length === 0 && preview.item_rows.length === 0 && (
                  <tr><td colSpan={4} className="p-3 text-slate-500">채워질 항목이 없습니다.</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {preview.item_rows.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full whitespace-nowrap text-left">
                <thead className="bg-slate-50">
                  <tr>{itemColumns.map((name) => (<th key={name} className="p-2">{name}</th>))}</tr>
                </thead>
                <tbody>
                  {preview.item_rows.map((row, index) => (
                    <tr key={index} className="border-t border-slate-100">
                      {itemColumns.map((name) => {
                        const cell = row.cells.find((c) => c.column === name);
                        return (
                          <td key={name} className="p-2">
                            {cell?.value}
                            {cell?.computed && !isAuto(name) && " (자동)"}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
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
              {doc.source_label && ` · 근거: ${doc.source_label}`}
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