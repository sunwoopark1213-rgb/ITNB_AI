"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { User } from "./AppShell";

export type Option = { value: string; label: string };

export type Field = {
  key: string;
  label: string;
  type: "text" | "date" | "datetime-local" | "select";
  required?: boolean;
  max?: number;
  options?: Option[];
  numeric?: boolean;
  nameKey?: string;
  defaultValue?: string;
  table?: boolean;
};

type Item = { id: number; [key: string]: string | number | null };

const PAGE_SIZE = 20;
const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle = "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm";

function toInputValue(field: Field, value: string | number | null) {
  if (value == null) return "";
  if (field.type !== "datetime-local") return String(value);
  const date = new Date(String(value));
  const local = date.getTime() - date.getTimezoneOffset() * 60000;
  return new Date(local).toISOString().slice(0, 16);
}

export default function CrudPanel({
  user,
  endpoint,
  noun,
  fields,
  queryString,
}: {
  user: User;
  endpoint: string;
  noun: string;
  fields: Field[];
  queryString?: string;
}) {
  const router = useRouter();
  const emptyForm: Record<string, string> = Object.fromEntries(
    fields.map((field) => [field.key, field.defaultValue ?? ""]),
  );
  const [items, setItems] = useState<Item[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState<Item | null>(null);
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const canDelete = user.role === "admin" || user.role === "executive";
  const columns = fields.filter((field) => field.table);
  const statusField = fields.find((field) => field.key === "status");

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (status) params.set("status", status);
      new URLSearchParams(queryString).forEach((value, key) =>
        params.set(key, value),
      );
      const response = await fetch(`${endpoint}?${params}`, { cache: "no-store" });
      if (response.status === 401) {
        router.replace("/login");
        return;
      }
      if (!response.ok) throw new Error("load failed");
      setItems(await response.json());
    } catch {
      setError("목록을 불러오지 못했습니다.");
    }
  }, [endpoint, offset, status, queryString, router]);

  useEffect(() => {
    load();
  }, [load]);

  function resetForm() {
    setForm(emptyForm);
    setEditing(null);
  }

  function startEdit(item: Item) {
    setForm(
      Object.fromEntries(
        fields.map((field) => [field.key, toInputValue(field, item[field.key])]),
      ),
    );
    setEditing(item);
    setError("");
  }

  async function send(url: string, options: RequestInit) {
    setError("");
    setSaving(true);
    try {
      const response = await fetch(url, options);
      if (response.ok) return true;
      if (response.status === 401) router.replace("/login");
      else if (response.status === 403) setError("권한이 없습니다.");
      else if (response.status === 409)
        setError("업무가 남아 있는 프로젝트는 삭제할 수 없습니다.");
      else if (response.status === 422)
        setError("입력값을 확인해 주세요. 마감일은 시작일 이후여야 합니다.");
      else setError("처리하지 못했습니다.");
    } catch {
      setError("서버에 연결할 수 없습니다.");
    } finally {
      setSaving(false);
    }
    return false;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const body = Object.fromEntries(
      fields.map((field) => {
        const value = form[field.key];
        if (value === "") return [field.key, null];
        if (field.type === "datetime-local")
          return [field.key, new Date(value).toISOString()];
        return [field.key, field.numeric ? Number(value) : value];
      }),
    );
    const ok = await send(editing ? `${endpoint}/${editing.id}` : endpoint, {
      method: editing ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (ok) {
      resetForm();
      await load();
    }
  }

  async function remove(item: Item) {
    if (!window.confirm(`'${item.name ?? item.title}' 항목을 삭제할까요?`)) return;
    const ok = await send(`${endpoint}/${item.id}`, { method: "DELETE" });
    if (ok) {
      if (editing?.id === item.id) resetForm();
      await load();
    }
  }

  function display(item: Item, field: Field) {
    if (field.type === "datetime-local")
      return new Date(String(item[field.key])).toLocaleString("ko-KR", {
        dateStyle: "short",
        timeStyle: "short",
      });
    if (field.nameKey) return item[field.nameKey];
    const option = field.options?.find((o) => o.value === item[field.key]);
    return option ? option.label : item[field.key];
  }

  function selectOptions(field: Field) {
    const options = field.options ?? [];
    const value = form[field.key];
    if (!value || options.some((o) => o.value === value)) return options;
    // 목록에 없는 기존 연결도 화면에 표시
    const label = field.nameKey ? editing?.[field.nameKey] : null;
    return [...options, { value, label: String(label ?? "(목록 외)") }];
  }

  return (
    <div className="space-y-4">
      {error && <p className="text-sm text-red-600">{error}</p>}

      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-2xl bg-white p-5 shadow-sm sm:grid-cols-2 xl:grid-cols-3"
      >
        {fields.map((field) => (
          <label key={field.key} className="space-y-1 text-sm">
            <span>{field.label}</span>
            {field.type === "select" ? (
              <select
                value={form[field.key]}
                onChange={(e) => setForm({ ...form, [field.key]: e.target.value })}
                className={inputStyle}
              >
                {!field.defaultValue && <option value="">선택 안 함</option>}
                {selectOptions(field).map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                type={field.type}
                required={field.required}
                maxLength={field.max}
                value={form[field.key]}
                onChange={(e) => setForm({ ...form, [field.key]: e.target.value })}
                className={inputStyle}
              />
            )}
          </label>
        ))}
        <div className="flex gap-2 sm:col-span-2 xl:col-span-3">
          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-blue-700 px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            {editing ? "수정 저장" : `${noun} 등록`}
          </button>
          {editing && (
            <button type="button" onClick={resetForm} className={buttonStyle}>
              취소
            </button>
          )}
        </div>
      </form>

      {statusField && (
        <select
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setOffset(0);
          }}
          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option value="">전체 상태</option>
          {statusField.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )}

      <div className="overflow-x-auto rounded-2xl bg-white shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <thead className="bg-slate-50">
            <tr>
              {columns.map((field) => (
                <th key={field.key} className="p-3">
                  {field.label}
                </th>
              ))}
              <th className="p-3">관리</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id} className="border-t border-slate-100">
                {columns.map((field) => (
                  <td key={field.key} className="p-3">
                    {display(item, field)}
                  </td>
                ))}
                <td className="space-x-2 p-3">
                  <button onClick={() => startEdit(item)} className={buttonStyle}>
                    수정
                  </button>
                  {canDelete && (
                    <button
                      onClick={() => remove(item)}
                      disabled={saving}
                      className={`${buttonStyle} text-red-600`}
                    >
                      삭제
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td
                  colSpan={columns.length + 1}
                  className="p-6 text-center text-slate-500"
                >
                  표시할 항목이 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="flex gap-2">
        <button
          onClick={() => setOffset(offset - PAGE_SIZE)}
          disabled={offset === 0}
          className={`${buttonStyle} disabled:opacity-40`}
        >
          이전
        </button>
        <button
          onClick={() => setOffset(offset + PAGE_SIZE)}
          disabled={items.length < PAGE_SIZE}
          className={`${buttonStyle} disabled:opacity-40`}
        >
          다음
        </button>
      </div>
    </div>
  );
}