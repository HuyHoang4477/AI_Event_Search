"use client";

import { Fragment, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { listAudit } from "@/lib/api/chat";
import { downloadAuditCsv } from "@/lib/api/reports";

/**
 * Nhật ký kiểm toán — hạng mục giao nộp của đề tài.
 *
 * Trước đây trang này đọc `mock-data.js`. Nay đọc bảng `audit_log` thật, nơi
 * mọi lượt hỏi / duyệt / từ chối / đào sâu đều để lại dấu vết.
 *
 * Điểm đáng nhấn khi phản biện: cột `sql_executed` lưu câu SAU chuẩn hoá, tức
 * đúng chuỗi đã gửi cho ClickHouse chứ không phải chuỗi AI đề xuất trước kiểm
 * duyệt. Lưu chuỗi trước kiểm duyệt thì nhật ký sai lệch ngay tại chỗ nó cần
 * chính xác nhất.
 */

const HANH_DONG = {
  query: { nhan: "Hỏi", cls: "bg-teal-50 text-teal-700" },
  approve: { nhan: "Duyệt", cls: "bg-emerald-50 text-emerald-700" },
  reject: { nhan: "Từ chối", cls: "bg-rose-50 text-rose-700" },
  drilldown: { nhan: "Đào sâu", cls: "bg-violet-50 text-violet-700" },
  search: { nhan: "Tra cứu", cls: "bg-amber-50 text-amber-700" },
  report_export: { nhan: "Xuất báo cáo", cls: "bg-indigo-50 text-indigo-700" },
  report_download: { nhan: "Tải báo cáo", cls: "bg-sky-50 text-sky-700" }
};

function ChipHanhDong({ action }) {
  const a = HANH_DONG[action] ?? { nhan: action, cls: "bg-slate-100 text-slate-600" };
  return (
    <span className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${a.cls}`}>
      {a.nhan}
    </span>
  );
}

function ChipKiemDuyet({ verdict }) {
  if (!verdict) return <span className="text-slate-400">—</span>;
  const dat = verdict === "passed";
  return (
    <span
      className={
        "rounded px-1.5 py-0.5 text-[10px] font-medium " +
        (dat ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700")
      }
    >
      {dat ? "đạt" : "bị chặn"}
    </span>
  );
}

function DoTre({ ms }) {
  if (ms == null) return <span className="text-slate-400">—</span>;
  const mau = ms < 2000 ? "text-emerald-600" : ms < 10000 ? "text-amber-600" : "text-rose-600";
  return (
    <span className={`tabular-nums ${mau}`}>
      {ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`}
    </span>
  );
}

export default function AuditPage() {
  const [moId, setMoId] = useState(null);
  const [loc, setLoc] = useState("");
  const [exportingCsv, setExportingCsv] = useState(false);

  async function xuatCsv() {
    setExportingCsv(true);
    try {
      await downloadAuditCsv(loc || null, 1000);
    } finally {
      setExportingCsv(false);
    }
  }

  const { data, isLoading, isError } = useQuery({
    queryKey: ["audit", loc],
    queryFn: () => listAudit(100, loc || null),
    staleTime: 10000
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">Nhật ký kiểm toán</h2>
          <p className="text-xs text-slate-500">
            Mọi thao tác đều được ghi lại. Câu SQL lưu ở đây là câu{" "}
            <strong>đã chuẩn hoá</strong> — đúng thứ cơ sở dữ liệu thực sự chạy.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={loc}
            onChange={(e) => setLoc(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-700 outline-none focus:border-teal-500"
          >
            <option value="">Mọi hành động</option>
            {Object.entries(HANH_DONG).map(([k, v]) => (
              <option key={k} value={k}>{v.nhan}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={xuatCsv}
            disabled={exportingCsv}
            className="rounded-lg border border-teal-200 bg-teal-50 px-3 py-1.5 text-[11px] font-medium text-teal-800 hover:bg-teal-100 disabled:opacity-50"
          >
            {exportingCsv ? "Đang xuất…" : "Xuất CSV"}
          </button>
        </div>
      </div>

      {isError && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          Không tải được nhật ký. Kiểm tra backend và PostgreSQL đang chạy.
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-left text-slate-500 text-xs font-semibold">
                <th className="px-3 py-2.5 font-semibold">Thời điểm</th>
                <th className="px-3 py-2.5 font-semibold">Người dùng</th>
                <th className="px-3 py-2.5 font-semibold">Hành động</th>
                <th className="px-3 py-2.5 font-semibold">Câu hỏi</th>
                <th className="px-3 py-2.5 font-semibold">Kiểm duyệt</th>
                <th className="px-3 py-2.5 font-semibold">Độ trễ</th>
                <th className="px-3 py-2.5 font-semibold">Kết quả</th>
              </tr>
            </thead>
            <tbody>
              {(data ?? []).map((row) => (
                // `key` phải nằm ở PHẦN TỬ NGOÀI CÙNG mà map() trả ra — ở đây
                // là fragment, nên phải dùng <Fragment key=...> chứ không viết
                // tắt được thành <>.
                <Fragment key={row.id}>
                  <tr
                    onClick={() => setMoId(moId === row.id ? null : row.id)}
                    className="cursor-pointer border-t border-slate-200 transition-colors hover:bg-slate-50"
                  >
                    <td className="whitespace-nowrap px-3 py-2.5 tabular-nums text-slate-500">
                      {new Date(row.created_at).toLocaleString("vi-VN", {
                        day: "2-digit", month: "2-digit",
                        hour: "2-digit", minute: "2-digit"
                      })}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-700">{row.user}</td>
                    <td className="px-3 py-2.5"><ChipHanhDong action={row.action} /></td>
                    <td className="max-w-[280px] truncate px-3 py-2.5 text-slate-700">
                      {row.prompt || <span className="text-slate-400">—</span>}
                    </td>
                    <td className="px-3 py-2.5"><ChipKiemDuyet verdict={row.guardrail_verdict} /></td>
                    <td className="px-3 py-2.5"><DoTre ms={row.latency_ms} /></td>
                    <td className="px-3 py-2.5 tabular-nums text-slate-500">
                      {row.row_count ?? "—"}
                    </td>
                  </tr>

                  {moId === row.id && (
                    <tr className="animate-fade-in">
                      <td colSpan={7} className="border-t border-slate-200 px-3 py-3">
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-3.5">
                          <div className="mb-1.5 font-semibold text-slate-500 text-xs">
                            SQL đã chạy
                          </div>
                          {row.sql_executed ? (
                            <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[10.5px] leading-relaxed text-slate-700">
                              {row.sql_executed}
                            </pre>
                          ) : (
                            <p className="text-[11px] text-slate-500">
                              Hành động này không chạy câu lệnh nào.
                            </p>
                          )}
                          {row.run_id && (
                            <div className="mt-2 font-mono text-[10px] text-slate-400">
                              lượt chạy {row.run_id}
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>

        {isLoading && (
          <p className="p-4 text-xs text-slate-500">Đang tải…</p>
        )}
        {!isLoading && data?.length === 0 && (
          <p className="p-4 text-xs text-slate-500">
            Chưa có thao tác nào được ghi. Hỏi một câu ở trang Điều tra để bắt
            đầu.
          </p>
        )}
      </div>
    </div>
  );
}
