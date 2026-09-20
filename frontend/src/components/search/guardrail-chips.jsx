"use client";

/**
 * Dải chip hiện KẾT QUẢ KIỂM DUYỆT.
 *
 * Đây không phải trang trí. Nó là thứ biến câu "hệ thống có bộ kiểm duyệt"
 * thành một thứ chuyên viên NHÌN THẤY trước khi bấm Duyệt — và là thứ đáng
 * quay vào video demo: mỗi câu SQL hiện lên kèm danh sách các luật nó đã qua.
 */

const LAYER_LABEL = {
  L1: "Lớp 1 · phiếu truy vấn",
  L2: "Lớp 2 · cây cú pháp SQL",
  L3: "Lớp 3 · chỉ số liệu tổng hợp"
};

const LAYER_NOTE = {
  L1: "Kiểm phiếu TRƯỚC khi dịch ra SQL: cột có thật không, phép tính có hợp lệ với kiểu cột không, có gom nhóm theo cột văn bản không.",
  L2: "Phân tích câu SQL thành cây cú pháp rồi kiểm: đúng một câu lệnh, là lệnh đọc, bảng được phép, hàm được phép, có giới hạn thời gian.",
  L3: "Chứng minh câu lệnh CHỈ trả về số liệu tổng hợp, không có đường nào trả về một dòng log."
};

export function GuardrailChips({ guardrail }) {
  if (!guardrail?.checks?.length) return null;

  const checks = guardrail.checks;
  const byLayer = checks.reduce((acc, c) => {
    (acc[c.layer] ??= []).push(c);
    return acc;
  }, {});
  const failed = checks.filter((c) => c.verdict !== "pass");

  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-2 text-xs">
        <span
          className={
            "rounded-md px-2 py-1 font-semibold " +
            (guardrail.passed
              ? "bg-emerald-50 text-emerald-700"
              : "bg-rose-500/15 text-rose-700")
          }
        >
          {guardrail.passed
            ? `Kiểm duyệt: ĐẠT ${checks.length}/${checks.length}`
            : `Kiểm duyệt: BỊ CHẶN (${failed.length} lỗi)`}
        </span>
        {/* Tài khoản CSDL là lớp thứ tư — nó không sinh ra "check" nào vì nó
            chặn ở tầng dưới hẳn, nên nêu riêng để người xem không tưởng hệ
            thống chỉ có ba lớp. */}
        <span className="text-slate-500">
          Lớp 4 · quyền tài khoản ClickHouse luôn có hiệu lực
        </span>
      </div>

      {Object.entries(byLayer).map(([layer, items]) => (
        <div key={layer} className="space-y-1">
          <div
            className="text-[11px] font-medium text-slate-500"
            title={LAYER_NOTE[layer]}
          >
            {LAYER_LABEL[layer] ?? layer}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {items.map((c, i) => (
              <span
                key={`${layer}-${i}`}
                className={
                  "rounded px-2 py-0.5 text-[11px] " +
                  (c.verdict === "pass"
                    ? "bg-slate-100 text-slate-700"
                    : "bg-rose-50 text-rose-700 font-medium")
                }
              >
                {c.verdict === "pass" ? "✓" : "✕"} {c.rule}
              </span>
            ))}
          </div>
        </div>
      ))}

      {guardrail.violations?.length > 0 && (
        <ul className="space-y-1 rounded-lg bg-rose-50 p-2.5 text-[11px] text-rose-700">
          {guardrail.violations.map((v, i) => (
            <li key={i}>• {v}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
