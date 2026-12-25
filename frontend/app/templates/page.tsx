"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import AppShell, { User } from "../../components/AppShell";

type Group = { id: number; name: string; description: string | null };
type Field = {
  label: string;
  required: boolean;
  target?: string | null;
  type?: "text" | "number";
  role?: "supply" | "vat" | "total" | null;
};
type Analysis = {
  kind: string;
  status: string;
  error?: string;
  warnings: string[];
  labels: { where: string; text: string; value_at?: string | null }[];
  cells?: { where: string; text: string; value_at?: string | null }[];
  item_tables?: {
    sheet: string;
    header_row: number;
    columns: { text: string; cell: string }[];
    data_rows: number;
  }[];
  item_placeholders?: {
    sheet: string;
    row: number;
    capacity: number;
    columns: { name: string; cell: string }[];
  }[];
  sheets?: { name: string; rows: number; columns: number; merged?: number; formulas?: number }[];
  tables?: { rows: number; columns: number }[];
  placeholders?: string[];
  pages?: number;
  form_fields?: number;
};
type Version = {
  id: number;
  version_no: number;
  filename: string;
  size: number;
  note: string | null;
  is_current: boolean;
  created_at: string;
  analysis: Analysis;
  fields: Field[] | null;
  change_summary: string[] | null;
};
type Template = {
  id: number;
  name: string;
  group_id: number;
  group_name: string;
  doc_type: string;
  description: string | null;
  is_active: boolean;
  updated_at: string;
  current_version: { version_no: number; filename: string } | null;
};
type Detail = Template & { versions: Version[] };

const docTypes = ["견적서", "발주서", "납품서", "검수확인서", "판매품의서", "구매품의서", "지출결의서", "세금계산서", "기타"];
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";
const primaryStyle =
  "rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50";
const FILE_TYPES = ".docx,.xlsx,.xls,.pdf,.csv,.txt";

async function api(url: string, options?: RequestInit) {
  const response = await fetch(url, { cache: "no-store", ...options });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new Error(
      typeof result?.detail === "string" ? result.detail : "입력값을 확인해 주세요.",
    );
  }
  return response.status === 204 ? null : response.json();
}

const send = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function FieldsEditor({
  version,
  canEdit,
  onSave,
}: {
  version: Version;
  canEdit: boolean;
  onSave: (fields: Field[]) => void;
}) {
  const isExcel = version.analysis.kind === "xlsx";
  const candidates = new Map<string, string | null>();
  for (const item of version.analysis.labels) {
    if (!candidates.has(item.text)) candidates.set(item.text, item.value_at ?? null);
  }
  const [fields, setFields] = useState<Field[]>(
    version.fields ??
      Array.from(candidates, ([label, valueAt]) => ({
        label,
        required: false,
        target: isExcel ? valueAt : null,
      })),
  );
  const [draft, setDraft] = useState("");
  const change = (index: number, patch: Partial<Field>) =>
    setFields(fields.map((f, i) => (i === index ? { ...f, ...patch } : f)));
  const used = new Set(fields.map((f) => f.label));
  const extra = (version.analysis.cells ?? []).filter((c) => !used.has(c.text));

  return (
    <div className="space-y-2">
      <p className="font-semibold">
        작성 항목 · {version.fields ? "사용자 확인됨" : "미확인 (후보 목록)"}
      </p>
      <p className="text-slate-500">
        {isExcel
          ? "입력 위치는 '시트!칸'(예: 발주서!B3)입니다. 자동으로 찾은 위치를 확인하고 틀리면 고치세요."
          : "DOCX는 {{항목명}} 표시와 이름이 같은 항목만 채워집니다."}
        {" "}공급가액·부가세·합계 역할을 지정하면 금액을 자동 계산합니다.
      </p>
      {fields.map((field, index) => (
        <div key={index} className="flex flex-wrap items-center gap-2">
          <input
            value={field.label}
            disabled={!canEdit}
            maxLength={100}
            onChange={(e) => change(index, { label: e.target.value })}
            className="w-40 rounded-lg border border-slate-300 bg-white px-3 py-1"
          />
          {isExcel && (
            <input
              value={field.target ?? ""}
              disabled={!canEdit}
              maxLength={150}
              placeholder="입력 위치"
              onChange={(e) => change(index, { target: e.target.value })}
              className="w-40 rounded-lg border border-slate-300 bg-white px-3 py-1"
            />
          )}
          <select
            value={field.type ?? "text"}
            disabled={!canEdit}
            onChange={(e) => change(index, { type: e.target.value as "text" | "number" })}
            className={buttonStyle}
          >
            <option value="text">글자</option>
            <option value="number">숫자</option>
          </select>
          <select
            value={field.role ?? ""}
            disabled={!canEdit}
            onChange={(e) => change(index, { role: (e.target.value || null) as Field["role"] })}
            className={buttonStyle}
          >
            <option value="">금액 역할 없음</option>
            <option value="supply">공급가액</option>
            <option value="vat">부가세</option>
            <option value="total">합계</option>
          </select>
          <label className="flex items-center gap-1 whitespace-nowrap">
            <input
              type="checkbox"
              checked={field.required}
              disabled={!canEdit}
              onChange={(e) => change(index, { required: e.target.checked })}
            />
            필수
          </label>
          {canEdit && (
            <button className={buttonStyle} onClick={() => setFields(fields.filter((_, i) => i !== index))}>
              빼기
            </button>
          )}
        </div>
      ))}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <select
            value=""
            onChange={(e) => {
              const cell = extra.find((c) => c.where === e.target.value);
              if (cell) {
                setFields([
                  ...fields,
                  { label: cell.text, required: false, target: isExcel ? (cell.value_at ?? null) : null },
                ]);
              }
            }}
            className={buttonStyle}
          >
            <option value="">모든 글자 칸에서 추가 ({extra.length})</option>
            {extra.map((c) => (
              <option key={c.where} value={c.where}>
                {c.where} · {c.text}
              </option>
            ))}
          </select>
          <input
            value={draft}
            maxLength={100}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="항목 직접 추가"
            className="rounded-lg border border-slate-300 bg-white px-3 py-1"
          />
          <button
            className={buttonStyle}
            aria-label="작성 항목 추가"
            onClick={() => {
              if (!draft.trim()) { toast.error("작성 항목 이름을 입력하세요."); return; }
              if (fields.some(f=>f.label.trim()===draft.trim())) { toast.error("같은 이름이 이미 있습니다."); return; }
              toast.success("항목을 추가했습니다. 저장하여 반영하세요.");
              setFields([...fields, { label: draft.trim(), required: false }]);
              setDraft("");
            }}
          >
            추가
          </button>
          <button
            className={buttonStyle}
            onClick={() => {
              if (fields.some((f) => !f.label.trim())) {
                toast.error("이름이 비어 있는 항목이 있습니다.");
                return;
              }
              onSave(
                fields.map((f) => ({
                  label: f.label.trim(),
                  required: f.required,
                  target: f.target?.trim() || null,
                  type: f.type ?? "text",
                  role: f.role ?? null,
                })),
              );
            }}
          >
            항목 확인 저장
          </button>
        </div>
      )}
    </div>
  );
}

function Templates({ user }: { user: User }) {
  const canManage = user.role === "admin" || user.role === "executive";
  const [groups, setGroups] = useState<Group[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [q, setQ] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [newGroup, setNewGroup] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api("/api/template-groups")
      .then(setGroups)
      .catch(() => setMessage("그룹을 불러오지 못했습니다."));
  }, [version]);

  useEffect(() => {
    const params = new URLSearchParams({ limit: "20", offset: String(offset) });
    if (q) params.set("q", q);
    if (groupFilter) params.set("group_id", groupFilter);
    if (typeFilter) params.set("doc_type", typeFilter);
    if (activeFilter) params.set("is_active", activeFilter);
    api(`/api/templates?${params}`)
      .then(setTemplates)
      .catch(() => setMessage("양식 목록을 불러오지 못했습니다."));
  }, [q, groupFilter, typeFilter, activeFilter, offset, version]);

  const refresh = () => setVersion((v) => v + 1);

  const run = useCallback(async (action: () => Promise<void>) => {
    setMessage("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "처리하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }, []);

  const open = (id: number) => run(async () => setDetail(await api(`/api/templates/${id}`)));

  const update = (result: Detail) => {
    setDetail(result);
    refresh();
  };

  function createGroup(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      await api("/api/template-groups", send("POST", { name: newGroup }));
      setNewGroup("");
      refresh();
    });
  }

  const renameGroup = (group: Group) =>
    run(async () => {
      const name = window.prompt("새 그룹 이름", group.name);
      if (name===null) return;
      if (!name.trim()) { toast.error("그룹 이름을 입력하세요."); return; }
      await api(`/api/template-groups/${group.id}`, send("PUT", { name, description: group.description }));
      refresh();
    });

  const deleteGroup = (group: Group) =>
    run(async () => {
      if (!window.confirm(`'${group.name}' 그룹을 삭제할까요?`)) return;
      await api(`/api/template-groups/${group.id}`, { method: "DELETE" });
      refresh();
    });

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form);
    if (!body.get("description")) body.delete("description");
    run(async () => {
      const created: Detail = await api("/api/templates", { method: "POST", body });
      form.reset();
      update(created);
    });
  }

  function uploadVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail) return;
    const form = event.currentTarget;
    const body = new FormData(form);
    if (!body.get("note")) body.delete("note");
    run(async () => {
      const result: Detail = await api(`/api/templates/${detail.id}/versions`, { method: "POST", body });
      form.reset();
      update(result);
    });
  }

  const patch = (data: Record<string, unknown>) =>
    run(async () => {
      if (detail) update(await api(`/api/templates/${detail.id}`, send("PATCH", data)));
    });

  const restore = (target: Version) =>
    run(async () => {
      if (!window.confirm(`버전 ${target.version_no}을 최신 버전으로 지정할까요?`)) return;
      update(await api(`/api/templates/versions/${target.id}/restore`, { method: "POST" }));
    });

  const saveFields = (target: Version, fields: Field[]) =>
    run(async () => {
      await api(`/api/templates/versions/${target.id}/fields`, send("PUT", { fields }));
      setDetail(await api(`/api/templates/${detail!.id}`));
      setMessage("항목을 저장했습니다.");
    });

  const reanalyze = (target: Version) =>
    run(async () => {
      await api(`/api/templates/versions/${target.id}/reanalyze`, { method: "POST" });
      setDetail(await api(`/api/templates/${detail!.id}`));
      toast.success("다시 분석했습니다. 아래 작성 항목을 확인하세요.");
    });

  const current = detail?.versions.find((v) => v.is_current);
  const dateText = (value: string) => new Date(value).toLocaleString("ko-KR");

  return (
    <>
      {message && <p className="text-sm text-red-600">{message}</p>}

      <section className="space-y-2 rounded-2xl bg-white p-5 text-sm shadow-sm">
        <h2 className="font-semibold">고객사·업무 그룹</h2>
        <ul className="space-y-1">
          {groups.map((group) => (
            <li key={group.id} className="flex items-center gap-2">
              <span className="flex-1">{group.name}</span>
              {canManage && (
                <>
                  <button disabled={busy} onClick={() => renameGroup(group)} className={buttonStyle}>
                    이름 변경
                  </button>
                  <button disabled={busy} onClick={() => deleteGroup(group)} className={`${buttonStyle} text-red-600`}>
                    삭제
                  </button>
                </>
              )}
            </li>
          ))}
          {groups.length === 0 && <li className="text-slate-500">그룹이 없습니다. 먼저 그룹을 만드세요.</li>}
        </ul>
        {canManage && (
          <form onSubmit={createGroup} className="flex gap-2">
            <input value={newGroup} onChange={(e) => setNewGroup(e.target.value)} required maxLength={100}
              placeholder="새 그룹 이름" className={inputStyle} />
            <button type="submit" disabled={busy} className={primaryStyle}>그룹 추가</button>
          </form>
        )}
      </section>

      {canManage && (
        <form onSubmit={upload} className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2">
          <h2 className="font-semibold sm:col-span-2">양식 등록</h2>
          <label>양식명<input name="name" required maxLength={200} className={inputStyle} /></label>
          <label>그룹
            <select name="group_id" required className={inputStyle}>
              <option value="">선택</option>
              {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
            </select>
          </label>
          <label>문서 유형
            <input name="doc_type" required maxLength={50} list="doc-types" className={inputStyle} />
            <datalist id="doc-types">{docTypes.map((t) => (<option key={t} value={t} />))}</datalist>
          </label>
          <label>파일 ({FILE_TYPES})
            <input type="file" name="file" required accept={FILE_TYPES} className={inputStyle} />
          </label>
          <label className="sm:col-span-2">설명
            <input name="description" maxLength={1000} className={inputStyle} />
          </label>
          <div><button type="submit" disabled={busy} className={primaryStyle}>{busy ? "올리는 중..." : "양식 등록"}</button></div>
        </form>
      )}

      <div className="flex flex-wrap gap-2 text-sm">
        <input value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }}
          placeholder="양식명 검색" className="rounded-lg border border-slate-300 bg-white px-3 py-2" />
        <select value={groupFilter} onChange={(e) => { setGroupFilter(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">전체 그룹</option>
          {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
        </select>
        <select value={typeFilter} onChange={(e) => { setTypeFilter(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">전체 유형</option>
          {docTypes.map((t) => (<option key={t} value={t}>{t}</option>))}
        </select>
        <select value={activeFilter} onChange={(e) => { setActiveFilter(e.target.value); setOffset(0); }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2">
          <option value="">사용 여부 전체</option>
          <option value="true">사용 중</option>
          <option value="false">사용 안 함</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>{["양식명", "그룹", "유형", "버전", "업데이트", "사용", ""].map((h) => (<th key={h} className="p-3">{h}</th>))}</tr>
          </thead>
          <tbody>
            {templates.map((t) => (
              <tr key={t.id} className="border-t border-slate-100">
                <td className="p-3">{t.name}</td>
                <td className="p-3">{t.group_name}</td>
                <td className="p-3">{t.doc_type}</td>
                <td className="p-3">v{t.current_version?.version_no}</td>
                <td className="p-3">{dateText(t.updated_at)}</td>
                <td className="p-3">{t.is_active ? "사용 중" : "사용 안 함"}</td>
                <td className="p-3"><button onClick={() => open(t.id)} className={buttonStyle}>상세</button></td>
              </tr>
            ))}
            {templates.length === 0 && (
              <tr><td colSpan={7} className="p-6 text-center text-slate-500">등록된 양식이 없습니다.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="flex gap-2">
        <button onClick={() => setOffset(offset - 20)} disabled={offset === 0} className={buttonStyle}>이전</button>
        <button onClick={() => setOffset(offset + 20)} disabled={templates.length < 20} className={buttonStyle}>다음</button>
      </div>

      {detail && current && (
        <section className="space-y-4 rounded-2xl bg-white p-5 text-sm shadow-sm">
          <h2 className="text-lg font-semibold">{detail.name}</h2>
          {canManage && (
            <div className="flex flex-wrap items-center gap-2">
              <select value={detail.group_id} onChange={(e) => patch({ group_id: Number(e.target.value) })} className={buttonStyle}>
                {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
              </select>
              <button onClick={() => patch({ is_active: !detail.is_active })} className={buttonStyle}>
                {detail.is_active ? "사용 중지" : "다시 사용"}
              </button>
            </div>
          )}

          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="font-semibold">
                분석 결과 (v{current.version_no}, {current.analysis.kind},{" "}
                {current.analysis.status === "ok" ? "분석 완료" : "분석 실패"})
              </p>
              {canManage && (
                <button disabled={busy} onClick={() => reanalyze(current)} className={buttonStyle}>
                  다시 분석
                </button>
              )}
            </div>
            {current.analysis.status !== "ok" && (
              <p className="text-red-600">오류 종류: {current.analysis.error ?? "알 수 없음"}</p>
            )}
            {current.analysis.warnings.map((w) => (<p key={w} className="text-amber-700">{w}</p>))}
            {current.analysis.sheets && (
              <p>
                시트:{" "}
                {current.analysis.sheets
                  .map((s) => `${s.name}(${s.rows}행×${s.columns}열${s.merged ? `, 병합 ${s.merged}` : ""}${s.formulas ? `, 수식 ${s.formulas}` : ""})`)
                  .join(", ")}
              </p>
            )}
            {current.analysis.item_tables && current.analysis.item_tables.length > 0 && (
              <div>
                <p className="font-semibold">찾은 품목표 (행 채우기는 다음 단계에서 지원)</p>
                {current.analysis.item_tables.map((t) => (
                  <p key={`${t.sheet}${t.header_row}`} className="text-slate-600">
                    {t.sheet} {t.header_row}행 · 열: {t.columns.map((c) => c.text).join(" / ")} · 빈 행 {t.data_rows}개
                  </p>
                ))}
              </div>
            )}
            {current.analysis.item_placeholders?.map((t) => (
              <p key={`${t.sheet}${t.row}`} className="text-slate-600">
                품목표 표시: {t.sheet} {t.row}행부터 최대 {t.capacity}줄 · 열:{" "}
                {t.columns.map((c) => c.name).join(" / ")}
              </p>
            ))}
            {current.analysis.tables && <p>표: {current.analysis.tables.length}개</p>}
            {current.analysis.pages !== undefined && (
              <p>쪽수: {current.analysis.pages} · 입력 필드: {current.analysis.form_fields ?? 0}개</p>
            )}
            {current.analysis.placeholders && current.analysis.placeholders.length > 0 && (
              <p>치환 표시: {current.analysis.placeholders.map((p) => `{{${p}}}`).join(", ")}</p>
            )}
            <p className="text-slate-500">
              항목 후보 {current.analysis.labels.length}개:{" "}
              {current.analysis.labels.map((l) => l.text).join(", ") || "없음"}
            </p>
            <details>
              <summary className="cursor-pointer text-slate-600">
                양식에서 읽은 모든 글자 칸 ({current.analysis.cells?.length ?? 0}개)
              </summary>
              <ul className="mt-1 grid gap-x-4 sm:grid-cols-2">
                {(current.analysis.cells ?? []).map((c) => (
                  <li key={c.where} className="text-slate-600">
                    {c.where} · {c.text}
                  </li>
                ))}
              </ul>
            </details>
          </div>

          <FieldsEditor key={current.id} version={current} canEdit={canManage} onSave={(fields) => saveFields(current, fields)} />

          <div className="space-y-2">
            <p className="font-semibold">버전 이력</p>
            {[...detail.versions].reverse().map((v) => (
              <div key={v.id} className="rounded-lg border border-slate-200 p-3">
                <p>
                  v{v.version_no} {v.is_current && "(최신)"} · {v.filename} · {dateText(v.created_at)}
                  {v.note && ` · ${v.note}`}
                </p>
                {v.change_summary && (
                  <ul className="list-disc pl-5 text-slate-600">
                    {v.change_summary.map((c) => (<li key={c}>{c}</li>))}
                  </ul>
                )}
                <div className="mt-2 flex gap-2">
                  <a href={`/api/templates/versions/${v.id}/download`} className={buttonStyle}>원본 받기</a>
                  {canManage && !v.is_current && (
                    <button disabled={busy} onClick={() => restore(v)} className={buttonStyle}>이 버전으로 복원</button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {canManage && (
            <form onSubmit={uploadVersion} className="flex flex-wrap items-end gap-2">
              <label>새 버전 파일
                <input type="file" name="file" required accept={FILE_TYPES} className={inputStyle} />
              </label>
              <label>변경 메모
                <input name="note" maxLength={500} className={inputStyle} />
              </label>
              <button type="submit" disabled={busy} className={primaryStyle}>새 버전 등록</button>
            </form>
          )}
        </section>
      )}
    </>
  );
}

export default function TemplatesPage() {
  return (
    <AppShell title="양식 관리">{(user) => <Templates user={user} />}</AppShell>
  );
}