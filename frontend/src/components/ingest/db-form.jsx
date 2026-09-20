"use client";

import { useState } from "react";

/**
 * Nối tới cơ sở dữ liệu có sẵn của khách hàng.
 *
 * ## Vì sao KÉO VỀ chứ không truy vấn thẳng
 *
 * ClickHouse có hàm bảng `postgresql()`, `mysql()`, `url()` đọc được CSDL
 * ngoài ngay trong một câu SELECT. Nhưng **chính những hàm đó đã bị bộ kiểm
 * duyệt lớp 2 cấm**, vì chúng là đường gọi ra mạng ngoài từ bên trong một câu
 * truy vấn. Mở lại cho tiện là tự phá rào của mình.
 *
 * Và sâu hơn: toàn bộ luận điểm an toàn dựa vào **danh mục cột** — cột nào
 * gom nhóm được, cột nào chỉ lọc được. Truy vấn thẳng sang một CSDL lạ thì
 * không có danh mục, nên không cưỡng chế được luật "chỉ trả về số liệu tổng
 * hợp".
 *
 * Kéo về rồi ánh xạ thì dữ liệu của khách đi qua đúng cùng một đường với mọi
 * nguồn khác: cùng bộ cột chung, cùng phép kiểm chất lượng, cùng bảng đếm sẵn.
 */

const LOAI = [
  { v: "postgresql", t: "PostgreSQL",
    vd: "postgresql://nguoidung:matkhau@may-chu:5432/ten_csdl" },
  { v: "clickhouse", t: "ClickHouse",
    vd: "clickhouse://nguoidung:matkhau@may-chu:8123/ten_csdl" }
];

export function DbForm({ onPreview, dangChay, loi }) {
  const [kind, setKind] = useState("postgresql");
  const [dsn, setDsn] = useState("");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(500);
  const [sourceKey, setSourceKey] = useState("");

  const mau = LOAI.find((x) => x.v === kind);

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap gap-2">
        {LOAI.map((x) => (
          <button
            key={x.v}
            type="button"
            onClick={() => setKind(x.v)}
            className={
              "rounded-lg px-3 py-1.5 text-[12px] transition " +
              (kind === x.v
                ? "bg-teal-50 font-medium text-teal-700 ring-1 ring-teal-300"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200")
            }
          >
            {x.t}
          </button>
        ))}
        <span className="self-center text-[11px] text-slate-500">
          Loại khác cần thêm một thư viện kết nối — phần ánh xạ không đổi.
        </span>
      </div>

      <label className="block">
        <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
          Chuỗi kết nối
        </span>
        <input
          value={dsn}
          onChange={(e) => setDsn(e.target.value)}
          placeholder={mau?.vd}
          className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 font-mono text-[12px] outline-none focus:border-teal-500"
        />
      </label>

      <label className="block">
        <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
          Câu truy vấn
        </span>
        <textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          spellCheck={false}
          rows={5}
          placeholder={"SELECT ts, username, src_ip, action, result\nFROM auth_events\nWHERE ts > now() - interval '7 days'"}
          className="mt-1.5 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-[12px] outline-none focus:border-teal-500"
        />
        <span className="mt-1 block text-[11px] text-slate-500">
          Chỉ nhận <strong>một</strong> câu <code>SELECT</code> hoặc{" "}
          <code>WITH</code>. Đây là phép lịch sự với CSDL của bạn, không phải
          hàng rào của hệ thống — bạn vốn có toàn quyền trên CSDL của mình, chặn
          ở đây để một lỗi gõ nhầm không xoá mất dữ liệu.
        </span>
      </label>

      <div className="flex flex-wrap items-end gap-3">
        <label className="block">
          <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
            Mã nguồn
          </span>
          <input
            value={sourceKey}
            onChange={(e) => setSourceKey(e.target.value.toLowerCase())}
            placeholder="vd: auth_db"
            className="mt-1.5 w-44 rounded-lg border border-slate-200 px-3 py-2 text-[13px] outline-none focus:border-teal-500"
          />
        </label>
        <label className="block">
          <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
            Số dòng kéo về
          </span>
          <input
            type="number"
            value={limit}
            min={1}
            max={200000}
            onChange={(e) => setLimit(Number(e.target.value))}
            className="mt-1.5 w-32 rounded-lg border border-slate-200 px-3 py-2 text-[13px] outline-none focus:border-teal-500"
          />
        </label>
        <button
          type="button"
          disabled={!dsn.trim() || !query.trim() || dangChay}
          onClick={() =>
            onPreview({
              kind, dsn, query, limit,
              source_key: sourceKey || "nguon_csdl"
            })
          }
          className="rounded-lg bg-teal-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-teal-700 disabled:opacity-40"
        >
          {dangChay ? "Đang kéo dữ liệu…" : "Kéo về & phân tích"}
        </button>
      </div>

      {loi && (
        <p className="rounded-lg bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
          {loi}
        </p>
      )}

      <p className="rounded-lg bg-slate-50 px-3 py-2 text-[11px] leading-relaxed text-slate-600">
        Hệ thống <strong>kéo dữ liệu về rồi mới ánh xạ</strong>, không truy vấn
        thẳng sang CSDL của bạn mỗi lần có người hỏi. Nhờ vậy dữ liệu đi qua
        đúng cùng một đường với mọi nguồn khác — cùng bộ cột chung, cùng phép
        kiểm chất lượng, cùng bốn lớp kiểm duyệt.
      </p>
    </div>
  );
}
