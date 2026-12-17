import type { ReactNode } from "react";
import { Toaster } from "sonner";
import ToastBridge from "../components/ToastBridge";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "./globals.css";

export const metadata = { title: "ITNB Executive AI" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body className="bg-slate-100 text-slate-900">
        {children}
        <Toaster richColors closeButton position="top-center" />
        <ToastBridge />
      </body>
    </html>
  );
}