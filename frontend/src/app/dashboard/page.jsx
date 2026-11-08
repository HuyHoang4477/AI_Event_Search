"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

import { dashOverview, listSources, me } from "@/lib/api/chat";
import { docDash, luuDash } from "@/lib/dash-cache";

/**
 * Dashboard — MỌI con số đều từ truy vấn thật.
 *
 * Trang này trước đây chạy `mock-data.js`, tức hiện số bịa. Một người xem demo
 * hỏi "con số 1.247 này ở đâu ra?" là hỏng cả buổi. Nay mỗi thẻ đều truy ngược
 * được về một câu SQL trên ClickHouse.
 */

const MAU = ["#0d9488", "#7c3aed", "#db2777", "#d97706", "#059669", "#2563eb"];
const KHOANG = [
  { h: 24, nhan: "24 giờ" },
  { h: 168, nhan: "7 ngày" },
  { h: 720, nhan: "30 ngày" }
];

function Khung({ title, extra, loi, children }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {extra}
      </div>
      {loi ? (
        <p className="rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
          Khối này không tải được ({loi}). Các khối khác vẫn hiển thị bình thường.
        </p>
      ) : (
        children
      )}
    </section>
  );
}

/** ▲/▼ so với kỳ trước cùng độ dài. `xauKhiTang`: tăng là điều đáng lo (vd. đăng nhập hỏng). */
function Delta({ nay, truoc, xauKhiTang = false }) {
  if (nay == null || truoc == null) return null;
  if (truoc === 0) {
    return <span className="text-[11px] text-slate-400">chưa có số liệu kỳ trước</span>;
  }
  const pct = ((nay - truoc) / truoc) * 100;
  if (Math.abs(pct) < 0.5) {
    return <span className="text-[11px] text-slate-500">■ không đổi so với kỳ trước</span>;
  }
  const tang = pct > 0;
  const xau = tang === xauKhiTang;
  return (
    <span className={"text-[11px] " + (xau ? "text-rose-600" : "text-emerald-600")}>
      {tang ? "▲" : "▼"} {Math.abs(pct).toFixed(0)}% so với kỳ trước
    </span>
  );
}

/** Câu hỏi dựng sẵn khi bấm một thực thể. Chỉ ĐIỀN SẴN ô hỏi — người dùng vẫn gửi và duyệt như thường. */
function cauHoi(truong, ten, nhan) {
  const mo = {
    source_ip: `IP ${ten} đã làm gì trong ${nhan}?`,
    user_name: `Tài khoản ${ten} có hoạt động gì đáng chú ý trong ${nhan}?`,
    host_name: `Máy ${ten} có những sự kiện gì trong ${nhan}?`
  }[truong];
  return mo ? `/search?q=${encodeURIComponent(mo)}` : null;
}

function The({ nhan, so, phu, delta }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-[11px] uppercase tracking-wide text-slate-500">
        {nhan}
      </div>
      <div className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
        {so?.toLocaleString("vi-VN") ?? "—"}
      </div>
      {phu && <div className="mt-0.5 text-[11px] text-slate-500">{phu}</div>}
      {delta && <div className="mt-0.5">{delta}</div>}
    </div>
  );
}

function Goi({ children }) {
  return (
    <div className="glass rounded-xl px-3 py-2 text-xs">{children}</div>
  );
}

function ChuGiai({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <Goi>
      <div className="mb-1 font-semibold text-slate-900">{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey ?? p.name} className="flex justify-between gap-4">
          <span className="text-slate-500">{p.name ?? p.dataKey}</span>
          <span className="font-mono text-slate-900">{p.value}</span>
        </div>
      ))}
    </Goi>
  );
}

export default function DashboardPage() {
  const [gio, setGio] = useState(24);
  const [truong, setTruong] = useState("source_ip");

  // Người dùng hiện tại: chỉ để dựng khoá bản lưu (tenant + user), dùng chung
  // cache với app-shell nên không tốn thêm request.
  const nguoi = useQuery({ queryKey: ["current-user"], queryFn: me, retry: false });
  const khoa = nguoi.data
    ? `${nguoi.data.tenant_id}:${nguoi.data.id}:${gio}:${truong}`
    : null;
  // Bản lưu của ĐÚNG khoá này (khoảng giờ + trường top). Chỉ đọc sau khi biết
  // người dùng, nên không bao giờ hiện bản của người khác.
  const daLuu = useMemo(() => (khoa ? docDash(khoa) : null), [khoa]);

  // MỘT request cho cả trang (trước đây 6). Có bản lưu thì hiện NGAY (F5 không
  // còn trang trống), không thì giữ dữ liệu cũ khi đổi khoảng thời gian.
  const ov = useQuery({
    queryKey: ["dash-overview", gio, truong],
    queryFn: () => dashOverview(gio, truong),
    staleTime: 15000,
    placeholderData: (truoc) => daLuu ?? truoc,
    refetchOnWindowFocus: false,
    refetchInterval: 60000
  });
  // Lưu bản MỚI (không phải bản đang hiện tạm) cho lần tải lại sau.
  useEffect(() => {
    if (khoa && ov.isSuccess && !ov.isPlaceholderData && ov.data) {
      luuDash(khoa, ov.data);
    }
  }, [khoa, ov.isSuccess, ov.isPlaceholderData, ov.dataUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps
  const nguon = useQuery({
    queryKey: ["dash-sources"],
    queryFn: listSources,
    staleTime: 30000,
    refetchInterval: 60000
  });
  const err = ov.data?.errors ?? {};
  const nhanKy = gio === 24 ? "24 giờ qua" : `${gio / 24} ngày qua`;
  const trong = ov.data && ov.data.summary?.total_events === 0;
  const tong = { data: ov.data?.summary };
  const tl = { data: ov.data?.timeline };
  const loai = { data: ov.data?.by_category };
  const ketqua = { data: ov.data?.by_outcome };
  const top = { data: ov.data?.top };
  const moi = { data: ov.data?.recent };

  const loi = ov.isError;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Tổng quan</h2>
          <p className="text-xs text-slate-500">
            Số liệu thật từ ClickHouse
            {tong.data?.anchored_to && (
              <>
                {" "}· neo theo sự kiện mới nhất{" "}
                {new Date(tong.data.anchored_to).toLocaleString("vi-VN")}
              </>
            )}
          </p>
        </div>
        <div className="flex items-center gap-3">
        <div className="text-[11px] text-slate-500">
          {ov.data?.generated_at &&
            `Cập nhật ${new Date(ov.data.generated_at).toLocaleTimeString("vi-VN")}${
              ov.isPlaceholderData ? " (bản lưu, đang cập nhật…)" : ""
            }`}
          <button
            type="button"
            onClick={() => ov.refetch()}
            disabled={ov.isFetching}
            className="ml-2 rounded-md border border-slate-200 px-2 py-0.5 text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            {ov.isFetching ? "Đang tải…" : "Làm mới"}
          </button>
        </div>
        <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-[11px]">
          {KHOANG.map((k) => (
            <button
              key={k.h}
              type="button"
              onClick={() => setGio(k.h)}
              className={
                "rounded-md px-2.5 py-1 transition " +
                (gio === k.h
                  ? "bg-white font-medium text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-700")
              }
            >
              {k.nhan}
            </button>
          ))}
        </div>
        </div>
      </div>

      {loi && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          Không tải được số liệu. Kiểm tra backend và ClickHouse đang chạy.
        </div>
      )}

      {(trong || (nguon.data && nguon.data.length === 0)) && (
        <div className="rounded-xl border border-teal-200 bg-teal-50 p-4 text-sm text-teal-900">
          {nguon.data?.length === 0
            ? "Chưa có nguồn log nào. "
            : `Không có sự kiện nào trong ${nhanKy}. `}
          <Link href="/ingest" className="font-semibold underline">
            Nạp dữ liệu
          </Link>{" "}
          để bắt đầu, hoặc chọn khoảng thời gian dài hơn.
        </div>
      )}

      {err.summary && (
        <p className="rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
          Các thẻ số không tải được ({err.summary}).
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <The
          nhan="Tổng sự kiện"
          so={tong.data?.total_events}
          delta={<Delta nay={tong.data?.total_events} truoc={ov.data?.previous?.total_events} />}
        />
        <The
          nhan="Xác thực thất bại"
          so={tong.data?.failures}
          phu={`${tong.data?.successes?.toLocaleString("vi-VN") ?? 0} lần thành công`}
          delta={<Delta nay={tong.data?.failures} truoc={ov.data?.previous?.failures} xauKhiTang />}
        />
        <The
          nhan="IP nguồn khác nhau"
          so={tong.data?.distinct_ips}
          delta={<Delta nay={tong.data?.distinct_ips} truoc={ov.data?.previous?.distinct_ips} />}
        />
        <The
          nhan="Tài khoản / Máy"
          so={tong.data?.distinct_users}
          phu={`${tong.data?.distinct_hosts ?? 0} máy · ${tong.data?.distinct_sources ?? 0} nguồn log`}
        />
      </div>

      <Khung
        title="Tín hiệu MITRE ATT&CK"
        loi={err.signals}
        extra={
          <span className="text-[11px] text-slate-400">
            ngưỡng cố định, không dùng AI · {nhanKy}
          </span>
        }
      >
        <div className="grid gap-3 md:grid-cols-3">
          {(ov.data?.signals ?? []).map((sg) => (
            <div
              key={sg.technique_id}
              className={
                "rounded-lg border p-3 text-xs " +
                (sg.triggered ? "border-rose-200 bg-rose-50" : "border-slate-200 bg-slate-50")
              }
            >
              <div className="flex items-center justify-between">
                <span className="font-mono font-semibold text-slate-900">{sg.technique_id}</span>
                <span className={sg.triggered ? "font-semibold text-rose-700" : "text-slate-500"}>
                  {sg.triggered ? `${sg.count} nguồn kích hoạt` : "không phát hiện"}
                </span>
              </div>
              <div className="mt-0.5 text-slate-700">{sg.name}</div>
              <div className="text-[11px] text-slate-500">{sg.tactic}</div>
              {sg.error && <div className="mt-1 text-amber-700">Lỗi phép kiểm tra: {sg.error}</div>}
              <div className="mt-2 space-y-1">
                {sg.rows.slice(0, 3).map((r, i) => (
                  <div key={i} className="flex items-center justify-between gap-2">
                    <span className="font-mono text-slate-700">
                      {r.values.source_ip}
                      {r.values.may_dich ? ` → ${r.values.may_dich}` : ""}
                    </span>
                    {r.question && (
                      <Link
                        href={`/search?q=${encodeURIComponent(r.question)}`}
                        className="shrink-0 text-teal-700 underline"
                      >
                        điều tra
                      </Link>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Khung>

      <Khung title="Sự kiện theo thời gian" loi={err.timeline}>
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={tl.data ?? []}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
            <XAxis dataKey="ts" stroke="#94a3b8" fontSize={11} tickLine={false} />
            <YAxis stroke="#94a3b8" fontSize={11} tickLine={false} />
            <Tooltip content={<ChuGiai />} />
            <Line type="monotone" dataKey="total" name="tổng" stroke="#0d9488" strokeWidth={2} dot={false} />
            <Line type="monotone" dataKey="failure" name="thất bại" stroke="#db2777" strokeWidth={2} dot={false} />
            <Line type="monotone" dataKey="success" name="thành công" stroke="#059669" strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </Khung>

      <div className="grid gap-4 lg:grid-cols-2">
        <Khung title="Theo loại sự kiện" loi={err.by_category}>
          <ResponsiveContainer width="100%" height={220}>
            <PieChart>
              <Tooltip content={<ChuGiai />} />
              <Pie data={loai.data ?? []} dataKey="value" nameKey="name" outerRadius={80} label>
                {(loai.data ?? []).map((_, i) => (
                  <Cell key={i} fill={MAU[i % MAU.length]} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        </Khung>

        <Khung title="Theo kết quả" loi={err.by_outcome}>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={ketqua.data ?? []}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} tickLine={false} />
              <YAxis stroke="#94a3b8" fontSize={11} tickLine={false} />
              <Tooltip content={<ChuGiai />} cursor={{ fill: "#0f172a08" }} />
              <Bar dataKey="value" name="số sự kiện" fill="#0d9488" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Khung>
      </div>

      <Khung
        title="Xuất hiện nhiều nhất"
        loi={err.top}
        extra={
          <select
            value={truong}
            onChange={(e) => setTruong(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] text-slate-700 outline-none focus:border-teal-500"
          >
            <option value="source_ip">IP nguồn</option>
            <option value="user_name">Tài khoản</option>
            <option value="host_name">Máy chủ</option>
            <option value="process_name">Tiến trình</option>
            <option value="url_path">Đường dẫn URL</option>
          </select>
        }
      >
        <div className="space-y-2">
          {(top.data ?? []).map((x, i) => {
            const max = top.data?.[0]?.value || 1;
            return (
              <div key={x.name} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-2">
                    <span className="flex h-5 w-5 items-center justify-center rounded-md bg-slate-100 text-[10px] font-bold text-slate-500">
                      {i + 1}
                    </span>
                    {cauHoi(truong, x.name, nhanKy) ? (
                      <Link
                        href={cauHoi(truong, x.name, nhanKy)}
                        title="Mở màn hình hỏi đáp với câu hỏi dựng sẵn"
                        className="font-mono text-slate-700 hover:text-teal-700 hover:underline"
                      >
                        {x.name}
                      </Link>
                    ) : (
                      <span className="font-mono text-slate-700">{x.name}</span>
                    )}
                  </span>
                  <span className="tabular-nums text-slate-500">
                    {x.value.toLocaleString("vi-VN")}
                    {x.failures > 0 && (
                      <span className="ml-2 text-rose-600">
                        {x.failures} hỏng
                      </span>
                    )}
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-teal-500"
                    style={{ width: `${(x.value / max) * 100}%` }}
                  />
                </div>
              </div>
            );
          })}
          {top.data?.length === 0 && (
            <p className="text-xs text-slate-500">Không có dữ liệu.</p>
          )}
        </div>
      </Khung>

      <Khung title="Sự kiện gần nhất" loi={err.recent}>
        <div className="space-y-1.5">
          {(moi.data ?? []).map((e) => (
            <Link
              key={e.event_id}
              href={`/events/${e.event_id}`}
              className="block rounded-lg border border-slate-200 p-2.5 text-[11px] transition hover:bg-slate-50"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-slate-700">{e.timestamp}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">
                  {e.source_system}
                </span>
                {e.host_name && <span className="text-teal-700">{e.host_name}</span>}
                {e.user_name && <span className="text-violet-700">{e.user_name}</span>}
                {e.event_outcome && (
                  <span
                    className={
                      e.event_outcome === "failure"
                        ? "text-rose-600"
                        : "text-emerald-600"
                    }
                  >
                    {e.event_outcome}
                  </span>
                )}
              </div>
              {e.message && (
                <div className="mt-1 truncate font-mono text-slate-500">
                  {e.message}
                </div>
              )}
            </Link>
          ))}
          {moi.data?.length === 0 && (
            <p className="text-xs text-slate-500">Chưa có sự kiện nào.</p>
          )}
        </div>
      </Khung>

      <Khung title="Nguồn log">
        <div className="space-y-1.5">
          {(nguon.data ?? []).map((n) => (
            <div
              key={n.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-2.5 text-[11px]"
            >
              <span className="font-mono text-slate-700">{n.source_key}</span>
              <span className="text-slate-500">
                {n.event_count.toLocaleString("vi-VN")} sự kiện
                {n.latest_event_at &&
                  ` · mới nhất ${new Date(n.latest_event_at).toLocaleString("vi-VN")}`}
              </span>
            </div>
          ))}
          {nguon.data?.length === 0 && (
            <p className="text-xs text-slate-500">Chưa có nguồn nào.</p>
          )}
          {nguon.isError && (
            <p className="text-xs text-rose-700">Không tải được danh sách nguồn.</p>
          )}
        </div>
      </Khung>
    </div>
  );
}
