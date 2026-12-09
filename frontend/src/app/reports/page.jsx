"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { downloadReportFile, listReports } from "@/lib/api/reports";

const LOAI = {
  investigation: { nhan: "Điều tra", cls: "bg-teal-50 text-teal-700" },
  dashboard_summary: { nhan: "Tổng quan SOC", cls: "bg-indigo-50 text-indigo-700" },
};

const gioMay = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN") : "—");

export default function ReportsPage() {
  const [busyKey, setBusyKey] = useState(null);
  const [errMsg, setErrMsg] = useState("");

  const { data, isLoading, isError, refetch, isFetching } = useQuery({
    queryKey: ["reports"],
    queryFn: () => listReports(100, 0),
    staleTime: 10000,
  });

  async function tai(id, fmt) {
    setErrMsg("");
    setBusyKey(`${id}:${fmt}`);
    try {
      await downloadReportFile(id, fmt);
    } catch {
      setErrMsg("Không tải được file báo cáo. Vui lòng thử lại.");
    } finally {
      setBusyKey(null);
    }
  }

  const items = data?.items ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">
            Báo cáo SOC
          </h2>
          <p className="text-xs text-slate-500">
            Lịch sử các bản snapshot báo cáo điều tra và tổng quan. Tải trực tiếp dạng PDF, Markdown hoặc JSON kèm mã băm SHA-256 kiểm chứng.
          </p>
        </div>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="rounded-full border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          {isFetching ? "Đang tải…" : "Làm mới"}
        </button>
      </div>

      {errMsg && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errMsg}
        </div>
      )}

      {isError && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          Không tải được danh sách báo cáo. Kiểm tra kết nối backend và PostgreSQL.
        </div>
      )}

      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        {isLoading ? (
          <p className="p-6 text-center text-sm text-slate-500">Đang tải danh sách báo cáo…</p>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            Chưa có báo cáo nào được xuất. Bạn có thể xuất báo cáo trực tiếp từ trang{" "}
            <a href="/search" className="font-medium text-teal-700 underline">Điều tra</a>{" "}
            hoặc{" "}
            <a href="/dashboard" className="font-medium text-teal-700 underline">Tổng quan</a>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Tiêu đề</th>
                  <th className="px-4 py-2.5 font-medium">Loại</th>
                  <th className="px-4 py-2.5 font-medium">Người xuất</th>
                  <th className="px-4 py-2.5 font-medium">Thời điểm</th>
                  <th className="px-4 py-2.5 font-medium">SHA-256</th>
                  <th className="px-4 py-2.5 text-right font-medium">Tải về</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((r) => {
                  const badge = LOAI[r.report_type] ?? { nhan: r.report_type, cls: "bg-slate-100 text-slate-600" };
                  return (
                    <tr key={r.id} className="hover:bg-slate-50/70">
                      <td className="max-w-[340px] truncate px-4 py-3 font-medium text-slate-900" title={r.title}>
                        {r.title}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${badge.cls}`}>
                          {badge.nhan}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-600">{r.author_name || "—"}</td>
                      <td className="whitespace-nowrap px-4 py-3 tabular-nums text-slate-600">
                        {gioMay(r.created_at)}
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-slate-500" title={r.content_sha256}>
                        {(r.content_sha256 || "").slice(0, 12)}…
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {["pdf", "md", "json"].map((fmt) => {
                            const key = `${r.id}:${fmt}`;
                            return (
                              <button
                                key={fmt}
                                type="button"
                                disabled={busyKey === key}
                                onClick={() => tai(r.id, fmt)}
                                className={
                                  "rounded-lg border px-2 py-1 text-[11px] font-medium uppercase transition disabled:opacity-50 " +
                                  (fmt === "pdf"
                                    ? "border-teal-200 bg-teal-50 text-teal-800 hover:bg-teal-100"
                                    : "border-slate-200 text-slate-600 hover:bg-slate-100")
                                }
                              >
                                {busyKey === key ? "…" : fmt}
                              </button>
                            );
                          })}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
