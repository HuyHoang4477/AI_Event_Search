"use client";

/**
 * Bóc thêm trường từ trường (bước `derive`) + log nhiều dòng — trên giao diện.
 *
 * Trước đây chỉ sửa được trong ô YAML ở bước 3, nên người dùng không thấy
 * trường mới sinh ra để ánh xạ. Nay: thêm bước -> "Áp dụng" -> máy chủ chạy
 * CHÍNH bộ máy nạp trên mẫu (/api/mapping/preview-fields) -> bảng ánh xạ bên
 * dưới hiện ngay các trường mới.
 *
 * Mỗi bước ở đây ứng đúng một mục `derive:` trong YAML (xem toApiSteps).
 */

const PHEP = [
  ["kv", "Tách khoá=giá trị", "SHA1=..,MD5=.. hoặc user=bob src=1.2.3.4"],
  ["regex", "Regex có nhóm tên", "user=(?P<user>\\S+)"],
  ["json", "Giải mã chuỗi JSON", "trường chứa {\"a\": 1}"],
  ["unprefix", "Bỏ tiền tố tên trường", "winlog.event_data.X -> X"]
];

export function blankStep(from = "") {
  return { from, op: "kv", pair_sep: "", kv_sep: "", regex: "", prefix: "", when: "" };
}

/** Bước trên giao diện -> đúng cú pháp `derive:` của YAML. */
export function toApiSteps(steps) {
  return (steps ?? [])
    .filter((s) => s.from)
    .map((s) => {
      // unprefix cần TIỀN TỐ: chọn "winlog.event_data.User" -> "winlog.event_data."
      const from = s.op === "unprefix" && !s.from.endsWith(".")
        ? s.from.slice(0, s.from.lastIndexOf(".") + 1) || s.from
        : s.from;
      const out = { from };
      if (s.op === "kv") {
        const kv = {};
        if (s.pair_sep) kv.pair_sep = s.pair_sep;
        if (s.kv_sep) kv.kv_sep = s.kv_sep;
        out.kv = kv;
      } else if (s.op === "regex") out.regex = s.regex;
      else if (s.op === "json") out.json = true;
      else if (s.op === "unprefix") out.unprefix = true;
      if (s.prefix) out.prefix = s.prefix;
      if (s.when?.trim()) out.when = s.when.trim();
      return out;
    });
}

const o = "rounded border border-slate-200 bg-white px-2 py-1 text-[11px] outline-none focus:border-teal-500";

export function DeriveEditor({
  fieldNames, steps, onChange, isText, multiline, onMultiline,
  onApply, applying, error, dirty
}) {
  function dat(i, thayDoi) {
    onChange(steps.map((s, j) => (j === i ? { ...s, ...thayDoi } : s)));
  }

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 text-[12px]">
      <div>
        <p className="font-medium text-slate-800">Bóc thêm trường (nâng cao)</p>
        <p className="text-[11px] text-slate-500">
          Trích trường mới từ một trường đã có — ví dụ tách SHA256 khỏi
          <code className="mx-1">Hashes</code>, lấy <code>user</code> trong câu thông điệp.
          Bấm "Áp dụng" để thấy trường mới trong bảng ánh xạ bên dưới.
        </p>
      </div>

      {isText && (
        <label className="flex flex-col gap-1">
          <span className="text-[11px] font-medium text-slate-600">
            Log nhiều dòng — regex nhận ra DÒNG MỞ ĐẦU một sự kiện
          </span>
          <input
            value={multiline ?? ""}
            onChange={(e) => onMultiline(e.target.value || null)}
            placeholder="để trống nếu mỗi dòng là một sự kiện · vd ^\d{4}-\d{2}-\d{2}"
            className={`${o} font-mono`}
          />
          <span className="text-[10.5px] text-slate-500">
            Dòng không khớp được nối vào sự kiện trước (stack trace Java, thông điệp nhiều dòng).
          </span>
        </label>
      )}

      <div className="space-y-2">
        {steps.map((s, i) => (
          <div key={i} className="space-y-1.5 rounded-lg bg-slate-50 p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="w-5 text-[11px] text-slate-400">{i + 1}.</span>
              <select value={s.from} onChange={(e) => dat(i, { from: e.target.value })}
                      className={`${o} max-w-[220px]`}>
                <option value="">— trường nguồn —</option>
                {fieldNames.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
              <select value={s.op} onChange={(e) => dat(i, { op: e.target.value })} className={o}>
                {PHEP.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
              </select>
              <button type="button" onClick={() => onChange(steps.filter((_, j) => j !== i))}
                      className="ml-auto rounded px-2 py-0.5 text-[11px] text-rose-600 hover:bg-rose-50">
                xoá
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 pl-6">
              {s.op === "kv" && (
                <>
                  <input value={s.pair_sep} onChange={(e) => dat(i, { pair_sep: e.target.value })}
                         placeholder="tách cặp bằng (trống = khoảng trắng)" className={`${o} w-56`} />
                  <input value={s.kv_sep} onChange={(e) => dat(i, { kv_sep: e.target.value })}
                         placeholder="khoá/giá trị (=)" className={`${o} w-28`} />
                </>
              )}
              {s.op === "regex" && (
                <input value={s.regex} onChange={(e) => dat(i, { regex: e.target.value })}
                       placeholder="user=(?P<user>\S+)" className={`${o} min-w-[280px] flex-1 font-mono`} />
              )}
              {s.op !== "unprefix" && (
                <input value={s.prefix} onChange={(e) => dat(i, { prefix: e.target.value })}
                       placeholder="tiền tố tên trường mới (tuỳ chọn)" className={`${o} w-52`} />
              )}
              <input value={s.when} onChange={(e) => dat(i, { when: e.target.value })}
                     placeholder="chỉ khi (tuỳ chọn): EventID == 4688" className={`${o} w-56 font-mono`} />
            </div>
            <p className="pl-6 text-[10.5px] text-slate-500">
              {PHEP.find(([v]) => v === s.op)?.[2]}
              {s.op === "unprefix" && " — chọn trường có tiền tố, phần trước dấu chấm cuối là tiền tố"}
            </p>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => onChange([...steps, blankStep()])}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-[12px] text-slate-700 hover:border-slate-300">
          + Thêm bước
        </button>
        <button type="button" onClick={onApply} disabled={applying}
                className="rounded-lg bg-teal-600 px-3 py-1.5 text-[12px] font-medium text-white hover:bg-teal-700 disabled:opacity-50">
          {applying ? "Đang chạy trên mẫu…" : "Áp dụng"}
        </button>
        {dirty && !applying && (
          <span className="text-[11px] text-amber-700">Có thay đổi chưa áp dụng</span>
        )}
      </div>
      {error && <p className="rounded bg-rose-50 px-2 py-1 text-[11px] text-rose-700">{error}</p>}
    </div>
  );
}
