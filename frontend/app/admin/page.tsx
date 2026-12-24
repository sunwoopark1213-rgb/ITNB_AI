"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell, { User } from "../../components/AppShell";

type Account = User & { department?: string; is_active: boolean };
type Log = {
  id: number;
  action: string;
  email: string | null;
  ip: string | null;
  target_type: string | null;
  target_id: number | null;
  created_at: string;
};

const roles: Record<string, string> = {
  admin: "관리자",
  executive: "임원",
  staff: "직원",
};
const positions = [
  "프로",
  "매니저",
  "주임",
  "대리",
  "과장",
  "차장",
  "부장",
  "이사",
  "상무",
  "전무",
  "부사장",
  "사장",
  "대표이사",
];
const PAGE_SIZE = 30;
const inputStyle =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";
const buttonStyle =
  "rounded-lg border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40";

function Admin({ user }: { user: User }) {
  const isAdmin = user.role === "admin";
  const locked = (a: Account) =>
    a.id === user.id ||
    (!isAdmin && (a.role === "admin" || a.position === "대표이사"));
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [logs, setLogs] = useState<Log[]>([]);
  const [offset, setOffset] = useState(0);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    try {
      const [users, audit] = await Promise.all(
        [
          "/api/admin/users",
          `/api/admin/audit?limit=${PAGE_SIZE}&offset=${offset}`,
        ].map(async (url) => {
          const response = await fetch(url, { cache: "no-store" });
          if (!response.ok) throw new Error("load failed");
          return response.json();
        }),
      );
      setAccounts(users);
      setLogs(audit);
    } catch {
      setMessage("불러오지 못했습니다. 관리자 권한을 확인하세요.");
    }
  }, [offset]);

  useEffect(() => {
    load();
  }, [load]);

  async function send(url: string, method: string, body: unknown) {
    setMessage("");
    try {
      const response = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        const result = await response.json().catch(() => null);
        setMessage(
          typeof result?.detail === "string"
            ? result.detail
            : "입력값을 확인하세요. 비밀번호는 12자 이상입니다.",
        );
        return false;
      }
      setMessage("저장했습니다.");
      await load();
      return true;
    } catch {
      setMessage("서버에 연결할 수 없습니다.");
      return false;
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    if (data.position === "대표이사") data.role = "executive";
    if (await send("/api/admin/users", "POST", data)) form.reset();
  }

  const change = (account: Account, body: unknown) => {
    if (!window.confirm(`${account.email} 계정을 변경할까요?`)) return;
    send(`/api/admin/users/${account.id}`, "PATCH", body);
  };

  return (
    <>
      {message && <p className="text-sm">{message}</p>}
      <form
        onSubmit={handleSubmit}
        className="grid gap-3 rounded-2xl bg-white p-5 text-sm shadow-sm sm:grid-cols-2"
      >
        <label>
          이메일
          <input name="email" type="email" required className={inputStyle} />
        </label>
        <label>
          이름
          <input name="name" required maxLength={100} className={inputStyle} />
        </label>
        <label>
          부서
          <input name="department" maxLength={50} className={inputStyle} />{" "}
        </label>
        <label>
          직급
          <select
            name="position"
            required
            defaultValue=""
            className={inputStyle}
          >
            <option value="" disabled>
              직급 선택
            </option>
            {positions
              .filter((p) => isAdmin || p !== "대표이사")
              .map((p) => (
                <option key={p}>{p}</option>
              ))}
          </select>
        </label>
        <label>
          권한 (대표이사는 임원 권한 자동 적용)
          <select name="role" defaultValue="staff" className={inputStyle}>
            {Object.entries(roles)
              .filter(([v]) => isAdmin || v !== "admin")
              .map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
          </select>
        </label>
        <label>
          초기 비밀번호 (12자 이상)
          <input
            name="password"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            maxLength={128}
            className={inputStyle}
          />
        </label>
        <div>
          <button
            type="submit"
            className="rounded-lg bg-blue-700 px-4 py-2 text-white"
          >
            계정 만들기
          </button>
        </div>
      </form>

      <div className="overflow-x-auto rounded-2xl bg-white p-3 shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <tbody>
            {accounts.map((account) => (
              <tr key={account.id} className="border-t border-slate-100">
                <td className="p-2">{account.name}</td>
                <td className="p-2">{account.email}</td>
                <td>
                  <button
                    className={buttonStyle}
                    disabled={locked(account)}
                    onClick={() => {
                      const department = prompt(
                        "부서",
                        account.department || "",
                      );
                      if (department !== null) change(account, { department });
                    }}
                  >
                    {account.department || "부서 지정"}
                  </button>
                </td>
                <td className="p-2">
                  <select
                    aria-label={account.name + " 직급"}
                    value={account.position ?? ""}
                    disabled={locked(account)}
                    onChange={(e) =>
                      change(
                        account,
                        e.target.value === "대표이사"
                          ? { position: "대표이사", role: "executive" }
                          : { position: e.target.value || null },
                      )
                    }
                    className={buttonStyle}
                  >
                    <option value="">미지정</option>
                    {positions
                      .filter(
                        (p) =>
                          isAdmin || p !== "대표이사" || p === account.position,
                      )
                      .map((p) => (
                        <option key={p}>{p}</option>
                      ))}
                  </select>
                </td>
                <td className="p-2">
                  <select
                    aria-label={account.name + " 권한"}
                    value={account.role}
                    disabled={
                      locked(account) || account.position === "대표이사"
                    }
                    onChange={(e) => change(account, { role: e.target.value })}
                    className={buttonStyle}
                  >
                    {Object.entries(roles)
                      .filter(
                        ([v]) => isAdmin || v !== "admin" || account.role === v,
                      )
                      .map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                  </select>
                </td>
                <td className="p-2">
                  <button
                    disabled={locked(account)}
                    onClick={() =>
                      change(account, { is_active: !account.is_active })
                    }
                    className={buttonStyle}
                  >
                    {account.is_active ? "사용 중지" : "다시 사용"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 className="font-semibold">감사로그</h2>
      <div className="overflow-x-auto rounded-2xl bg-white p-3 shadow-sm">
        <table className="w-full whitespace-nowrap text-left text-sm">
          <tbody>
            {logs.map((log) => (
              <tr key={log.id} className="border-t border-slate-100">
                <td className="p-2">
                  {new Date(log.created_at).toLocaleString("ko-KR")}
                </td>
                <td className="p-2">{log.email}</td>
                <td className="p-2">{log.action}</td>
                <td className="p-2">
                  {log.target_type && `${log.target_type} #${log.target_id}`}
                </td>
                <td className="p-2">{log.ip}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex gap-2">
        <button
          onClick={() => setOffset(offset - PAGE_SIZE)}
          disabled={offset === 0}
          className={buttonStyle}
        >
          이전
        </button>
        <button
          onClick={() => setOffset(offset + PAGE_SIZE)}
          disabled={logs.length < PAGE_SIZE}
          className={buttonStyle}
        >
          다음
        </button>
      </div>
    </>
  );
}

export default function AdminPage() {
  return (
    <AppShell title="관리자·보안 설정">
      {(user) => <Admin user={user} />}
    </AppShell>
  );
}
