"use client";

import { useEffect } from "react";
import { toast } from "sonner";

const FIELD_NAMES: Record<string, string> = {
  title: "제목", name: "이름", email: "이메일", password: "비밀번호",
  amount: "금액", unit_price: "단가", quantity: "수량", memo: "메모", note: "메모",
  scheduled_date: "납품 예정일", delivered_date: "납품 완료일",
  inspection_date: "검수일", inspection_scheduled_date: "검수 예정일",
  status: "상태", due_date: "마감일", start_date: "시작일",
  order_date: "발주일", issue_date: "작성일", delivery_date: "납기",
  start_at: "시작", end_at: "종료", tx_date: "거래일",
  supplier_id: "공급사", customer_id: "고객사", project_id: "프로젝트",
  approver_id: "결재자", content: "내용", items: "품목", file: "파일",
  category: "구분", group_id: "그룹", doc_type: "문서 유형", role: "권한",
  question: "질문", values: "입력값", template_id: "양식", file_id: "파일",
};

const TYPE_TEXT: Record<string, string> = {
  missing: "입력하지 않았습니다",
  string_too_short: "비어 있거나 너무 짧습니다",
  string_too_long: "너무 깁니다",
  too_short: "하나 이상 필요합니다",
  too_long: "개수가 너무 많습니다",
  date_parsing: "날짜 형식이 올바르지 않습니다",
  date_from_datetime_parsing: "날짜 형식이 올바르지 않습니다",
  date_type: "날짜를 입력하세요",
  datetime_parsing: "날짜·시간 형식이 올바르지 않습니다",
  int_parsing: "숫자로 입력하세요",
  int_type: "숫자로 입력하세요",
  greater_than: "허용 범위를 벗어났습니다",
  greater_than_equal: "허용 범위를 벗어났습니다",
  less_than: "허용 범위를 벗어났습니다",
  less_than_equal: "허용 범위를 벗어났습니다",
  literal_error: "선택한 값이 올바르지 않습니다",
  string_pattern_mismatch: "형식이 올바르지 않습니다",
  value_error: "값을 확인하세요",
};

const STATUS_TEXT: Record<number, string> = {
  401: "로그인이 필요합니다.",
  403: "권한이 없습니다.",
  404: "찾을 수 없습니다.",
  413: "파일이 너무 큽니다.",
  429: "요청이 너무 많습니다. 잠시 후 다시 시도하세요.",
};

type Problem = { loc?: unknown[]; type?: string; msg?: string };

function describe(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return (detail as Problem[])
      .slice(0, 3)
      .map((item) => {
        const key = [...(item.loc ?? [])].reverse().find((v) => typeof v === "string");
        const field = typeof key === "string" ? (FIELD_NAMES[key] ?? key) : "입력값";
        return `${field}: ${TYPE_TEXT[item.type ?? ""] ?? item.msg ?? "값을 확인하세요"}`;
      })
      .join(" / ");
  }
  if (STATUS_TEXT[status]) return STATUS_TEXT[status];
  if (status >= 500) return "서버 오류가 발생했습니다. 잠시 후 다시 시도하세요.";
  return "요청을 처리하지 못했습니다.";
}

export default function ToastBridge() {
  useEffect(() => {
    const original = window.fetch;
    window.fetch = async (input, init) => {
      const url =
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const isApi = url.includes("/api/");
      try {
        const response = await original(input, init);
        // 로그인 상태 확인 실패는 화면 이동으로 처리하므로 알리지 않음
        if (isApi && !response.ok && !url.includes("/api/auth/me")) {
          const body = await response.clone().json().catch(() => null);
          const message = describe(body?.detail, response.status);
          toast.error(message, { id: message });
        }
        return response;
      } catch (error) {
        if (isApi) toast.error("서버에 연결할 수 없습니다.", { id: "network" });
        throw error;
      }
    };
    return () => {
      window.fetch = original;
    };
  }, []);

  return null;
}