"use client";
import { useState, useEffect, FormEvent } from "react";
import { toast } from "sonner";
import AppShell from "../../components/AppShell";
type Project = {
  id: number;
  name: string;
  customer: string;
  supplier: string;
  order: string;
  grant: { price: string; download: boolean };
};
export default function Drafts() {
  return <AppShell title="문서 자동 작성">{() => <Editor />}</AppShell>;
}
function Editor() {
  const [projects, set] = useState<Project[]>(),
    [pid, select] = useState(0),
    [order, mode] = useState(true),
    [two, more] = useState(false),
    [busy, lock] = useState(false);
  useEffect(() => {
    fetch("/api/validator/workspace")
      .then((r) => r.json())
      .then((d) => set(d.projects || []))
      .catch(() => set([]));
  }, []);
  const p = projects?.find((x) => x.id === pid);
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!p) return toast.error("프로젝트를 선택하세요.");
    const fd = new FormData(e.currentTarget);
    const lines = Array.from({ length: order && two ? 2 : 1 }, (_, i) => ({
      name: fd.get("name" + i),
      qty: Number(fd.get("qty" + i)),
      price: Number(fd.get("price" + i)),
    }));
    lock(true);
    try {
      const res = await fetch(
        "/api/validator/forms/" + pid + "/" + (order ? "order" : "acceptance"),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            issued: fd.get("issued") || new Date().toISOString().slice(0, 10),
            lines,
          }),
        },
      );
      if (!res.ok) return;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = order ? "ITNB_order.xlsx" : "DB_acceptance.docx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      toast.success("초안을 만들었습니다. 다운로드 파일을 확인하세요.");
    } catch {
      toast.error("파일을 내려받을 수 없습니다.");
    } finally {
      lock(false);
    }
  }
  return (
    <div className="dv">
      <section>
        <h3>프로젝트 정보로 초안 만들기</h3>
        <form onSubmit={create}>
          <fieldset disabled={busy} className="space-y-5">
            <div className="flex flex-wrap gap-3">
              <select
                aria-label="양식"
                onChange={(e) => {
                  mode(e.target.value === "order");
                  more(false);
                }}
              >
                <option value="order">ITNB 발주서 · Excel</option>
                <option value="acceptance">DB생명 검수확인서 · Word</option>
              </select>
              <select
                aria-label="프로젝트"
                required
                value={pid || ""}
                onChange={(e) => select(+e.target.value)}
              >
                <option value="">프로젝트 선택</option>
                {projects
                  ?.filter((x) => x.grant.download)
                  .map((x) => (
                    <option value={x.id} key={x.id}>
                      {x.customer} / {x.name}
                    </option>
                  ))}
              </select>
            </div>
            {projects && !projects.some((x) => x.grant.download) && (
              <p role="alert">
                다운로드 가능한 프로젝트가 없습니다. 권한을 확인하세요.
              </p>
            )}
            {order ? (
              <>
                <p>
                  공급사 {p?.supplier || "미지정"} · 발주번호{" "}
                  {p?.order || "미지정"} · VAT 10% 원 미만 절사
                </p>
                <label>
                  발주일
                  <input type="date" name="issued" required />
                </label>
              </>
            ) : (
              <p>
                프로젝트명과 품목·수량을 채웁니다. 요청일, 서명, 검수 단계와
                고정 문구는 직접 확인하세요.
              </p>
            )}
            <div key={pid + String(order)} className="space-y-3">
              {Array.from({ length: two ? 2 : 1 }, (_, i) => (
                <div key={i} className="grid sm:grid-cols-3 gap-3">
                  <label>
                    품목 {i + 1}
                    <input required name={"name" + i} maxLength={75} />
                  </label>
                  <label>
                    수량
                    <input
                      required
                      type="number"
                      min={1}
                      max={1000000}
                      name={"qty" + i}
                    />
                  </label>
                  {order && (
                    <label>
                      단가 (원)
                      <input
                        required
                        type="number"
                        min={1}
                        max={999999999999}
                        name={"price" + i}
                      />
                    </label>
                  )}
                </div>
              ))}
            </div>
            {order && (
              <button type="button" onClick={() => more(!two)}>
                {two ? "두 번째 품목 제외" : "+ 품목 추가"}
              </button>
            )}
            <p>
              기존 서식의 거래 조건과 담당자, 인쇄 범위를 확인한 뒤 제출하세요.
            </p>
            <button className="action">
              {busy ? "작성 중…" : "초안 다운로드"}
            </button>
          </fieldset>
        </form>
      </section>
    </div>
  );
}
