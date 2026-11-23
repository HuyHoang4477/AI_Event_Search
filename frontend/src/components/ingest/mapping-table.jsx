"use client";

import { useMemo, useState } from "react";

/**
 * Bảng ánh xạ hai cột — màn hình chính của việc định nghĩa quy tắc.
 *
 * Trái: trường có trong log của khách, kèm giá trị mẫu thật.
 * Phải: hộp chọn cột đích, gom theo nhóm.
 *
 * Vì sao hộp chọn chứ không kéo-thả: có 50 cột đích. Kéo-thả bắt người dùng
 * cuộn tìm và không gõ lọc được; hộp chọn thì gõ hai chữ là ra. Trên màn hình
 * nhỏ thì kéo-thả gần như không dùng được.
 *
 * Trường KHÔNG ánh xạ không mất: nó tự rơi vào `extra_fields`, vẫn truy vấn
 * được, chỉ chậm hơn cột thật. Bảng nói rõ điều đó để người dùng không thấy
 * bắt buộc phải ánh xạ hết.
 */

// Giá trị đặc biệt của hộp chọn: người dùng gõ chuỗi strptime riêng.
const TU_NHAP = "__strptime";

const DINH_DANG_GIO = [
  ["", "(không phải thời gian)"],
  ["iso8601", "ISO 8601 — 2026-03-07T03:20:11Z"],
  ["syslog_bsd", "syslog BSD — Mar  7 03:20:11"],
  ["epoch", "epoch giây — 1772000411"],
  ["epoch_ms", "epoch mili giây"],
  ["apache_clf", "Apache CLF — 07/Mar/2026:03:20:11 +0000"],
  ["auto", "Tự đoán — Cisco, FortiGate, IIS, log4j…"],
  [TU_NHAP, "Tự nhập strptime…"]
];

const TEN_GIO = new Set(DINH_DANG_GIO.map(([v]) => v).filter((v) => v && v !== TU_NHAP));

const MUI_GIO_GOI_Y = ["UTC", "+07:00", "Asia/Ho_Chi_Minh", "Asia/Singapore", "Europe/London"];

const BIEN_DOI = [
  ["lower", "chữ thường"],
  ["upper", "CHỮ HOA"],
  ["trim", "cắt khoảng trắng"],
  ["strip_domain", "bỏ tên miền (CORP\\alice → alice)"],
  ["basename", "lấy tên tệp cuối đường dẫn"],
  ["null_dash", "coi \"-\" là rỗng"],
  ["plus_to_space", "\"+\" thành dấu cách (IIS)"]
];

/** Chọn một DANH SÁCH trường có thứ tự (ghép trường, nguồn dự phòng). */
function ChonNhieuTruong({ label, help, value, options, onChange }) {
  const ds = value ?? [];
  return (
    <div className="flex items-start gap-2 text-[11px]">
      <span className="w-28 shrink-0 pt-1 text-slate-600">{label}</span>
      <div className="flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          {ds.map((x, i) => (
            <span key={x} className="inline-flex items-center gap-1 rounded bg-white px-1.5 py-0.5 font-mono text-[10.5px] ring-1 ring-slate-200">
              {i > 0 && <span className="text-slate-400">→</span>}{x}
              <button type="button" onClick={() => onChange(ds.filter((y) => y !== x))}
                      className="text-slate-400 hover:text-rose-600">×</button>
            </span>
          ))}
          <select
            value=""
            onChange={(e) => e.target.value && onChange([...ds, e.target.value])}
            className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px]"
          >
            <option value="">+ thêm trường</option>
            {options.filter((o) => !ds.includes(o)).map((o) => (
              <option key={o} value={o}>{o}</option>
            ))}
          </select>
        </div>
        <p className="text-[10px] text-slate-500">{help}</p>
      </div>
    </div>
  );
}

function ChipDoTinCay({ muc, nguon }) {
  if (!muc) return null;
  const mau = { cao: "bg-emerald-50 text-emerald-700",
                vua: "bg-amber-50 text-amber-700",
                thap: "bg-slate-100 text-slate-600" }[muc] ?? "bg-slate-100";
  return (
    <span className={`rounded px-1.5 py-0.5 text-[10px] ${mau}`}>
      {nguon === "AI" ? "AI" : "luật"} · {muc}
    </span>
  );
}

export function MappingTable({ fields, mapping, onChange, columns, deXuat }) {
  const [mo, setMo] = useState(null);       // trường đang mở phần nâng cao

  const tenCot = useMemo(() => {
    const m = {};
    for (const g of columns?.groups ?? []) {
      for (const c of g.columns) m[c.name] = c;
    }
    return m;
  }, [columns]);

  function dat(field, thayDoi) {
    onChange({ ...mapping, [field]: { ...(mapping[field] ?? {}), ...thayDoi } });
  }

  const daAnhXa = new Set(
    Object.entries(mapping)
      .filter(([, v]) => v?.target)
      .map(([, v]) => v.target)
  );

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5 text-[11px]">
        <span className="font-medium uppercase tracking-wide text-slate-500">
          Trường trong log của bạn → cột chuẩn
        </span>
        <span className="text-slate-500">
          {daAnhXa.size}/{fields.length} đã ánh xạ
        </span>
      </div>

      <div className="divide-y divide-slate-200">
        {fields.map((f) => {
          const m = mapping[f.name] ?? {};
          const dx = deXuat?.[f.name];
          const cot = tenCot[m.target];
          const laGio = m.target === "timestamp" || m.target === "event_end";

          return (
            <div key={f.name} className="px-4 py-2.5">
              <div className="flex flex-wrap items-start gap-3">
                {/* Trái: trường nguồn */}
                <div className="min-w-[180px] flex-1">
                  <div className="flex items-center gap-2">
                    <code className="font-mono text-[12px] font-medium text-slate-900">
                      {f.name}
                    </code>
                    <span className="text-[10px] text-slate-400">
                      {f.type} · {Math.round((f.fill_rate ?? 0) * 100)}% có giá trị
                    </span>
                  </div>
                  {f.samples?.length > 0 && (
                    <div className="mt-0.5 truncate font-mono text-[11px] text-slate-500">
                      {f.samples.slice(0, 3).join(" · ")}
                    </div>
                  )}
                </div>

                {/* Phải: cột đích */}
                <div className="flex min-w-[240px] flex-col gap-1">
                  <div className="flex items-center gap-1.5">
                    <select
                      value={m.target ?? ""}
                      onChange={(e) => {
                        const t = e.target.value;
                        dat(f.name, {
                          target: t || undefined,
                          // Chọn cột thời gian -> gợi ý luôn định dạng, vì
                          // thiếu `parse` là lỗi im lặng làm mất tính
                          // idempotent khi nạp lại.
                          // Định dạng đoán từ giá trị mẫu đi trước iso8601.
                          parse: t === "timestamp" || t === "event_end"
                            ? (m.parse || f.time_format || "auto") : undefined
                        });
                      }}
                      className="flex-1 rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-[12px] text-slate-800 outline-none focus:border-teal-500"
                    >
                      <option value="">— bỏ qua (vào extra_fields) —</option>
                      {(columns?.groups ?? []).map((g) => (
                        <optgroup key={g.group} label={g.group}>
                          {g.columns.map((c) => (
                            <option
                              key={c.name}
                              value={c.name}
                              disabled={daAnhXa.has(c.name) && m.target !== c.name}
                            >
                              {c.name}
                              {daAnhXa.has(c.name) && m.target !== c.name
                                ? " (đã dùng)" : ""}
                            </option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                    {m.target && (
                      <button
                        type="button"
                        onClick={() => setMo(mo === f.name ? null : f.name)}
                        className="rounded-lg border border-slate-200 px-2 py-1.5 text-[11px] text-slate-600 hover:border-slate-300"
                        title="Biến đổi, đổi giá trị, ép kiểu"
                      >
                        {mo === f.name ? "▾" : "⚙"}
                      </button>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {dx && !m.target && (
                      <button
                        type="button"
                        onClick={() =>
                          dat(f.name, {
                            target: dx.target_column,
                            parse: dx.target_column === "timestamp"
                              ? (f.time_format || "auto") : undefined
                          })
                        }
                        className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] text-teal-700 hover:bg-teal-100"
                      >
                        dùng gợi ý: {dx.target_column}
                      </button>
                    )}
                    {dx && <ChipDoTinCay muc={dx.confidence} nguon={dx.source} />}
                    {cot?.description && (
                      <span className="truncate text-[10px] text-slate-400">
                        {cot.description}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {/* Nâng cao */}
              {mo === f.name && m.target && (
                <div className="mt-2.5 space-y-2 rounded-lg bg-slate-50 p-3">
                  {laGio && (() => {
                    const tuNhap = m.parse && !TEN_GIO.has(m.parse);
                    return (
                      <>
                        <label className="flex items-center gap-2 text-[11px]">
                          <span className="w-28 shrink-0 text-slate-600">
                            Định dạng giờ
                          </span>
                          <select
                            value={tuNhap ? TU_NHAP : (m.parse ?? "")}
                            onChange={(e) => {
                              const v = e.target.value;
                              dat(f.name, {
                                parse: v === TU_NHAP ? "%Y-%m-%d %H:%M:%S" : (v || undefined)
                              });
                            }}
                            className="flex-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px]"
                          >
                            {DINH_DANG_GIO.map(([v, t]) => (
                              <option key={v} value={v}>{t}</option>
                            ))}
                          </select>
                        </label>
                        {tuNhap && (
                          <label className="flex items-start gap-2 text-[11px]">
                            <span className="w-28 shrink-0 pt-1 text-slate-600">strptime</span>
                            <div className="flex-1">
                              <input
                                value={m.parse}
                                onChange={(e) => dat(f.name, { parse: e.target.value })}
                                className="w-full rounded border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] outline-none focus:border-teal-500"
                              />
                              <p className="mt-0.5 text-[10px] text-slate-500">
                                %Y năm · %m tháng · %d ngày · %H giờ · %M phút · %S giây ·
                                %b tên tháng (Nov) · %p AM/PM · %z múi giờ (+0700)
                              </p>
                            </div>
                          </label>
                        )}
                        <label className="flex items-start gap-2 text-[11px]">
                          <span className="w-28 shrink-0 pt-1 text-slate-600">Múi giờ</span>
                          <div className="flex-1">
                            <input
                              list="mui-gio-goi-y"
                              value={m.timezone ?? ""}
                              onChange={(e) => dat(f.name, { timezone: e.target.value || undefined })}
                              placeholder="UTC"
                              className="w-full rounded border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] outline-none focus:border-teal-500"
                            />
                            <datalist id="mui-gio-goi-y">
                              {MUI_GIO_GOI_Y.map((z) => <option key={z} value={z} />)}
                            </datalist>
                            <p className="mt-0.5 text-[10px] text-slate-500">
                              Chỉ áp cho giờ KHÔNG kèm múi. Máy đặt giờ Việt Nam
                              mà để UTC thì sự kiện lệch 7 tiếng.
                            </p>
                          </div>
                        </label>
                      </>
                    );
                  })()}

                  <div className="flex items-start gap-2 text-[11px]">
                    <span className="w-28 shrink-0 pt-1 text-slate-600">
                      Biến đổi
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {BIEN_DOI.map(([v, t]) => {
                        const bat = (m.transform ?? []).includes(v);
                        return (
                          <button
                            key={v}
                            type="button"
                            onClick={() =>
                              dat(f.name, {
                                transform: bat
                                  ? (m.transform ?? []).filter((x) => x !== v)
                                  : [...(m.transform ?? []), v]
                              })
                            }
                            className={
                              "rounded px-1.5 py-0.5 text-[10px] transition " +
                              (bat
                                ? "bg-teal-100 text-teal-800"
                                : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100")
                            }
                          >
                            {t}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <ChonNhieuTruong
                    label="Ghép thêm trường"
                    help={`Nối giá trị bằng dấu cách theo thứ tự — vd ${f.name} + time cho FortiGate (date và time tách rời). Định dạng giờ áp lên chuỗi đã ghép.`}
                    value={m.concat_with}
                    options={fields.map((x) => x.name).filter((x) => x !== f.name)}
                    onChange={(v) => dat(f.name, { concat_with: v })}
                  />
                  <ChonNhieuTruong
                    label="Trống thì lấy từ"
                    help="Trường này rỗng hoặc không đọc được thì thử lần lượt các trường sau (dùng cùng biến đổi / định dạng giờ). Vd eventtime → date."
                    value={m.fallback}
                    options={fields.map((x) => x.name).filter((x) => x !== f.name)}
                    onChange={(v) => dat(f.name, { fallback: v })}
                  />

                  <label className="flex items-start gap-2 text-[11px]">
                    <span className="w-28 shrink-0 pt-1 text-slate-600">
                      Đổi giá trị
                    </span>
                    <div className="flex-1">
                      <input
                        value={m.lookupText ?? ""}
                        onChange={(e) => dat(f.name, { lookupText: e.target.value })}
                        placeholder="fail=failure, ok=success"
                        className="w-full rounded border border-slate-200 bg-white px-2 py-1 font-mono text-[11px] outline-none focus:border-teal-500"
                      />
                      <p className="mt-0.5 text-[10px] text-slate-500">
                        Giá trị trong log = giá trị chuẩn, cách nhau bằng dấu
                        phẩy. {cot?.enum_values?.length > 0 && (
                          <>Cột này nhận: {cot.enum_values.join(", ")}</>
                        )}
                      </p>
                    </div>
                  </label>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Đổi trạng thái bảng thành phần `fields` mà API build-yaml nhận. */
export function toBuildFields(mapping) {
  return Object.entries(mapping)
    .filter(([, v]) => v?.target)
    .map(([source, v]) => {
      const lookup = {};
      for (const cap of (v.lookupText ?? "").split(",")) {
        const [k, val] = cap.split("=").map((x) => x?.trim());
        if (k && val) lookup[k] = val;
      }
      return {
        source_field: source,
        target_column: v.target,
        transform: v.transform ?? [],
        parse: v.parse || null,
        timezone: v.timezone || null,
        concat_with: v.concat_with ?? [],
        fallback: v.fallback ?? [],
        lookup,
        default: Object.keys(lookup).length ? "unknown" : null
      };
    });
}
