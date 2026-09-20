"use client";

import { useState } from "react";
import { GuardrailChips } from "./guardrail-chips";

/**
 * Chốt CHỜ NGƯỜI DUYỆT — màn hình quan trọng nhất của cả đề tài.
 *
 * Ba lựa chọn, không phải hai: Duyệt / **Sửa rồi duyệt** / Từ chối.
 *
 * Ô sửa SQL nhìn thì nhỏ nhưng nó là thứ làm cho bộ kiểm duyệt CÓ LÝ DO TỒN
 * TẠI: không có nó, bộ kiểm duyệt chỉ đang kiểm câu lệnh do chính chương trình
 * tin cậy của mình vừa sinh ra — và hội đồng sẽ gọi đúng tên là thừa. Có nó,
 * bộ kiểm duyệt đang canh một đầu vào THẬT SỰ không tin cậy.
 */
export function ApprovalPanel({ run, onApprove, onReject, busy }) {
  const [sql, setSql] = useState(run.sql ?? "");
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState("");
  const [rejecting, setRejecting] = useState(false);

  const edited = editing && sql.trim() !== (run.sql ?? "").trim();
  const win = run.plan?.ir?.time_range;

  return (
    <div className="space-y-3.5 rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm font-semibold text-amber-700">
          Chờ bạn duyệt — chưa có truy vấn nào được chạy
        </div>
        {run.plan?.ir?.table && (
          <code className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700">
            bảng {run.plan.ir.table}
          </code>
        )}
      </div>

      {run.plan?.ir?.explanation && (
        <p className="text-sm text-slate-700">{run.plan.ir.explanation}</p>
      )}

      {/* Hiện KHOẢNG THỜI GIAN ĐÃ TÍNH. Dữ liệu là log lịch sử nên "24 giờ
          qua" được neo vào sự kiện mới nhất, không phải giờ máy tính — nếu
          không nói ra thì người dùng sẽ không hiểu vì sao số liệu là của
          tháng trước. */}
      {win && (
        <div className="text-[11px] text-slate-500">
          Khoảng thời gian:{" "}
          <span className="text-slate-500">
            {win.kind === "relative" ? `${win.last} gần nhất` : `${win.start} → ${win.end}`}
          </span>{" "}
          · neo theo sự kiện mới nhất trong dữ liệu
        </div>
      )}

      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
            ClickHouse SQL
          </span>
          <button
            type="button"
            onClick={() => setEditing((v) => !v)}
            className="text-[11px] text-teal-600 hover:text-teal-700"
          >
            {editing ? "Huỷ sửa" : "Sửa câu lệnh"}
          </button>
        </div>
        {editing ? (
          <textarea
            value={sql}
            onChange={(e) => setSql(e.target.value)}
            spellCheck={false}
            rows={Math.min(14, (sql.match(/\n/g)?.length ?? 0) + 3)}
            className="w-full rounded-lg border border-[hsl(var(--border))] bg-slate-50 p-3 font-mono text-[11.5px] leading-relaxed text-slate-900 outline-none focus:border-teal-500"
          />
        ) : (
          <pre className="overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-[11.5px] leading-relaxed text-slate-700">
            {run.sql}
          </pre>
        )}
        {edited && (
          <p className="text-[11px] text-amber-600">
            Câu đã sửa sẽ chạy lại <strong>đủ lớp 2 và lớp 3</strong> trước khi
            thực thi. Câu trả về dòng log thô sẽ bị chặn — dùng nút{" "}
            <strong>Đào sâu</strong> ở bảng kết quả để xem log.
          </p>
        )}
      </div>

      <GuardrailChips guardrail={run.guardrail} />

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button
          type="button"
          disabled={busy}
          onClick={() => onApprove(edited ? sql : null)}
          className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
        >
          {busy ? "Đang chạy…" : edited ? "Chạy bản đã sửa" : "Duyệt và chạy"}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => setRejecting((v) => !v)}
          className="rounded-lg border border-[hsl(var(--border))] px-4 py-2 text-sm text-slate-700 transition hover:border-rose-300 hover:text-rose-700 disabled:opacity-50"
        >
          Từ chối
        </button>
      </div>

      {rejecting && (
        <div className="flex gap-2">
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Lý do từ chối (tuỳ chọn)"
            className="flex-1 rounded-lg border border-[hsl(var(--border))] bg-slate-50 px-3 py-2 text-sm outline-none focus:border-rose-300"
          />
          <button
            type="button"
            onClick={() => onReject(reason)}
            className="rounded-lg bg-rose-600 px-3 py-2 text-sm font-medium text-white hover:bg-rose-700"
          >
            Xác nhận
          </button>
        </div>
      )}
    </div>
  );
}
