"use client";

/**
 * Bảng kết quả — CHỈ số liệu tổng hợp.
 *
 * Mỗi dòng bấm được để đào sâu. Đó là đường duy nhất từ số liệu sang log thô,
 * và nó đi qua một endpoint KHÁC, chạy bằng một TÀI KHOẢN KHÁC.
 */
export function ResultTable({ result, onDrilldown }) {
  if (!result?.columns?.length) return null;
  const { columns, rows, row_count, elapsed_ms, aggregate_only_verified } = result;

  if (!rows?.length) {
    return (
      <div className="rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4 text-sm text-slate-500">
        Truy vấn chạy xong nhưng không có dòng nào khớp. Thử nới khoảng thời
        gian hoặc bỏ bớt điều kiện lọc.
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[hsl(var(--border))] px-4 py-2.5">
        <span className="text-xs text-slate-500">
          {row_count} dòng
          {elapsed_ms != null && (
            <span className="text-slate-500"> · {elapsed_ms}ms</span>
          )}
        </span>
        {/* Cờ này do bộ kiểm duyệt lớp 3 đặt, không phải do giao diện tự nhận.
            Hiện nó ra để người xem thấy ranh giới là có thật. */}
        {aggregate_only_verified && (
          <span
            className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] text-emerald-700"
            title="Bộ kiểm duyệt lớp 3 đã chứng minh câu lệnh này chỉ trả về số liệu tổng hợp trước khi nó được chạy."
          >
            đã chứng minh: chỉ số liệu tổng hợp
          </span>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-slate-500">
            <tr className="border-b border-[hsl(var(--border))]">
              {columns.map((c) => (
                <th key={c} className="px-4 py-2 text-left font-medium">
                  {c}
                </th>
              ))}
              {onDrilldown && <th className="px-4 py-2" />}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr
                key={i}
                className="border-b border-[hsl(var(--border))]/40 hover:bg-[hsl(var(--card-hover))]"
              >
                {row.map((cell, j) => (
                  <td
                    key={j}
                    className={
                      "px-4 py-1.5 " +
                      (typeof cell === "number"
                        ? "text-right font-mono text-teal-700"
                        : "font-mono text-slate-700")
                    }
                  >
                    {Array.isArray(cell) ? cell.join(", ") : String(cell)}
                  </td>
                ))}
                {onDrilldown && (
                  <td className="px-4 py-1.5 text-right">
                    <button
                      type="button"
                      onClick={() =>
                        onDrilldown(
                          Object.fromEntries(columns.map((c, k) => [c, row[k]]))
                        )
                      }
                      className="text-[11px] text-teal-600 hover:text-teal-700"
                    >
                      Đào sâu →
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
