"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";

export type User = { id: number; email: string; name: string; position?: string | null; role: string };

const menus: { name: string; href?: string; adminOnly?: boolean; managerOnly?: boolean }[] = [
  { name: "대시보드", href: "/" },
  { name: "이메일 AI 관리", href: "/emails" },
  { name: "고객사 관리", href: "/customers" },
  { name: "공급사·발주 분류", href: "/suppliers" },
  { name: "발주서", href: "/orders" },
  { name: "정산·입출금", href: "/settlements", managerOnly: true },
  { name: "경영·영업 실적", href: "/business", managerOnly: true },
  { name: "납품·검수", href: "/deliveries" },
  { name: "프로젝트 및 업무", href: "/work" },
  { name: "일정 관리", href: "/schedule" },
  { name: "정기 업무", href: "/recurring" },
  { name: "견적·납품 문서", href: "/documents" },
  { name: "양식 관리", href: "/templates" },
  { name: "문서 작성", href: "/compose" },
  { name: "가격 및 VAT 검증", href: "/prices" },
  { name: "첨부·세금계산서", href: "/files" },
  { name: "결재 관리", href: "/approvals" },
  { name: "AI 챗봇", href: "/chat" },
  { name: "AI 보고서·브리핑", href: "/reports" },
  { name: "Slack 알림", href: "/slack" },
  { name: "관리자·보안 설정", href: "/admin", adminOnly: true },
];

const roleNames: Record<string, string> = {
  admin: "관리자",
  executive: "임원",
  staff: "직원",
};

export default function AppShell({
  title,
  children,
}: {
  title: string;
  children: (user: User) => ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const response = await fetch("/api/auth/me", { cache: "no-store" });
        if (response.status === 401) {
          router.replace("/login");
          return;
        }
        if (!response.ok) throw new Error("me failed");
        setUser(await response.json());
      } catch {
        setError("서버에 연결할 수 없습니다. 새로고침해 주세요.");
      }
    }
    load();
  }, [router]);

  async function logout() {
    try {
      const response = await fetch("/api/auth/logout", { method: "POST" });
      if (response.ok || response.status === 401) {
        router.replace("/login");
        return;
      }
    } catch {
      // 아래 오류 메시지로 안내
    }
    setError("로그아웃하지 못했습니다. 다시 시도해 주세요.");
  }

  if (!user) {
    return <main className="p-8">{error || "불러오는 중..."}</main>;
  }

  return (
    <div className="min-h-screen md:flex">
      <aside className="bg-slate-900 p-4 text-white md:w-64">
        <p className="mb-4 text-lg font-bold">ITNB Executive AI</p>
        <nav className="space-y-1">
          {menus
            .filter(
              (menu) =>
                (!menu.adminOnly || user.role === "admin" || (user.role === "executive" && user.position === "대표이사")) &&
                (!menu.managerOnly || user.role !== "staff"),
            )
            .map((menu) =>
              menu.href ? (
                <Link
                  key={menu.name}
                  href={menu.href}
                  className={`block rounded-lg px-3 py-2 text-sm ${
                    pathname === menu.href ? "bg-blue-700" : "hover:bg-slate-800"
                  }`}
                >
                  {menu.name}
                </Link>
              ) : (
                <div
                  key={menu.name}
                  className="flex justify-between px-3 py-2 text-sm text-slate-400"
                >
                  <span>{menu.name}</span>
                  <span className="text-xs">준비 중</span>
                </div>
              ),
            )}
        </nav>
      </aside>

      <main className="min-w-0 flex-1 space-y-6 p-6">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold">{title}</h1>
            <p className="text-sm text-slate-600">
              {user.name} {user.position} ({roleNames[user.role] ?? user.role})
            </p>
          </div>
          <button
            onClick={logout}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm"
          >
            로그아웃
          </button>
        </header>
        {error && <p className="text-sm text-red-600">{error}</p>}
        {children(user)}
      </main>
    </div>
  );
}