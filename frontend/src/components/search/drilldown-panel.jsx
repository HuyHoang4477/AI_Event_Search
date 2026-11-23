"use client";

/**
 * Ngăn ĐÀO SÂU — nơi duy nhất trong luồng chat hiện ra dòng log nguyên văn.
 *
 * Ba tính chất đáng nêu trong báo cáo:
 *
 *   1. TẤT ĐỊNH. Câu lệnh xem log được suy ra từ dòng được bấm bằng một hàm
 *      thuần — không gọi AI, nên không sai, không tốn tiền, trả về tức thì.
 *   2. Chạy bằng tài khoản `soc_explorer_<khách hàng>`, KHÔNG phải `soc_ai_*`.
 *   3. Kết quả KHÔNG BAO GIỜ vào ngữ cảnh hội thoại hay prompt của tác tử.
 *
 * Đây chính là ranh giới của cả đề tài: **dòng log thô tới trình duyệt của
 * chuyên viên thì được, tới mô hình ngôn ngữ thì không.** Luật "mỗi nhóm >= 5
 * dòng" cũng không áp ở đây — nó tồn tại để mô hình không dựng lại được cá
 * thể, còn chuyên viên SOC thì được phép, đó là công việc của họ.
 */
export function DrilldownPanel({ data, loading, error, onClose }) {
  if (!data && !loading && !error) return null;

  return (
    <div className="rounded-2xl border border-[hsl(var(--border))] bg-white p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h4 className="text-sm font-semibold text-teal-700">
            Log thô tạo ra con số này
          </h4>
          <p className="text-[11px] text-slate-500">
            Chạy bằng tài khoản dành cho người, không đi qua tác tử. Dữ liệu ở
            đây không vào ngữ cảnh hội thoại.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="text-xs text-slate-500 hover:text-slate-700"
        >
          Đóng
        </button>
      </div>

      {loading && <p className="text-xs text-slate-500">Đang tải…</p>}
      {error && <p className="text-xs text-rose-700">{error}</p>}

      {data && (
        <div className="space-y-3">
          <details className="text-[11px]">
            <summary className="cursor-pointer text-slate-500 hover:text-slate-700">
              Câu lệnh đã chạy
            </summary>
            <pre className="mt-1.5 overflow-x-auto rounded-lg bg-slate-50 p-2.5 font-mono text-[10.5px] text-slate-500">
              {data.sql}
            </pre>
          </details>

          <div className="text-[11px] text-slate-500">{data.row_count} dòng</div>

          <div className="max-h-[420px] space-y-1.5 overflow-y-auto">
            {data.items?.map((ev, i) => (
              <div
                key={ev.event_id ?? i}
                className="rounded-lg bg-slate-50 p-2.5 text-[11px]"
              >
                <div className="flex flex-wrap items-center gap-2 text-slate-500">
                  <span className="font-mono text-slate-700">{ev.timestamp}</span>
                  {ev.host_name && <span className="text-teal-600">{ev.host_name}</span>}
                  {ev.user_name && <span className="text-violet-700">{ev.user_name}</span>}
                  {ev.event_outcome && (
                    <span
                      className={
                        ev.event_outcome === "failure"
                          ? "text-rose-600"
                          : "text-emerald-600"
                      }
                    >
                      {ev.event_outcome}
                    </span>
                  )}
                  {ev.source_ip && (
                    <span className="font-mono text-slate-500">
                      {ev.source_ip}
                      {ev.source_port ? `:${ev.source_port}` : ""}
                    </span>
                  )}
                </div>
                {ev.message && (
                  <div className="mt-1 break-all font-mono text-slate-500">
                    {ev.message}
                  </div>
                )}
              </div>
            ))}
          </div>

          {!data.items?.length && (
            <p className="text-xs text-slate-500">
              Không có dòng log nào khớp — có thể dữ liệu đã bị xoá theo chính
              sách lưu trữ.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
