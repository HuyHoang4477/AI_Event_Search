"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

import { dashOverview, me, runMlScore, updateMlMode } from "@/lib/api/chat";
import { exportSummaryAndDownload } from "@/lib/api/reports";
import { isLeadOrAdmin } from "@/lib/roles";
import { docDash, luuDash } from "@/lib/dash-cache";

/**
 * Dashboard — MỌI con số đều từ truy vấn thật.
 *
 * Bố cục đọc từ trên xuống như một câu chuyện:
 *   1. Đang xem log nào (dải nguồn, bấm để lọc)
 *   2. Có gì cần chú ý (câu thường, có nút hỏi AI)
 *   3. Các con số tổng
 *   4. Dấu hiệu tấn công theo MITRE (ngưỡng nói rõ)
 *   5. Biểu đồ + danh sách chi tiết
 * Giờ hiển thị theo MÚI GIỜ CỦA TRÌNH DUYỆT (backend trả UTC có 'Z').
 */

const KHOANG = [
  { h: 24, nhan: "24 giờ" },
  { h: 168, nhan: "7 ngày" },
  { h: 720, nhan: "30 ngày" }
];

function bangkokInputValue(date) {
  return new Date(date.getTime() + 7 * 60 * 60 * 1000).toISOString().slice(0, 16);
}

function bangkokInputToIso(value) {
  return value ? new Date(`${value}:00+07:00`).toISOString() : "";
}

const LOAI = {
  authentication: "Xác thực / đăng nhập",
  web: "Truy cập web",
  network: "Mạng / tường lửa",
  "(trống)": "Khác / không phân loại"
};
const KETQUA = {
  success: "Thành công",
  failure: "Thất bại",
  "(trống)": "Không áp dụng (vd. đăng xuất)"
};
const MAU_KETQUA = { success: "#248A3D", failure: "#D70015", "(trống)": "#86868B" };
const MAU_LOAI = ["#0071E3", "#5E5CE6", "#C93400", "#248A3D", "#AF52DE", "#86868B"];

const TRUONG_TOP = [
  { v: "user_name", nhan: "Tài khoản" },
  { v: "host_name", nhan: "Máy" },
  { v: "source_ip", nhan: "IP nguồn" },
  { v: "process_name", nhan: "Tiến trình" },
  { v: "url_path", nhan: "Đường dẫn URL" }
];

const ML_TECHNIQUES = [
  {
    id: "T1046",
    viet: "Rà quét dịch vụ mạng",
    eng: "Network Service Discovery",
    defaultModel: "XGBoost · v1.0.0",
    window: "60s",
    guardrail: "conn ≥ 5"
  },
  {
    id: "T1110",
    viet: "Dò / rải mật khẩu",
    eng: "Brute Force",
    defaultModel: "XGBoost · v1.0.0",
    window: "300s",
    guardrail: "fails ≥ 3"
  },
  {
    id: "T1078",
    viet: "Tài khoản hợp lệ bị lạm dụng",
    eng: "Valid Accounts",
    defaultModel: "RandomForest · v1.0.0",
    window: "300s",
    guardrail: "success ≥ 1"
  }
];

const ML_MODES = [
  {
    id: "shadow",
    nhan: "Shadow",
    moTa: "Chỉ quan sát, ghi điểm vào bảng ML; không ảnh hưởng AI hay cảnh báo.",
    activeCls: "bg-slate-900 text-white",
    badgeCls: "border-slate-200 bg-slate-100 text-slate-700"
  },
  {
    id: "advisory",
    nhan: "Advisory",
    moTa: "Gửi tín hiệu ML bổ trợ cho Security Agent khi luật SQL tĩnh đã kích hoạt.",
    activeCls: "bg-sky-700 text-white",
    badgeCls: "border-sky-200 bg-sky-50 text-sky-800"
  },
  {
    id: "hybrid",
    nhan: "Hybrid",
    moTa: "Cho phép tín hiệu ML (đã qua guardrail) kích hoạt điều tra AI độc lập.",
    activeCls: "bg-amber-700 text-white",
    badgeCls: "border-amber-200 bg-amber-50 text-amber-800"
  }
];

function MlModeButtons({ current, disabled, busy, onSelect, size = "sm", label }) {
  if (disabled) {
    const info =
      current === "mixed"
        ? {
            nhan: "Tuỳ chỉnh",
            moTa: "Các kỹ thuật đang dùng chế độ khác nhau (xem từng thẻ bên dưới).",
            badgeCls: "border-indigo-200 bg-indigo-50 text-indigo-800"
          }
        : (ML_MODES.find((m) => m.id === current) ?? ML_MODES[0]);
    return (
      <span
        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${info.badgeCls}`}
        title={info.moTa}
      >
        {info.nhan}
      </span>
    );
  }
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5"
    >
      {ML_MODES.map((m) => {
        const active = current === m.id;
        return (
          <button
            key={m.id}
            type="button"
            disabled={busy}
            aria-pressed={active}
            title={m.moTa}
            onClick={() => !active && onSelect(m.id)}
            className={
              `rounded-md font-medium transition disabled:opacity-50 ` +
              (size === "xs" ? "px-2 py-0.5 text-[11px] " : "px-2.5 py-1 text-xs ") +
              (active ? m.activeCls : "text-slate-600 hover:bg-white hover:text-slate-900")
            }
          >
            {m.nhan}
          </button>
        );
      })}
    </div>
  );
}

const gioMay = (iso) => (iso ? new Date(iso).toLocaleString("vi-VN") : "—");

function tuongDoi(iso) {
  if (!iso) return "chưa có";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 0 || Number.isNaN(s)) return gioMay(iso);
  if (s < 90) return "vừa xong";
  if (s < 3600) return `${Math.round(s / 60)} phút trước`;
  if (s < 86400) return `${Math.round(s / 3600)} giờ trước`;
  if (s < 86400 * 14) return `${Math.round(s / 86400)} ngày trước`;
  return new Date(iso).toLocaleDateString("vi-VN");
}

function Khung({ title, extra, loi, ghiChu, children }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="break-words font-display text-[19px] font-semibold leading-tight tracking-apple-tight text-slate-950">{title}</h3>
          {ghiChu && <p className="mt-1 max-w-prose text-xs leading-relaxed text-slate-500">{ghiChu}</p>}
        </div>
        {extra && <div className="min-w-0 max-w-full">{extra}</div>}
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
  if (truoc === 0) return null;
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

function The({ nhan, so, phu, delta, ghiChu, tone }) {
  return (
    <div title={ghiChu} className="px-5 py-4">
      <div className="text-xs text-slate-500">{nhan}</div>
      <div
        className={
          "mt-1 font-display text-[32px] font-semibold leading-none tracking-apple-tight tabular-nums " +
          (tone === "bad" ? "text-rose-600" : "text-slate-950")
        }
      >
        {so?.toLocaleString("vi-VN") ?? "—"}
      </div>
      {phu && <div className="mt-0.5 text-xs text-slate-500">{phu}</div>}
      {delta && <div className="mt-0.5">{delta}</div>}
    </div>
  );
}

function ChuGiai({ active, payload, label, nhanGio }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass rounded-xl px-3 py-2 text-xs">
      <div className="mb-1 font-semibold text-slate-900">{nhanGio ? gioMay(label) : label}</div>
      {payload.map((p) => (
        <div key={p.dataKey ?? p.name} className="flex justify-between gap-4">
          <span className="text-slate-500">{p.name ?? p.dataKey}</span>
          <span className="font-mono text-slate-900">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

const tenNgan = (ten) => ten.replace(/\s*\(.*?\)\s*/g, " ").trim();

function chamTrangThai(n) {
  if (n.kind === "file") return "bg-slate-300";
  const c = n.collectors;
  if (c.offline > 0) return "bg-rose-500";
  if (c.online > 0) return "bg-emerald-500";
  return "bg-amber-500";
}

function moTaTrangThai(n) {
  if (n.kind === "file") return "nạp từ file";
  const c = n.collectors;
  if (c.offline > 0) return `${c.offline} collector im lặng`;
  if (c.online > 0) return `${c.online} collector đang gửi`;
  return "collector tạm dừng";
}

/** Chọn nguồn đang xem: một hàng chip, nguồn không có sự kiện trong khoảng thì mờ đi. */
function DaiNguon({ nguon, chon, setChon, nhanKy, tongSuKien }) {
  const chip = (key, nhan, so, cham, active, mo) => (
    <button
      key={key || "all"}
      type="button"
      onClick={() => setChon(key)}
      className={
        "flex items-center gap-2 whitespace-nowrap rounded-full border px-3 py-1 text-sm transition " +
        (active
          ? "border-slate-900 bg-slate-900 text-white"
          : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50") +
        (mo && !active ? " opacity-50" : "")
      }
    >
      {cham && <span className={"h-1.5 w-1.5 rounded-full " + cham} />}
      {nhan}
      <span className={"text-xs tabular-nums " + (active ? "text-slate-300" : "text-slate-400")}>
        {so.toLocaleString("vi-VN")}
      </span>
    </button>
  );
  const sel = nguon.find((n) => n.source_key === chon);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {chip("", "Tất cả", tongSuKien, null, chon === "", false)}
        {nguon.map((n) =>
          chip(n.source_key, tenNgan(n.name), n.window_events, chamTrangThai(n),
            chon === n.source_key, n.window_events === 0)
        )}
      </div>
      {sel && (
        <p className="text-xs text-slate-500">
          {moTaTrangThai(sel)} ·{" "}
          {sel.window_events > 0
            ? `${sel.window_hosts} máy · mới nhất ${tuongDoi(sel.last_event_at)}`
            : `không có sự kiện trong ${nhanKy} · mới nhất ${gioMay(sel.last_event_at)}`}
        </p>
      )}
    </div>
  );
}

/** "Cần chú ý": nổi bật khi có việc; chỉ một dòng mảnh khi không có gì. */
function CanChuY({ muc, tenNguon, tinHieu, nhanKy }) {
  const [mo, setMo] = useState(true);
  const dong = [];
  for (const [idx, m] of (muc ?? []).entries()) {
    if (m.kind === "failures") {
      dong.push({
        key: `f-${m.source_key}-${m.host}`,
        bad: false,
        text: (
          <>
            <b>{m.count.toLocaleString("vi-VN")} lần đăng nhập thất bại</b> trên{" "}
            <b>{m.host}</b> · {tuongDoi(m.last_at)}
          </>
        ),
        link: { href: `/search?q=${encodeURIComponent(m.question)}`, nhan: "Hỏi AI" }
      });
    } else if (m.kind === "collector_offline") {
      dong.push({
        key: `o-${m.collector}-${m.source_key ?? ""}-${idx}`,
        bad: false,
        text: (
          <>
            Collector <b>{m.collector}</b>{m.source_key ? ` (${m.source_key})` : ""} <b>im lặng</b> từ {tuongDoi(m.last_seen_at)}
          </>
        ),
        link: { href: "/collectors", nhan: "Xem collector" }
      });
    } else if (m.kind === "events_stopped" || m.kind === "parse_drop" || m.kind === "field_drop") {
      // B14 — lỗi IM LẶNG của nguồn log. events_stopped (agent sống mà hết sự
      // kiện) là dấu hiệu che dấu vết T1562 -> tô đỏ.
      const tieuDe = {
        events_stopped: "ngừng gửi sự kiện",
        parse_drop: "tỉ lệ bóc tụt",
        field_drop: `cột ${m.column ?? ""} rỗng dần`
      }[m.kind];
      dong.push({
        key: `h-${m.kind}-${m.source_key}-${m.collector ?? m.column ?? ""}`,
        bad: m.severity === "critical",
        text: (
          <>
            Nguồn <b>{m.display_name || m.source_key}</b>: <b>{tieuDe}</b> — {m.detail}
          </>
        ),
        link: m.kind === "events_stopped"
          ? { href: "/collectors", nhan: "Xem collector" }
          : { href: "/ingest", nhan: "Xem nguồn" }
      });
    } else if (m.kind === "collector_error") {
      dong.push({
        key: `e-${m.collector}-${m.source_key ?? ""}-${idx}`,
        bad: false,
        text: (
          <>
            Collector <b>{m.collector}</b>{m.source_key ? ` (${m.source_key})` : ""} báo lỗi: {m.error}
          </>
        ),
        link: { href: "/collectors", nhan: "Xem collector" }
      });
    }
  }
  for (const s of tinHieu ?? []) {
    if (!s.triggered) continue;
    const q = s.rows?.find((r) => r.question)?.question;
    dong.push({
      key: `s-${s.technique_id}`,
      bad: true,
      text: (
        <>
          Dấu hiệu <b>{s.name}</b> ({s.technique_id}) · {s.count} nguồn
        </>
      ),
      link: q ? { href: `/search?q=${encodeURIComponent(q)}`, nhan: "Điều tra" } : null
    });
  }
  if (dong.length === 0) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/60 px-4 py-2.5 text-sm text-emerald-800">
        <span>✓</span>
        Không có gì cần chú ý
      </div>
    );
  }
  const nang = dong.some((d) => d.bad);
  return (
    <section
      className={
        "rounded-2xl p-5 " +
        (nang ? "bg-rose-50" : "bg-amber-50")
      }
    >
      <div className="mb-3 flex items-center gap-2">
        <span className={"text-lg " + (nang ? "text-rose-600" : "text-amber-600")}>⚠</span>
        <h3
          className="font-display text-[19px] font-semibold tracking-apple-tight text-slate-950"
          title="Rút ra từ dữ liệu bằng quy tắc cố định, không dùng AI."
        >
          Cần chú ý
        </h3>
        <span
          className={
            "rounded-full px-2 py-0.5 text-xs font-medium " +
            (nang ? "bg-rose-100 text-rose-700" : "bg-amber-100 text-amber-800")
          }
        >
          {dong.length} việc
        </span>
        <button
          type="button"
          aria-expanded={mo}
          onClick={() => setMo((value) => !value)}
          className="ml-auto rounded-lg px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-white/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-500"
        >
          {mo ? "Thu gọn" : "Mở rộng"}
        </button>
      </div>
      {mo && <ul className="space-y-2">
        {dong.map((d) => (
          <li
            key={d.key}
            className="flex items-center justify-between gap-3 rounded-2xl bg-white px-3 py-2.5 text-sm text-slate-800"
          >
            <span>{d.text}</span>
            {d.link && (
              <Link
                href={d.link.href}
                className="shrink-0 rounded-md bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-700"
              >
                {d.link.nhan}
              </Link>
            )}
          </li>
        ))}
      </ul>}
    </section>
  );
}

/** Giải thích các kỹ thuật MITRE bằng lời thường, để người không chuyên cũng hiểu. */
const MITRE_INFO = {
  T1110: {
    viet: "Dò mật khẩu",
    tactic: "Truy cập thông tin xác thực (Credential Access)",
    la: "Kẻ tấn công thử rất nhiều mật khẩu cho tới khi vào được một tài khoản. Máy tự động có thể thử hàng trăm lần mỗi phút.",
    bienThe: [
      "Dò mật khẩu thường: thử nhiều mật khẩu trên MỘT tài khoản.",
      "Rải mật khẩu (T1110.003): thử vài mật khẩu phổ biến trên NHIỀU tài khoản để không bị khoá — thường kèm nhiều tên tài khoản không tồn tại."
    ],
    dauHieu: "Nhiều lần đăng nhập thất bại liên tiếp từ cùng một nguồn.",
    nenLam: [
      "Xem IP/tài khoản bị nhắm tới bằng nút “điều tra”.",
      "Chặn IP đó ở tường lửa nếu là từ bên ngoài.",
      "Bật khoá tài khoản sau N lần sai và xác thực nhiều lớp (MFA)."
    ],
    url: "https://attack.mitre.org/techniques/T1110/"
  },
  T1078: {
    viet: "Dùng tài khoản hợp lệ",
    tactic: "Xâm nhập ban đầu (Initial Access)",
    la: "Kẻ tấn công dùng một tài khoản thật (đã đánh cắp hoặc đoán được) để vào hệ thống, nên hoạt động trông giống người dùng bình thường — rất khó phát hiện.",
    bienThe: [],
    dauHieu:
      "Đăng nhập THÀNH CÔNG ngay sau một chuỗi thất bại từ cùng IP/máy — nghĩa là có thể đã đoán trúng mật khẩu. Đây là kết luận nghiêm trọng nhất vì nó nối hai sự kiện lại với nhau.",
    nenLam: [
      "Đổi mật khẩu tài khoản vừa đăng nhập thành công.",
      "Xem tài khoản đó đã làm gì sau khi vào.",
      "Bật xác thực nhiều lớp (MFA)."
    ],
    url: "https://attack.mitre.org/techniques/T1078/"
  },
  T1046: {
    viet: "Quét dịch vụ mạng",
    tactic: "Khám phá (Discovery)",
    la: "Kẻ tấn công “gõ cửa” hàng loạt cổng hoặc đường dẫn để biết máy nào đang mở dịch vụ gì. Thường là bước dò đường trước khi tấn công thật.",
    bienThe: [
      "Quét cổng: một IP chạm rất nhiều cổng khác nhau.",
      "Quét thư mục web: một IP thử nhiều đường dẫn, phần lớn trả lỗi 404."
    ],
    dauHieu:
      "Một nguồn chạm nhiều cổng/đường dẫn khác nhau, gói tin nhỏ, phần lớn không được phản hồi. Cần log tường lửa hoặc web (Apache, pfSense).",
    nenLam: [
      "Xem IP đó đã quét những gì bằng nút “điều tra”.",
      "Chặn IP nếu là từ bên ngoài.",
      "Đóng các cổng/dịch vụ không cần thiết."
    ],
    url: "https://attack.mitre.org/techniques/T1046/"
  }
};

/** Cửa sổ giải thích một dấu hiệu: là gì, hệ thống tìm gì, hiện đang thế nào, nên làm gì. */
function ThongTinTinHieu({ sg, nhanKy, dong }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && dong();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dong]);
  if (!sg) return null;
  const info = MITRE_INFO[sg.technique_id] ?? {};
  const chuaCo = !sg.triggered && sg.data_available === false;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
      onClick={dong}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={sg.name}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-2xl font-semibold tracking-apple-tight text-slate-950">
              {info.viet ?? sg.name}
            </h3>
            <p className="text-xs text-slate-500">
              {sg.name} · {sg.technique_id} · {info.tactic ?? sg.tactic}
            </p>
          </div>
          <button
            type="button"
            onClick={dong}
            aria-label="Đóng"
            className="rounded-md px-2 py-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            ✕
          </button>
        </div>

        <div className="mt-4 space-y-4 text-sm text-slate-700">
          {info.la && (
            <section>
              <h4 className="mb-1 text-xs font-semibold text-slate-400">Là gì</h4>
              <p>{info.la}</p>
              {info.bienThe?.length > 0 && (
                <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-600">
                  {info.bienThe.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <section>
            <h4 className="mb-1 text-xs font-semibold text-slate-400">Hệ thống tìm gì</h4>
            {info.dauHieu && <p>{info.dauHieu}</p>}
            <p className="mt-1 text-slate-500">Ngưỡng cảnh báo hiện tại: {sg.rule}.</p>
          </section>

          <section>
            <h4 className="mb-1 text-xs font-semibold text-slate-400">
              Hiện tại ({nhanKy})
            </h4>
            {sg.triggered ? (
              <div className="rounded-lg bg-rose-50 p-3">
                <p className="font-medium text-rose-700">
                  Phát hiện từ {sg.count} nguồn vượt ngưỡng.
                </p>
                <ul className="mt-2 space-y-1">
                  {sg.rows.slice(0, 3).map((r, i) => (
                    <li key={i} className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-mono text-slate-700">
                        {r.values.source_ip}
                        {r.values.may_dich ? ` → ${r.values.may_dich}` : ""}
                      </span>
                      {r.question && (
                        <Link
                          href={`/search?q=${encodeURIComponent(r.question)}`}
                          className="rounded-md bg-slate-900 px-2 py-0.5 text-white"
                        >
                          Điều tra
                        </Link>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ) : chuaCo ? (
              <p className="rounded-lg bg-amber-50 p-3 text-amber-800">
                Chưa có log phù hợp trong khoảng này nên chưa thể kết luận là an toàn.
              </p>
            ) : (
              <p className="rounded-2xl bg-slate-50 p-3 text-slate-600">
                Không có nguồn nào vượt ngưỡng. Hệ thống vẫn kiểm tra liên tục khi có dữ liệu mới.
              </p>
            )}
          </section>

          {info.nenLam && (
            <section>
              <h4 className="mb-1 text-xs font-semibold text-slate-400">Nên làm gì khi thấy cảnh báo</h4>
              <ul className="list-disc space-y-1 pl-5 text-slate-600">
                {info.nenLam.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
            </section>
          )}
        </div>

        {info.url && (
          <a
            href={info.url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-5 inline-block text-xs text-teal-700 underline"
          >
            Xem định nghĩa đầy đủ trên MITRE ATT&amp;CK ↗
          </a>
        )}
      </div>
    </div>
  );
}


export default function DashboardPage() {
  const [gio, setGio] = useState(24);
  const [mlFrom, setMlFrom] = useState(() => bangkokInputValue(new Date(Date.now() - 24 * 60 * 60 * 1000)));
  const [mlTo, setMlTo] = useState(() => bangkokInputValue(new Date()));
  const [truong, setTruong] = useState("user_name");
  const [nguonChon, setNguonChon] = useState("");
  const [anHeThong, setAnHeThong] = useState(true);
  const [moTinHieu, setMoTinHieu] = useState(null);   // technique_id đang xem chi tiết
  const [xuatPdf, setXuatPdf] = useState(false);
  const [mlBusy, setMlBusy] = useState(null);        // "ALL" | "T1046" | "T1110" | "T1078" | "SCORE"
  const [mlThongBao, setMlThongBao] = useState(null); // { ok: bool, text: string }

  async function taiBaoCaoTongQuan() {
    setXuatPdf(true);
    try {
      await exportSummaryAndDownload({
        hours: gio,
        source: nguonChon,
        hideSystem: anHeThong,
        format: "pdf",
      });
    } finally {
      setXuatPdf(false);
    }
  }

  // Người dùng hiện tại: chỉ để dựng khoá bản lưu (tenant + user), dùng chung
  // cache với app-shell nên không tốn thêm request.
  const nguoi = useQuery({ queryKey: ["current-user"], queryFn: me, retry: false });
  const khoa = nguoi.data
    ? `${nguoi.data.tenant_id}:${nguoi.data.id}:${gio}:${truong}:${nguonChon}:${anHeThong ? 1 : 0}`
    : null;
  // Bản lưu của ĐÚNG khoá này. Chỉ đọc sau khi biết người dùng, nên không bao giờ hiện bản của người khác.
  const daLuu = useMemo(() => (khoa ? docDash(khoa) : null), [khoa]);

  // MỘT request cho cả trang. Có bản lưu thì hiện NGAY (F5 không còn trang trống).
  const ov = useQuery({
    queryKey: ["dash-overview", gio, truong, nguonChon, anHeThong, mlFrom, mlTo],
    queryFn: () => dashOverview(gio, truong, nguonChon, anHeThong,
      bangkokInputToIso(mlFrom), bangkokInputToIso(mlTo)),
    staleTime: 15000,
    placeholderData: (truoc) => daLuu ?? truoc,
    refetchOnWindowFocus: false,
    refetchInterval: 60000
  });
  useEffect(() => {
    if (khoa && ov.isSuccess && !ov.isPlaceholderData && ov.data) {
      luuDash(khoa, ov.data);
    }
  }, [khoa, ov.isSuccess, ov.isPlaceholderData, ov.dataUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps

  const d = ov.data;
  const err = d?.errors ?? {};
  const canManageMl = isLeadOrAdmin(nguoi.data?.role);
  const mlData = d?.ml_shadow ?? null;
  const mlEnabled = Boolean(mlData?.enabled);
  const mlModes = mlData?.modes ?? { T1046: "shadow", T1110: "shadow", T1078: "shadow" };
  const mlOverallMode = mlData?.mode ?? "shadow";
  const mlByTech = useMemo(() => {
    const map = {};
    for (const item of mlData?.items ?? []) {
      if (item.technique_id) map[item.technique_id] = item;
    }
    return map;
  }, [mlData?.items]);
  const mlTopAlerts = mlData?.top_alerts ?? {};

  async function doiCheDoMl(techniqueId, mode) {
    setMlBusy(techniqueId);
    setMlThongBao(null);
    try {
      await updateMlMode(techniqueId, mode);
      const ten = techniqueId === "ALL" ? "cả 3 kỹ thuật" : techniqueId;
      const nhanMode = ML_MODES.find((m) => m.id === mode)?.nhan ?? mode;
      setMlThongBao({
        ok: true,
        text: `Đã chuyển ${ten} sang chế độ ${nhanMode}. Có hiệu lực ngay với Security Agent.`
      });
      await ov.refetch();
    } catch (e) {
      setMlThongBao({
        ok: false,
        text: e?.response?.data?.detail ?? e?.message ?? "Không đổi được chế độ ML."
      });
    } finally {
      setMlBusy(null);
    }
  }

  async function chamDiemMl() {
    setMlBusy("SCORE");
    setMlThongBao(null);
    const gioCham = Math.min(gio, 168);
    try {
      const res = await runMlScore({ hours: gioCham, sourceSystem: nguonChon || null });
      const win = Number(res?.total_windows_scored ?? 0).toLocaleString("vi-VN");
      const alt = Number(res?.total_would_alert ?? 0).toLocaleString("vi-VN");
      const blk = Number(res?.total_guardrail_blocked ?? 0).toLocaleString("vi-VN");
      setMlThongBao({
        ok: true,
        text: `Đã chấm ${win} cửa sổ (${gioCham}h gần nhất): ${alt} cảnh báo sau guardrail` +
          (res?.total_guardrail_blocked ? `, ${blk} bị guardrail chặn.` : ".")
      });
      await ov.refetch();
    } catch (e) {
      setMlThongBao({
        ok: false,
        text: e?.response?.data?.detail ?? e?.message ?? "Không chấm điểm ML được."
      });
    } finally {
      setMlBusy(null);
    }
  }
  const nguon = d?.sources ?? [];
  const tenNguon = useMemo(
    () => Object.fromEntries(nguon.map((n) => [n.source_key, n.name])),
    [nguon]
  );
  const nhanKy = gio === 24 ? "24 giờ qua" : `${gio / 24} ngày qua`;
  const tong = d?.summary;
  const trong = d && tong?.total_events === 0;
  const dangXem = nguonChon ? (tenNguon[nguonChon] ?? nguonChon) : "Tất cả nguồn";
  const tongTatCa = nguon.reduce((a, n) => a + n.window_events, 0);

  // Biểu đồ thời gian: tách "khác" (vd. đăng xuất) để cột cộng lại đúng tổng.
  const tl = useMemo(
    () =>
      (d?.timeline ?? []).map((x) => ({
        ...x,
        other: Math.max(0, x.total - x.success - x.failure)
      })),
    [d?.timeline]
  );
  const tickGio = (iso) => {
    const t = new Date(iso);
    return gio <= 24
      ? t.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
      : t.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" });
  };
  const loai = (d?.by_category ?? []).map((x) => ({ ...x, nhan: LOAI[x.name] ?? x.name }));
  const ketqua = (d?.by_outcome ?? []).map((x) => ({
    ...x,
    nhan: KETQUA[x.name] ?? x.name
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 whitespace-nowrap">
        <div className="flex items-center gap-4">
          <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
            {KHOANG.map((k) => (
              <button
                key={k.h}
                type="button"
                onClick={() => setGio(k.h)}
                className={
                  "rounded-md px-3 py-1 transition " +
                  (gio === k.h
                    ? "bg-white font-medium text-slate-900"
                    : "text-slate-500 hover:text-slate-700")
                }
              >
                {k.nhan}
              </button>
            ))}
          </div>
          <label
            className="flex cursor-pointer items-center gap-1.5 text-sm text-slate-600"
            title={
              "Ẩn tài khoản do hệ điều hành tự dùng (SYSTEM, DWM-*, UMFD-*, tên kết thúc bằng $)." +
              (anHeThong && d?.hidden_system > 0
                ? ` Đang ẩn ${d.hidden_system.toLocaleString("vi-VN")} sự kiện.`
                : "")
            }
          >
            <input
              type="checkbox"
              checked={anHeThong}
              onChange={(e) => setAnHeThong(e.target.checked)}
              className="h-4 w-4 accent-teal-600"
            />
            Ẩn tài khoản hệ thống
          </label>
        </div>
        <div
          className="flex items-center gap-2 text-xs text-slate-400"
          title="Khoảng thời gian được tính lùi từ sự kiện mới nhất, không phải từ giờ hiện tại."
        >
          {tong?.anchored_to && <span>Dữ liệu tới {gioMay(tong.anchored_to)}</span>}
          <button
            type="button"
            onClick={taiBaoCaoTongQuan}
            disabled={xuatPdf}
            className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 font-medium text-teal-800 hover:bg-teal-100 disabled:opacity-50"
          >
            {xuatPdf ? "Đang xuất…" : "Xuất PDF"}
          </button>
          <button
            type="button"
            onClick={() => ov.refetch()}
            disabled={ov.isFetching}
            className="border border-slate-200 px-2 py-0.5 text-slate-600 hover:bg-slate-50 disabled:opacity-50 rounded-full"
          >
            {ov.isFetching ? "Đang tải…" : "Làm mới"}
          </button>
        </div>
      </div>

      {ov.isError && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          Không tải được số liệu. Kiểm tra backend và ClickHouse đang chạy.
        </div>
      )}

      {err.sources ? (
        <p className="rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
          Danh sách nguồn log không tải được ({err.sources}).
        </p>
      ) : nguon.length > 0 ? (
        <DaiNguon
          nguon={nguon}
          chon={nguonChon}
          setChon={setNguonChon}
          nhanKy={nhanKy}
          tongSuKien={tongTatCa}
        />
      ) : d ? (
        <div className="rounded-2xl border border-teal-200 bg-teal-50 p-4 text-sm text-teal-900">
          Chưa có nguồn log nào.{" "}
          <Link href="/ingest" className="font-semibold underline">
            Nạp dữ liệu
          </Link>{" "}
          hoặc{" "}
          <Link href="/collectors" className="font-semibold underline">
            kết nối một máy
          </Link>{" "}
          để bắt đầu.
        </div>
      ) : null}

      {trong && nguon.length > 0 && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          Không có sự kiện nào của <b>{dangXem}</b> trong {nhanKy}. Thử khoảng dài hơn hoặc nguồn khác.
        </div>
      )}

      {!err.attention && d && (
        <CanChuY muc={d.attention} tenNguon={tenNguon} tinHieu={d.signals} nhanKy={nhanKy} />
      )}

      {err.summary && (
        <p className="rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
          Các thẻ số không tải được ({err.summary}).
        </p>
      )}
      <div className="grid grid-cols-2 divide-x divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white lg:grid-cols-4 lg:divide-y-0">
        <The
          nhan="Sự kiện"
          so={tong?.total_events}
          ghiChu="Tổng số dòng log ghi nhận."
          delta={<Delta nay={tong?.total_events} truoc={d?.previous?.total_events} />}
        />
        <The
          nhan="Xác thực thất bại"
          so={tong?.failures}
          tone={tong?.failures > 0 ? "bad" : undefined}
          phu={`${tong?.successes?.toLocaleString("vi-VN") ?? 0} thành công`}
          ghiChu="Đăng nhập sai mật khẩu, tài khoản không tồn tại…"
          delta={
            <Delta nay={tong?.failures} truoc={d?.previous?.failures} xauKhiTang />
          }
        />
        <The
          nhan="Tài khoản người dùng"
          so={tong?.distinct_users}
          phu={`trên ${tong?.distinct_hosts ?? 0} máy`}
          ghiChu={
            anHeThong
              ? "Không tính tài khoản hệ thống và các lần thất bại không rõ tên."
              : "Không tính các lần thất bại không rõ tên."
          }
        />
        <The
          nhan="IP bên ngoài"
          so={tong?.distinct_ips}
          ghiChu="Số địa chỉ IP khác nhau (không tính 127.0.0.1). Log đăng nhập tại máy thường không có."
          delta={
            <Delta nay={tong?.distinct_ips} truoc={d?.previous?.distinct_ips} />
          }
        />
      </div>

      <Khung
        title="Dấu hiệu tấn công (MITRE ATT&CK)"
        loi={err.signals}
        extra={<span className="text-xs text-slate-400">Bấm vào từng mục để xem giải thích</span>}
      >
        <div className="grid gap-2 md:grid-cols-3">
          {(d?.signals ?? []).map((sg) => {
            const chuaCo = !sg.triggered && sg.data_available === false;
            return (
              <button
                key={sg.technique_id}
                type="button"
                onClick={() => setMoTinHieu(sg.technique_id)}
                title="Bấm để xem giải thích"
                className={
                  "flex items-center justify-between gap-3 rounded-2xl border px-3 py-2.5 text-left text-sm transition " +
                  (sg.triggered
                    ? "border-rose-300 bg-rose-50"
                    : "border-slate-200 hover:border-slate-300")
                }
              >
                <div className="min-w-0">
                  <div className="font-medium leading-snug text-slate-900">
                    {MITRE_INFO[sg.technique_id]?.viet ?? sg.name}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {sg.name} · {sg.technique_id}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5 text-xs">
                  <span
                    className={
                      sg.triggered
                        ? "font-medium text-rose-700"
                        : chuaCo
                          ? "text-amber-600"
                          : "text-slate-500"
                    }
                  >
                    {sg.triggered ? "Phát hiện" : chuaCo ? "Chưa có dữ liệu" : "Không phát hiện"}
                  </span>
                  <span className="text-slate-300">ⓘ</span>
                </div>
              </button>
            );
          })}
        </div>
      </Khung>
      <ThongTinTinHieu
        sg={(d?.signals ?? []).find((s) => s.technique_id === moTinHieu)}
        nhanKy={nhanKy}
        dong={() => setMoTinHieu(null)}
      />

      <Khung
        title="ML · MITRE ATT&CK"
        ghiChu={
          mlData?.affects_alerts
            ? "ML bổ trợ Security Agent; guardrail vẫn lọc tín hiệu."
            : "Shadow chỉ ghi nhận điểm; Advisory/Hybrid có thể gửi tín hiệu vào điều tra."
        }
        loi={err.ml_shadow}
        extra={
          <div className="flex w-full flex-wrap items-center justify-end gap-2 lg:w-auto lg:min-w-[620px]">
            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-medium text-slate-500">Chế độ:</span>
              <MlModeButtons
                current={mlOverallMode}
                disabled={!canManageMl}
                busy={mlBusy !== null}
                onSelect={(m) => doiCheDoMl("ALL", m)}
                label="Chế độ ML chung cho cả 3 kỹ thuật"
              />
            </div>
            <input
              type="datetime-local"
              step="60"
              value={mlFrom}
              max={mlTo}
              aria-label="Bắt đầu khoảng xem cảnh báo"
              title="Bắt đầu khoảng xem cảnh báo (UTC+7)"
              onChange={(e) => setMlFrom(e.target.value)}
              className="w-[190px] max-w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800"
            />
            <span aria-hidden="true" className="text-xs text-slate-400">→</span>
            <input
              type="datetime-local"
              step="60"
              value={mlTo}
              min={mlFrom}
              aria-label="Kết thúc khoảng xem cảnh báo"
              title="Kết thúc khoảng xem cảnh báo (UTC+7)"
              onChange={(e) => setMlTo(e.target.value)}
              className="w-[190px] max-w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800"
            />
            {canManageMl && (
              <button
                type="button"
                disabled={mlBusy !== null || !mlEnabled}
                onClick={chamDiemMl}
                title={
                  mlEnabled
                    ? `Chấm điểm ML cho ${Math.min(gio, 168)} giờ gần nhất (neo theo sự kiện mới nhất)`
                    : "Đặt ML_SHADOW_ENABLED=true trên backend để bật chấm điểm ML"
                }
                className="rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
              >
                {mlBusy === "SCORE" ? "Đang chấm điểm…" : "Chấm điểm ML"}
              </button>
            )}
            <span className="w-full text-right text-[10px] leading-tight text-slate-400">
              Chỉ lọc cửa sổ sự kiện đang xem; không chạy lại ML.
            </span>
          </div>
        }
      >
        {mlThongBao && (
          <div
            className={
              "mb-3 flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs " +
              (mlThongBao.ok
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-700")
            }
          >
            <span>{mlThongBao.text}</span>
            <button
              type="button"
              onClick={() => setMlThongBao(null)}
              className="text-slate-400 hover:text-slate-700"
              aria-label="Đóng thông báo"
            >
              ✕
            </button>
          </div>
        )}

        {!mlEnabled && (
          <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            Tính năng chấm điểm ML đang tắt (<code className="font-mono">ML_SHADOW_ENABLED=false</code>). Đặt biến này thành <code className="font-mono">true</code> trong Docker / <code className="font-mono">.env</code> để chạy chấm điểm.
          </div>
        )}

        <div className="grid gap-3 lg:grid-cols-3">
          {ML_TECHNIQUES.map((tech) => {
            const item = mlByTech[tech.id];
            const techMode = mlModes[tech.id] ?? "shadow";
            const alerts = mlTopAlerts[tech.id] ?? [];
            const showT1078Caution = tech.id === "T1078" && techMode !== "shadow";
            return (
              <div
                key={tech.id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/40 p-3.5"
              >
                <div>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-white">
                          {tech.id}
                        </span>
                        <span className="truncate text-sm font-semibold text-slate-900">
                          {tech.viet}
                        </span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {item ? `${item.model_name} · ${item.model_version}` : tech.defaultModel} · cửa sổ {tech.window} · {tech.guardrail}
                      </div>
                    </div>
                    <MlModeButtons
                      size="xs"
                      current={techMode}
                      disabled={!canManageMl}
                      busy={mlBusy !== null}
                      onSelect={(m) => doiCheDoMl(tech.id, m)}
                      label={`Chế độ ML cho ${tech.id}`}
                    />
                  </div>

                  {showT1078Caution && (
                    <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] leading-snug text-amber-800">
                      Lưu ý T1078: OOF FPR 27,5% khi chấm log host thiếu cột duration/bytes. Guardrail <code className="font-mono">success ≥ 1</code> đang bật; nên đối chiếu thêm trước khi kết luận.
                    </div>
                  )}

                  {item ? (
                    <div className="mt-3">
                      <div className="flex items-baseline justify-between gap-2">
                        <div>
                          <span className="text-2xl font-semibold tabular-nums text-slate-950">
                            {Number(item.windows_scored ?? 0).toLocaleString("vi-VN")}
                          </span>
                          <span className="ml-1.5 text-xs text-slate-500">cửa sổ đã chấm</span>
                        </div>
                        <span
                          className={
                            "rounded-full px-2 py-0.5 text-xs font-medium tabular-nums " +
                            (Number(item.would_alert ?? 0) > 0
                              ? "bg-rose-100 text-rose-800"
                              : "bg-emerald-50 text-emerald-700")
                          }
                        >
                          {Number(item.would_alert ?? 0).toLocaleString("vi-VN")} cảnh báo ({Number(item.alert_rate_pct ?? 0).toLocaleString("vi-VN")}%)
                        </span>
                      </div>

                      <div className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 text-[11px] text-slate-600">
                        <div>Ngưỡng: <strong className="tabular-nums">{Number(item.decision_threshold ?? 0).toFixed(2)}</strong></div>
                        <div>TB / p95: <strong className="tabular-nums">{Number(item.avg_score ?? 0).toFixed(3)} / {Number(item.p95_score ?? 0).toFixed(3)}</strong></div>
                        {Number(item.guardrail_blocked ?? 0) > 0 && (
                          <div className="col-span-2 text-amber-700">
                            Guardrail đã lọc bỏ {Number(item.guardrail_blocked).toLocaleString("vi-VN")} cửa sổ vượt ngưỡng giả.
                          </div>
                        )}
                        <div className="col-span-2 text-slate-400">
                          Event: {gioMay(item.first_window)} – {gioMay(item.last_window)}
                        </div>
                        <div className="col-span-2 text-slate-400">
                          Chấm gần nhất: {gioMay(item.last_scored_at)}
                        </div>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-3 rounded-lg border border-dashed border-slate-200 bg-white px-3 py-4 text-center text-xs text-slate-500">
                      Chưa có cửa sổ nào được chấm trong khoảng thời gian đã chọn.
                      {canManageMl && mlEnabled ? " Bấm «Chấm điểm ML» để chạy." : ""}
                    </p>
                  )}
                </div>

                {alerts.length > 0 && (
                  <div className="mt-3 border-t border-slate-200 pt-2.5">
                    <div className="mb-1.5 text-[11px] font-medium text-slate-500">
                      Top IP đáng ngờ (vượt ngưỡng + guardrail)
                    </div>
                    <ul className="space-y-1.5">
                      {alerts.map((a) => (
                        <li
                          key={`${a.source_ip}:${a.source_system}`}
                          className="flex items-center justify-between gap-2 rounded-lg bg-white px-2.5 py-1.5 text-xs ring-1 ring-slate-200/80"
                        >
                          <div className="min-w-0">
                            <div className="truncate font-mono font-medium text-slate-900">
                              {a.source_ip}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              điểm {Number(a.max_score ?? 0).toFixed(3)} · {a.alert_windows} cửa sổ
                              {a.source_system ? ` · ${a.source_system}` : ""}
                            </div>
                          </div>
                          {a.question && (
                            <Link
                              href={`/search?q=${encodeURIComponent(a.question)}`}
                              className="shrink-0 rounded-md border border-teal-200 bg-teal-50 px-2 py-1 text-[11px] font-medium text-teal-800 hover:bg-teal-100"
                            >
                              Điều tra →
                            </Link>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </Khung>

      <Khung title="Sự kiện theo thời gian" loi={err.timeline}>
        {tl.length === 0 ? (
          <p className="py-8 text-center text-xs text-slate-500">Không có sự kiện trong khoảng này.</p>
        ) : (
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={tl}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E8E8ED" vertical={false} />
              <XAxis
                dataKey="ts"
                stroke="#86868B"
                fontSize={11}
                tickLine={false}
                tickFormatter={tickGio}
              />
              <YAxis stroke="#86868B" fontSize={11} tickLine={false} allowDecimals={false} />
              <Tooltip content={<ChuGiai nhanGio />} cursor={{ fill: "#0071E30D" }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="success" name="Thành công" stackId="a" fill="#059669" />
              <Bar dataKey="failure" name="Thất bại" stackId="a" fill="#dc2626" />
              <Bar
                dataKey="other"
                name="Khác (vd. đăng xuất)"
                stackId="a"
                fill="#86868B"
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        )}
      </Khung>

      <div className="grid gap-4 lg:grid-cols-2">
        <Khung title="Theo loại sự kiện" loi={err.by_category}>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Tooltip content={<ChuGiai />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Pie data={loai} dataKey="value" nameKey="nhan" outerRadius={80} label>
                {loai.map((_, i) => (
                  <Cell key={i} fill={MAU_LOAI[i % MAU_LOAI.length]} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        </Khung>

        <Khung title="Theo kết quả" loi={err.by_outcome}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={ketqua}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E8E8ED" vertical={false} />
              <XAxis dataKey="nhan" stroke="#86868B" fontSize={11} tickLine={false} />
              <YAxis stroke="#86868B" fontSize={11} tickLine={false} allowDecimals={false} />
              <Tooltip content={<ChuGiai />} cursor={{ fill: "#0071E30D" }} />
              <Bar dataKey="value" name="số sự kiện" radius={[4, 4, 0, 0]}>
                {ketqua.map((x) => (
                  <Cell key={x.name} fill={MAU_KETQUA[x.name] ?? "#0071E3"} />
                ))}
              </Bar>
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
            {TRUONG_TOP.map((t) => (
              <option key={t.v} value={t.v}>
                {t.nhan}
              </option>
            ))}
          </select>
        }
      >
        <div className="space-y-2">
          {(d?.top ?? []).map((x, i) => {
            const max = d.top?.[0]?.value || 1;
            return (
              <div key={x.name} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-2">
                    <span className="flex h-5 w-5 items-center justify-center rounded-md bg-slate-100 text-[10px] font-semibold text-slate-500">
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
                    {x.value.toLocaleString("vi-VN")} sự kiện
                    {x.failures > 0 && (
                      <span className="ml-2 text-rose-600">{x.failures} thất bại</span>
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
          {d?.top?.length === 0 && (
            <p className="text-xs text-slate-500">
              Không có dữ liệu cho mục này (nguồn đang xem có thể không có trường này). Thử chọn mục khác.
            </p>
          )}
        </div>
      </Khung>

      <Khung title="Sự kiện gần nhất" loi={err.recent}>
        <div className="space-y-1.5">
          {(d?.recent ?? []).map((e) => (
            <Link
              key={e.event_id}
              href={`/events/${e.event_id}`}
              className="block rounded-lg border border-slate-200 p-2.5 text-[11px] transition hover:bg-slate-50"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-slate-700">{gioMay(e.timestamp)}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">
                  {tenNguon[e.source_system] ?? e.source_system}
                </span>
                {e.host_name && <span className="text-teal-700">{e.host_name}</span>}
                {e.user_name && <span className="text-violet-700">{e.user_name}</span>}
                {e.event_outcome && (
                  <span
                    className={
                      e.event_outcome === "failure" ? "text-rose-600" : "text-emerald-600"
                    }
                  >
                    {KETQUA[e.event_outcome] ?? e.event_outcome}
                  </span>
                )}
              </div>
              {e.message && (
                <div className="mt-1 truncate font-mono text-slate-500">{e.message}</div>
              )}
            </Link>
          ))}
          {d?.recent?.length === 0 && (
            <p className="text-xs text-slate-500">Chưa có sự kiện nào.</p>
          )}
        </div>
      </Khung>
    </div>
  );
}
