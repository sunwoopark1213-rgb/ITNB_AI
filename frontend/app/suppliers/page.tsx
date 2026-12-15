"use client";

import { useState } from "react";
import AppShell, { User } from "../../components/AppShell";
import CrudPanel, { Field } from "../../components/CrudPanel";

const supplierFields: Field[] = [
  { key: "name", label: "공급사명", type: "text", required: true, max: 200, table: true },
  { key: "business_number", label: "사업자등록번호", type: "text", max: 20, table: true },
  { key: "contact_name", label: "담당자", type: "text", max: 100, table: true },
  { key: "phone", label: "전화번호", type: "text", max: 50, table: true },
  { key: "email", label: "이메일", type: "text", max: 255, table: true },
  { key: "memo", label: "메모", type: "text", max: 2000 },
];

const categoryFields: Field[] = [
  { key: "group_name", label: "분류 기준", type: "text", required: true, max: 50, table: true },
  { key: "name", label: "분류명", type: "text", required: true, max: 100, table: true },
  { key: "description", label: "설명", type: "text", max: 500, table: true },
];

function Purchasing({ user }: { user: User }) {
  const [tab, setTab] = useState<"suppliers" | "categories">("suppliers");

  return (
    <>
      <div className="flex gap-2">
        {(["suppliers", "categories"] as const).map((name) => (
          <button
            key={name}
            onClick={() => setTab(name)}
            className={`rounded-lg px-4 py-2 text-sm ${
              tab === name ? "bg-blue-700 text-white" : "bg-white"
            }`}
          >
            {name === "suppliers" ? "공급사" : "발주 분류"}
          </button>
        ))}
      </div>
      <CrudPanel
        key={tab}
        user={user}
        endpoint={`/api/${tab}`}
        noun={tab === "suppliers" ? "공급사" : "분류"}
        fields={tab === "suppliers" ? supplierFields : categoryFields}
      />
    </>
  );
}

export default function SuppliersPage() {
  return (
    <AppShell title="공급사·발주 분류">
      {(user) => <Purchasing user={user} />}
    </AppShell>
  );
}