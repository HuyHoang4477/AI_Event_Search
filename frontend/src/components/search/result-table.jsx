"use client";

/**
 * Bảng kết quả — CHỈ số liệu tổng hợp.
 *
 * Mỗi dòng bấm được để đào sâu. Đó là đường duy nhất từ số liệu sang log thô,
 * và nó đi qua một endpoint KHÁC, chạy bằng một TÀI KHOẢN KHÁC.
 */

/** Cột số = mọi ô có giá trị đều là số. Căn phải CẢ tiêu đề lẫn ô.
 *  ĐÃ VẤP: trước đây chỉ ô số căn phải còn tiêu đề luôn căn trái, nên "1542"
 *  nằm lơ lửng giữa hai tiêu đề cột và đọc nhầm sang cột bên cạnh. */
function numericColumns(columns, rows) {
  return columns.map((_, j) => {
    let seen = false;
    for (const r of rows) {
      const v = r[j];
      if (v === null || v === undefined || v === "") continue;
      if (typeof v !== "number") return false;
      seen = true;
    }
    return seen;
  });
}

// Cổng, mã sự kiện, PID... là NHÃN chứ không phải số đếm: "8080" mà in thành
// "8.080" là sai nghĩa.
const IDENT = /(port|code|_id$|^id$|pid|year|nam$)/i;

function fmt(cell, col) {
  if (cell === null || cell === undefined || cell === "") return "—";
  if (Array.isArray(cell)) return cell.join(", ");
  if (typeof cell === "number" && !IDENT.test(col)) return cell.toLocaleString("vi-VN");
  return String(cell);
}

export function ResultTable({ result, onDrilldown }) {
  if (!result?.columns?.length) return null;
  const { columns, rows, row_count, elapsed_ms, aggregate_only_verified } = result;

  if (!rows?.length) {
    return (
      <div className="rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-5 text-sm text-slate-500">
        Truy vấn chạy xong nhưng không có dòng nào khớp. Thử nới khoảng thời
        gian hoặc bỏ bớt điều kiện lọc.
      </div>
    );
  }

  const isNum = numericColumns(columns, rows);

  return (
    <div className="overflow-hidden rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[hsl(var(--border))] px-5 py-3">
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
            className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] text-slate-600"
            title="Bộ kiểm duyệt lớp 3 đã chứng minh câu lệnh này chỉ trả về số liệu tổng hợp trước khi nó được chạy."
          >
            <span aria-hidden="true" className="text-teal-600">✓</span>
            đã chứng minh: chỉ số liệu tổng hợp
          </span>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-[13px] tabular-nums">
          <thead className="bg-slate-50 text-slate-500">
            <tr className="border-b border-[hsl(var(--border))]">
              {columns.map((c, j) => (
                <th
                  key={c}
                  scope="col"
                  className={
                    "whitespace-nowrap px-4 py-2 font-medium " +
                    (isNum[j] ? "text-right" : "text-left")
                  }
                >
                  {c}
                </th>
              ))}
              {onDrilldown && (
                <th scope="col" className="w-px px-4 py-2">
                  <span className="sr-only">Đào sâu</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr
                key={i}
                className="border-b border-[hsl(var(--border))]/40 last:border-0 hover:bg-[hsl(var(--card-hover))]"
              >
                {row.map((cell, j) => (
                  <td
                    key={j}
                    className={
                      "px-4 py-2 font-mono " +
                      (isNum[j] ? "text-right font-medium text-slate-950" : "text-left text-slate-700")
                    }
                  >
                    {fmt(cell, columns[j])}
                  </td>
                ))}
                {onDrilldown && (
                  <td className="w-px whitespace-nowrap px-4 py-1.5 text-right">
                    <button
                      type="button"
                      onClick={() =>
                        onDrilldown(
                          Object.fromEntries(columns.map((c, k) => [c, row[k]]))
                        )
                      }
                      className="text-xs text-teal-700 hover:underline"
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
