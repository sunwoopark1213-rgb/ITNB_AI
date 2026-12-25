"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";

const hints: Record<string, string> = {
  "/": "오늘 확인할 문서를 살펴보세요. 오류가 있는 문서부터 열어 어떤 항목을 고쳐야 하는지 확인할 수 있어요.",
  "/partners":
    "처음이라면 여기서 시작하세요. 예를 들어 고객사와 ‘서버 10대 납품’ 프로젝트를 등록하고 참여자를 지정해요. 목록이 비어 있다면 관리자에게 배정을 요청하세요.",
  "/criteria":
    "검증에 사용할 품목과 단가 기준을 확인하세요. 프로젝트마다 계약 조건이 다를 수 있어요.",
  "/drafts":
    "프로젝트를 선택하고 품목과 수량을 입력해 문서 초안을 만드세요. 발송 전에 담당자와 날짜를 확인하세요.",
  "/validate":
    "검사할 발주서를 먼저 올리고 비교할 견적서를 추가하세요. 추출한 수량과 금액을 원본과 대조한 뒤 검증을 실행해요.",
  "/archive":
    "프로젝트별로 검증한 문서를 찾으세요. 오류를 고친 파일은 원본과 연결해 수정 전후를 확인할 수 있어요.",
  "/operations":
    "같은 모델의 공급사별 단가를 비교하고, 매입·판매·비용을 등록해 프로젝트 손익을 확인하세요. 검증한 문서는 손익에 자동 합산되지 않아요.",
  "/admin":
    "함께 일할 직원의 계정과 권한을 관리하세요. 프로젝트별 문서 접근 범위는 거래처·프로젝트 관리에서 설정해요.",
};

type Menu = { name: string; href?: string };
const seen = new Set<string>();

export default function MenuTour({
  userId,
  menus,
}: {
  userId: number;
  menus: Menu[];
}) {
  const key = "itnb.menuTour.v1." + userId;
  const [step, setStep] = useState<number | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const steps = Object.keys(hints).flatMap((path) =>
    menus.filter((m) => m.href === path),
  );
  const current = steps[step ?? -1];

  useEffect(() => {
    if (seen.has(key)) return;
    try {
      if (localStorage.getItem(key)) return;
    } catch {
      /* session only */
    }
    setStep(-1);
  }, [key]);

  function select(next: number | null) {
    seen.add(key);
    try {
      localStorage.setItem(key, "1");
    } catch {
      /* session only */
    }
    setStep(next);
  }

  const open = step !== null;
  useLayoutEffect(() => {
    if (!open) return;
    const modal = dialog.current!;
    const x = window.scrollX,
      y = window.scrollY;
    const overflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    modal.showModal();
    return () => {
      modal.close();
      document.documentElement.style.overflow = overflow;
      window.scrollTo(x, y);
    };
  }, [open]);

  useLayoutEffect(() => {
    if (!open) return;
    const panel = card.current!;
    panel.focus({ preventScroll: true });
    panel.scrollTop = 0;
    const target = document.querySelector<HTMLElement>(
      '.sidepanel nav a[href="' + current?.href + '"]',
    );
    if (!target) return;
    function position() {
      const w = innerWidth,
        h = innerHeight;
      target!.scrollIntoView({
        block: w >= 768 ? "nearest" : "center",
        behavior: "instant",
      });
      const r = target!.getBoundingClientRect();
      Object.assign(ring.current!.style, {
        left: r.left + "px",
        top: r.top + "px",
        width: r.width + "px",
        height: r.height + "px",
      });
      const side = w >= 768;
      const below = r.bottom + 16;
      const above = !side && r.top > h - r.bottom;
      panel.style.maxHeight =
        (side ? h - 24 : above ? r.top - 28 : h - below - 12) + "px";
      const height = panel.offsetHeight;
      panel.style.left =
        (side ? r.right + 32 : (w - panel.offsetWidth) / 2) + "px";
      panel.style.top =
        (side
          ? Math.max(
              12,
              Math.min(h - height - 12, r.top + r.height / 2 - height / 2),
            )
          : above
            ? r.top - height - 16
            : below) + "px";
    }
    position();
    window.addEventListener("resize", position);
    return () => window.removeEventListener("resize", position);
  }, [open, current?.href]);

  const last = step === steps.length - 1;
  return (
    <>
      <button
        className="mt-5 w-full rounded-lg border border-sky-300/40 py-2 text-sm text-sky-100 hover:bg-white/10"
        onClick={() => select(0)}
      >
        사용법 다시 둘러보기
      </button>
      <dialog
        ref={dialog}
        aria-labelledby="tour-title"
        onCancel={(e) => {
          e.preventDefault();
          select(null);
        }}
        className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden bg-transparent p-0 text-slate-900 backdrop:bg-transparent"
      >
        {current ? (
          <div
            ref={ring}
            className="absolute rounded-lg"
            style={{
              boxShadow: "0 0 0 3px #5eead4, 0 0 0 200vmax rgba(5,17,38,.74)",
            }}
          />
        ) : (
          <div className="absolute inset-0 bg-slate-950/60" />
        )}
        <div
          key={current ? "tour" : "intro"}
          ref={card}
          tabIndex={-1}
          className={
            "absolute w-[min(380px,92vw)] overflow-auto rounded-2xl bg-white p-5 shadow-xl outline-none " +
            (current
              ? ""
              : "left-1/2 top-1/2 max-h-[92dvh] -translate-x-1/2 -translate-y-1/2")
          }
        >
          <div aria-live="polite" aria-atomic="true">
            <div className="text-xs font-bold tracking-wide text-blue-700">
              {current
                ? "메뉴 안내  " + (step! + 1) + " / " + steps.length
                : "ITNB  ·  시작 안내"}
            </div>
            <h2 id="tour-title" className="mt-2 text-xl font-bold">
              {current?.name ?? "어디서 시작하면 될까요?"}
            </h2>
            <p
              className="mt-2 text-sm leading-6 text-slate-600"
              style={{ wordBreak: "keep-all" }}
            >
              {current
                ? hints[current.href!]
                : "프로젝트를 찾고 발주서를 검증하는 순서대로 메뉴를 소개할게요. 나중에 메뉴 아래 ‘사용법 다시 둘러보기’로 언제든 다시 볼 수 있어요."}
            </p>
          </div>
          <div className="mt-5 flex items-center gap-3 text-sm">
            <button
              className="mr-auto py-2 text-slate-600"
              onClick={() => select(null)}
            >
              {current ? "그만 보기" : "나중에"}
            </button>
            {step !== null && step > 0 && (
              <button onClick={() => select(step - 1)}>이전</button>
            )}
            <button
              className="rounded-lg bg-blue-700 px-4 py-2 font-semibold text-white"
              onClick={() => select(last ? null : (step ?? -1) + 1)}
            >
              {current ? (last ? "완료" : "다음") : "사용법 둘러보기"}
            </button>
          </div>
        </div>
      </dialog>
    </>
  );
}
