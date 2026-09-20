"use client";

import { useState } from "react";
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

import {
  dashDistribution,
  dashRecent,
  dashSummary,
  dashTimeline,
  dashTop
} from "@/lib/api/chat";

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

function Khung({ title, extra, children }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {extra}
      </div>
      {children}
    </section>
  );
}

function The({ nhan, so, phu }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-[11px] uppercase tracking-wide text-slate-500">
        {nhan}
      </div>
      <div className="mt-1 text-2xl font-bold tabular-nums text-slate-900">
        {so?.toLocaleString("vi-VN") ?? "—"}
      </div>
      {phu && <div className="mt-0.5 text-[11px] text-slate-500">{phu}</div>}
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

  const q = (key, fn) =>
    useQuery({ queryKey: [key, gio, truong], queryFn: fn, staleTime: 15000 });

  const tong = q("dash-summary", () => dashSummary(gio));
  const tl = q("dash-timeline", () => dashTimeline(gio > 168 ? "1d" : "1h", gio));
  const loai = q("dash-cat", () => dashDistribution("event_category", gio));
  const ketqua = q("dash-outcome", () => dashDistribution("event_outcome", gio));
  const top = q("dash-top", () => dashTop(truong, 8, gio));
  const moi = q("dash-recent", () => dashRecent(8));

  const loi = [tong, tl, loai, ketqua, top, moi].find((x) => x.isError);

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

      {loi && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          Không tải được số liệu. Kiểm tra backend và ClickHouse đang chạy.
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <The nhan="Tổng sự kiện" so={tong.data?.total_events} />
        <The
          nhan="Xác thực thất bại"
          so={tong.data?.failures}
          phu={`${tong.data?.successes?.toLocaleString("vi-VN") ?? 0} lần thành công`}
        />
        <The nhan="IP nguồn khác nhau" so={tong.data?.distinct_ips} />
        <The
          nhan="Tài khoản / Máy"
          so={tong.data?.distinct_users}
          phu={`${tong.data?.distinct_hosts ?? 0} máy · ${tong.data?.distinct_sources ?? 0} nguồn log`}
        />
      </div>

      <Khung title="Sự kiện theo thời gian">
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
        <Khung title="Theo loại sự kiện">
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

        <Khung title="Theo kết quả">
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
                    <span className="font-mono text-slate-700">{x.name}</span>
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

      <Khung title="Sự kiện gần nhất">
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
    </div>
  );
}
