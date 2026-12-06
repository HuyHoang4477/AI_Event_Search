"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { me } from "@/lib/api/chat";
import { collectorAction, createEnrollCode, listCollectors, renameCollector } from "@/lib/api/collectors";

// Địa chỉ API mà agent trên máy khác gọi tới. Biến build trống / tương đối thì
// không có địa chỉ dùng được → để chỗ trống cho người dùng điền.
const API_URL = (process.env.NEXT_PUBLIC_API_GATEWAY_URL || "").replace(/\/+$/, "");
const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "::1"]);

function initialServerUrl() {
  if (typeof window === "undefined") return API_URL;
  try {
    const configured = new URL(API_URL || window.location.origin);
    // Nếu UI được mở qua IP LAN nhưng API build đang trỏ localhost, dùng cùng host
    // của UI cho agent cài trên máy khác trong mạng.
    if (LOOPBACK_HOSTS.has(configured.hostname) && !LOOPBACK_HOSTS.has(window.location.hostname)) {
      return `${window.location.protocol}//${window.location.hostname}:8000`;
    }
    return API_URL || `${window.location.protocol}//${window.location.hostname}:8000`;
  } catch {
    return API_URL;
  }
}

const OS = {
  windows: { label: "Windows", hint: "Đăng nhập Windows" },
  linux: { label: "Linux", hint: "Đăng nhập SSH" }
};

function osOf(sourceKey) {
  return sourceKey === "sshd_auth" ? "linux" : "windows";
}

// Một lệnh duy nhất: script cài và mã agent đều tải từ server. Mã cài đặt dùng chung cho
// mọi máy (Windows lẫn Linux) trong 24 giờ; agent tự báo tên máy khi đăng ký.
function installCommand(os, code, serverUrl) {
  return os === "windows"
    ? `& ([scriptblock]::Create((irm "${serverUrl}/api/collectors/install.ps1"))) -Url "${serverUrl}" -Code "${code}"`
    : `curl -fsSL "${serverUrl}/api/collectors/install.sh" | sudo bash -s -- --url "${serverUrl}" --code "${code}"`;
}

function expiresText(iso) {
  return new Date(iso).toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
}

function ago(iso) {
  if (!iso) return null;
  const sec = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (sec < 60) return "vừa xong";
  if (sec < 3600) return `${Math.floor(sec / 60)} phút trước`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ trước`;
  return `${Math.floor(sec / 86400)} ngày trước`;
}

function statusOf(item) {
  if (item.status === "paused") return { text: "Tạm dừng", cls: "bg-amber-50 text-amber-700" };
  if (item.status === "disabled") return { text: "Đã gỡ", cls: "bg-slate-100 text-slate-500" };
  if (item.online) return { text: "Đang gửi", cls: "bg-emerald-50 text-emerald-700", dot: "bg-emerald-500" };
  return { text: "Mất kết nối", cls: "bg-rose-50 text-rose-700", dot: "bg-rose-500" };
}

// Mã lỗi agent gửi lên ("MÃ: chi tiết") → câu hướng dẫn cho người không rành kỹ thuật.
const ERROR_TEXT = {
  NO_PERMISSION: "Agent không có quyền đọc nhật ký đăng nhập. Windows: chạy lại lệnh cài trong PowerShell bằng Run as administrator. Linux: lệnh cài phải có sudo.",
  NO_JOURNAL_ACCESS: "Không đọc được nhật ký hệ thống (journald). Chạy lại lệnh cài có sudo.",
  LOG_NOT_FOUND: "Không tìm thấy file log đăng nhập trên máy này.",
  CANNOT_REACH_SERVER: "Máy không kết nối được tới máy chủ. Kiểm tra mạng của máy đó.",
  PAUSED: "Máy đang tạm dừng. Bấm ⋯ → Tiếp tục gửi.",
  MAPPING_OUTDATED: "Hệ thống chưa sẵn sàng nhận loại log này. Hãy báo quản trị viên.",
  SERVER_ERROR: "Máy chủ gặp lỗi khi nhận log. Agent sẽ tự thử lại, bạn không cần làm gì.",
  SERVER_REJECTED: "Máy chủ từ chối dữ liệu từ máy này. Hãy báo quản trị viên."
};

function friendlyError(raw) {
  if (!raw) return null;
  const m = /^([A-Z_]+): (.*)$/s.exec(raw);
  if (m && ERROR_TEXT[m[1]]) return { text: ERROR_TEXT[m[1]], detail: m[2] };
  return { text: "Có lỗi khi thu log từ máy này.", detail: m ? m[2] : raw };
}

function ErrorNote({ raw }) {
  const err = friendlyError(raw);
  if (!err) return null;
  return (
    <div className="mt-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800">
      {err.text}
      <details className="mt-1 text-xs text-rose-700/80">
        <summary className="cursor-pointer list-none hover:underline">Chi tiết kỹ thuật</summary>
        <p className="mt-1 break-all font-mono">{err.detail}</p>
      </details>
    </div>
  );
}

function Spinner() {
  return <span aria-hidden="true" className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-teal-600 border-t-transparent" />;
}

function StepIcon({ state }) {
  if (state === "done") return <span className="flex h-6 w-6 items-center justify-center rounded-full bg-emerald-600 text-xs font-semibold text-white">✓</span>;
  if (state === "error") return <span className="flex h-6 w-6 items-center justify-center rounded-full bg-rose-600 text-xs font-semibold text-white">!</span>;
  if (state === "idle") return <span className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-200 text-xs text-slate-500">–</span>;
  return <span className="flex h-6 w-6 items-center justify-center"><Spinner /></span>;
}

/** Tiến trình của một máy vừa cài: kết nối → đọc được log → nhận sự kiện. */
function MachineProgress({ item }) {
  const events = Number(item.events_total ?? 0);
  // Lỗi mới hơn lần đọc thành công gần nhất thì hiện lỗi (vd. đọc được rồi sau đó mất quyền).
  const failed = Boolean(item.last_error) && (!item.last_read_ok_at || !item.last_error_at
    || new Date(item.last_error_at) >= new Date(item.last_read_ok_at));
  const readOk = Boolean(item.last_read_ok_at) && !failed;
  const steps = [
    { label: "Máy đã kết nối", state: "done" },
    { label: "Đọc được nhật ký đăng nhập", state: readOk ? "done" : failed ? "error" : "wait" },
    { label: events > 0 ? `Đã nhận ${events.toLocaleString("vi-VN")} sự kiện` : "Nhận sự kiện đầu tiên",
      state: events > 0 ? "done" : readOk ? "idle" : "wait" }
  ];
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="font-medium text-slate-900">{item.host_name}</div>
      <ol className="mt-3 space-y-2">
        {steps.map((st) => (
          <li key={st.label} className="flex items-center gap-3 text-sm">
            <StepIcon state={st.state} />
            <span className={st.state === "done" ? "text-slate-900" : st.state === "error" ? "text-rose-700" : "text-slate-500"}>{st.label}</span>
          </li>
        ))}
      </ol>
      {failed && <ErrorNote raw={item.last_error} />}
      {readOk && events === 0 && (
        <p className="mt-2 text-xs text-slate-500">Chưa có lượt đăng nhập nào trong 24 giờ qua. Sự kiện sẽ tự hiện khi có người đăng nhập vào máy này.</p>
      )}
      {events > 0 && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-emerald-50 px-3 py-2">
          <span className="text-sm font-medium text-emerald-800">Xong! Máy đang tự gửi log về.</span>
          <span className="flex flex-wrap gap-2">
            <Link href={askAiHref(item)} className="border border-emerald-300 bg-white px-3 py-1.5 text-sm font-medium text-emerald-800 hover:bg-emerald-50 rounded-full">Hỏi AI về máy này</Link>
            <Link href="/dashboard" className="rounded-lg bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800">Xem trên Tổng quan</Link>
          </span>
        </div>
      )}
    </div>
  );
}

function duration(iso) {
  const sec = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (sec < 3600) return `${Math.max(1, Math.floor(sec / 60))} phút`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ`;
  return `${Math.floor(sec / 86400)} ngày`;
}

/** Mở Điều tra, điền sẵn câu hỏi về đúng máy này (tên máy THẬT agent báo, không phải tên hiển thị). */
function askAiHref(item) {
  const host = item.observer_host || item.host_name;
  const q = `Máy ${host} có những lượt đăng nhập nào trong 24 giờ qua? Có gì bất thường không?`;
  return `/search?q=${encodeURIComponent(q)}&source=${encodeURIComponent(item.source_key)}`;
}

function uninstallCommand(os, serverUrl) {
  return os === "windows"
    ? `& ([scriptblock]::Create((irm "${serverUrl}/api/collectors/install.ps1"))) -Uninstall`
    : `curl -fsSL "${serverUrl}/api/collectors/install.sh" | sudo bash -s -- --uninstall`;
}

/** Câu mô tả tình trạng bằng lời thường + các bước khắc phục (null = máy đang ổn). */
function diagnosis(item) {
  if (item.status === "paused") return {
    text: "Đang tạm dừng: agent trên máy vẫn chạy nhưng hệ thống không nhận log.",
    tips: ["Bấm ⋯ → Tiếp tục gửi để nhận log trở lại. Log trong lúc tạm dừng sẽ được gửi bù."]
  };
  if (item.online) return null;
  if (!item.last_seen_at) return {
    text: "Chưa kết nối lần nào.",
    tips: ["Bấm Tạo lệnh cài ở trên rồi chạy lệnh trên chính máy này.",
      "Windows: nhớ mở PowerShell bằng Run as administrator. Linux: lệnh phải có sudo."]
  };
  return {
    text: `Mất kết nối ${duration(item.last_seen_at)}: máy đang tắt, mất mạng hoặc agent đã dừng.`,
    tips: ["Bật máy lên và kiểm tra máy có Internet. Agent tự kết nối lại sau 1–2 phút, không cần làm gì thêm.",
      "Vẫn không được? Bấm Tạo lệnh cài ở trên và chạy lại trên máy đó. Hệ thống nhận ra máy cũ, không tạo dòng mới.",
      "Không dùng máy này nữa? Bấm ⋯ → Gỡ máy."]
  };
}

function Diagnosis({ item }) {
  const [open, setOpen] = useState(false);
  const d = diagnosis(item);
  if (!d) return null;
  return (
    <div className="mt-1.5">
      <p className={`text-sm ${item.status === "paused" ? "text-amber-800" : "text-rose-700"}`}>
        {d.text}{" "}
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="font-medium text-teal-700 hover:underline">
          {open ? "Ẩn cách khắc phục" : "Cách khắc phục"}
        </button>
      </p>
      {open && (
        <ol className="mt-2 list-decimal space-y-1 rounded-lg bg-slate-50 py-2 pl-8 pr-3 text-sm text-slate-600">
          {d.tips.map((t) => <li key={t}>{t}</li>)}
        </ol>
      )}
    </div>
  );
}

function RemoveModal({ item, serverUrl, pending, onConfirm, onClose }) {
  const os = osOf(item.source_key);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="remove-title" onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-2xl bg-white p-6">
        <h2 id="remove-title" className="font-display text-[19px] font-semibold tracking-apple-tight text-slate-950">Gỡ máy {item.host_name}</h2>
        <ol className="mt-4 space-y-4 text-sm text-slate-600">
          <li>
            <div className="font-semibold text-slate-900">1. Gỡ agent trên máy đó <span className="font-normal text-slate-400">(nên làm)</span></div>
            <p className="mt-1">
              {os === "windows" ? "Mở PowerShell bằng Run as administrator trên máy này, dán lệnh rồi Enter." : "Mở Terminal trên máy này, dán lệnh rồi Enter."}
            </p>
            <div className="mt-2"><CopyBlock text={uninstallCommand(os, serverUrl)} /></div>
          </li>
          <li>
            <div className="font-semibold text-slate-900">2. Gỡ khỏi danh sách</div>
            <p className="mt-1">Hệ thống ngừng nhận log từ máy này. Dữ liệu đã thu vẫn được giữ lại. Muốn theo dõi lại, chỉ cần chạy lệnh cài mới.</p>
          </li>
        </ol>
        <div className="mt-6 flex justify-end gap-2">
          <button onClick={onClose} className="rounded-lg px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100">Huỷ</button>
          <button onClick={onConfirm} disabled={pending}
            className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-700 disabled:opacity-50">
            {pending ? "Đang gỡ…" : "Gỡ khỏi danh sách"}
          </button>
        </div>
      </div>
    </div>
  );
}

function CopyBlock({ text }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-stretch">
      <code className="min-w-0 flex-1 break-all rounded-lg bg-slate-900 px-3 py-2.5 font-mono text-xs leading-relaxed text-slate-100">{text}</code>
      <button onClick={copy} className="shrink-0 bg-teal-600 px-4 py-2 text-sm text-white hover:bg-teal-500 rounded-full">
        {copied ? "Đã chép ✓" : "Sao chép lệnh"}
      </button>
    </div>
  );
}

// ── Hướng dẫn sử dụng ───────────────────────────────────────────────
/** Tên nút / mục trên giao diện: in đậm để người dùng biết phải tìm chữ nào. */
function Ui({ children }) {
  return <span className="font-semibold text-slate-900">{children}</span>;
}

function Kbd({ children }) {
  return <kbd className="rounded border border-slate-300 border-b-2 bg-white px-1.5 py-0.5 font-mono text-[12px] font-medium text-slate-800">{children}</kbd>;
}

const STEPS = {
  windows: [
    { title: "Tạo lệnh cài", body: <>Ở mục <Ui>Thêm máy</Ui>, chọn <Ui>Windows</Ui>, bấm <Ui>Tạo lệnh cài</Ui> rồi <Ui>Sao chép lệnh</Ui>.</>,
      note: <>Không cần nhập tên máy: máy tự báo tên khi cài. Một lệnh dùng được cho nhiều máy trong 24 giờ.</> },
    { title: "Mở PowerShell bằng quyền Admin", body: <>Trên máy cần theo dõi, bấm <Kbd>Start</Kbd>, gõ <Ui>PowerShell</Ui>, chuột phải vào <Ui>Windows PowerShell</Ui> → <Ui>Run as administrator</Ui> → <Ui>Yes</Ui>.</> },
    { title: "Dán lệnh", body: <>Bấm <Kbd>Ctrl</Kbd> + <Kbd>V</Kbd> để dán lệnh cài, rồi <Kbd>Enter</Kbd>. Không cần gõ thêm gì khác. Đợi khoảng 1–2 phút.</>,
      note: <>Lệnh tự tải mọi thứ cần thiết (agent và Python dùng riêng cho agent). Bạn không cần cài thêm phần mềm nào.</> },
    { title: "Xong", done: true, body: <>Thấy dòng <span className="font-mono font-semibold text-emerald-700">[OK] Đã cài xong</span> là hoàn tất, đóng cửa sổ được. Máy sẽ hiện trong danh sách với trạng thái <Ui>Đang gửi</Ui>.</> }
  ],
  linux: [
    { title: "Tạo lệnh cài", body: <>Ở mục <Ui>Thêm máy</Ui>, chọn <Ui>Linux</Ui>, bấm <Ui>Tạo lệnh cài</Ui> rồi <Ui>Sao chép lệnh</Ui>.</>,
      note: <>Không cần nhập tên máy: máy tự báo tên khi cài. Một lệnh dùng được cho nhiều máy trong 24 giờ.</> },
    { title: "Mở Terminal và dán lệnh", body: <>Trên máy cần theo dõi, bấm <Kbd>Ctrl</Kbd> + <Kbd>Shift</Kbd> + <Kbd>V</Kbd> để dán lệnh cài, rồi <Kbd>Enter</Kbd>. Máy có thể hỏi mật khẩu của bạn (do lệnh <span className="font-mono">sudo</span>).</>,
      note: <>Cần <span className="font-mono">python3</span> và <span className="font-mono">curl</span>, hầu hết máy Ubuntu/Debian đã có sẵn.</> },
    { title: "Xong", done: true, body: <>Thấy dòng <span className="font-mono font-semibold text-emerald-700">✔ Đã cài xong</span> là hoàn tất, đóng Terminal được. Máy sẽ hiện trong danh sách với trạng thái <Ui>Đang gửi</Ui>.</> }
  ]
};

const FAQ = [
  ["Tắt máy hoặc đóng cửa sổ thì có sao không?",
    "Không. Agent chạy nền và tự bật lại khi máy khởi động. Log phát sinh lúc mất kết nối sẽ được gửi bù."],
  ["Muốn đổi tên máy cho dễ nhận ra?",
    "Bấm ⋯ ở dòng của máy đó → Đổi tên. Cài lại agent cũng không làm mất tên bạn đã đặt."],
  ["Vì sao cần để ý máy “Mất kết nối”?",
    "Kẻ xâm nhập thường tắt ghi log trước để xoá dấu vết. Một máy tự nhiên ngừng gửi log vì thế có thể là dấu hiệu bị tấn công, không chỉ là sự cố kỹ thuật. Trang Tổng quan cũng báo trong mục Cần chú ý."],
  ["“Mất kết nối” nghĩa là gì?",
    "Máy đang tắt, mất mạng, hoặc agent đã bị gỡ khỏi máy. Bật máy lên là tự kết nối lại. Nếu vẫn không được, bấm Tạo lệnh cài và chạy lại trên máy đó: hệ thống nhận ra máy cũ, không tạo thêm dòng mới."],
  ["Agent gửi những gì?",
    "Chỉ nhật ký đăng nhập: thành công, thất bại, đăng xuất. Agent không đọc tài liệu hay dữ liệu cá nhân."],
  ["Gỡ agent khỏi máy thế nào?",
    "Bấm ⋯ ở dòng của máy đó → Gỡ máy. Hộp thoại hiện sẵn lệnh gỡ agent cho đúng loại máy, kèm nút gỡ khỏi danh sách."]
];

function GuideModal({ initialOs, onClose }) {
  const [os, setOs] = useState(initialOs);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="guide-title" onClick={(e) => e.stopPropagation()}
        className="max-h-[85vh] w-full max-w-xl overflow-y-auto rounded-2xl bg-white p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="guide-title" className="font-display text-2xl font-semibold tracking-apple-tight text-slate-950">Hướng dẫn sử dụng</h2>
            <p className="mt-1 text-sm text-slate-500">Làm một lần, khoảng 2 phút. Sau đó log tự gửi về.</p>
          </div>
          <button onClick={onClose} aria-label="Đóng" className="rounded-lg px-2 text-xl leading-none text-slate-400 hover:text-slate-700">×</button>
        </div>

        <div className="mt-4 inline-flex rounded-lg bg-slate-100 p-1">
          {Object.entries(OS).map(([k, v]) => (
            <button key={k} onClick={() => setOs(k)}
              className={`rounded-md px-4 py-1.5 text-sm font-medium ${os === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"}`}>
              {v.label}
            </button>
          ))}
        </div>

        <ol className="relative mt-6">
          {STEPS[os].map((step, i, all) => (
            <li key={step.title} className="relative flex gap-4 pb-6 last:pb-0">
              {/* đường nối giữa các bước */}
              {i < all.length - 1 && <span aria-hidden="true" className="absolute left-[15px] top-9 bottom-1 w-px bg-slate-200" />}
              <span className={`relative flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${step.done ? "bg-emerald-600 text-white" : "bg-teal-700 text-white"}`}>
                {step.done ? "✓" : i + 1}
              </span>
              <div className="min-w-0 pt-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[15px] font-semibold text-slate-900">{step.title}</span>
                  {step.tag && <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">{step.tag}</span>}
                </div>
                <p className="mt-1.5 text-sm leading-7 text-slate-600">{step.body}</p>
                {step.note && <div className="mt-2.5 rounded-lg border-l-[3px] border-teal-600 bg-teal-50/60 px-3 py-2 text-[13px] leading-6 text-slate-600">{step.note}</div>}
              </div>
            </li>
          ))}
        </ol>

        <h3 className="mt-8 text-[15px] font-semibold text-slate-900">Câu hỏi thường gặp</h3>
        <div className="mt-2 divide-y divide-slate-100 rounded-xl border border-slate-200">
          {FAQ.map(([q, a]) => (
            <details key={q} className="group px-4 py-3">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-sm font-medium text-slate-800">
                {q}
                <span aria-hidden="true" className="text-slate-400 transition group-open:rotate-90">›</span>
              </summary>
              <p className="mt-2 text-sm leading-6 text-slate-600">{a}</p>
            </details>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── Trang ────────────────────────────────────────────────────────────
export default function CollectorsPage() {
  const [os, setOs] = useState("windows");
  const [serverUrl, setServerUrl] = useState(API_URL);
  const [enroll, setEnroll] = useState(null);       // { code, expires_at }
  const [guide, setGuide] = useState(null);         // null | "windows" | "linux"
  const [menu, setMenu] = useState(null);           // id máy đang mở menu ⋯
  const [removing, setRemoving] = useState(null);   // máy đang mở hộp thoại Gỡ máy
  const [showRemoved, setShowRemoved] = useState(false);
  useEffect(() => setServerUrl(initialServerUrl()), []);
  const user = useQuery({ queryKey: ["current-user"], queryFn: me });
  const isAdmin = user.data?.role === "admin";
  const collectors = useQuery({
    queryKey: ["collectors"], queryFn: listCollectors,
    refetchInterval: enroll ? 3000 : 15000     // đang chờ máy kết nối: cập nhật nhanh
  });
  const create = useMutation({ mutationFn: createEnrollCode, onSuccess: setEnroll });
  const action = useMutation({
    mutationFn: ({ item, action }) => collectorAction(item.id, action),
    onSuccess: (_, { action: act }) => {
      if (act === "revoke") setRemoving(null);
      collectors.refetch();
    }
  });
  const rename = useMutation({
    mutationFn: ({ item, name }) => renameCollector(item.id, name),
    onSuccess: () => collectors.refetch()
  });

  useEffect(() => {
    if (menu === null) return;
    const close = () => setMenu(null);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [menu]);

  function run(item, act, confirmText) {
    setMenu(null);
    if (!confirmText || window.confirm(confirmText)) action.mutate({ item, action: act });
  }

  function askRename(item) {
    setMenu(null);
    const name = window.prompt("Tên mới cho máy này:", item.host_name);
    if (name && name.trim() && name.trim() !== item.host_name) rename.mutate({ item, name: name.trim() });
  }

  const opError = action.error ?? rename.error;
  const items = collectors.data ?? [];
  const waiting = enroll ? items.filter((i) => i.enroll_code_id === enroll.id) : [];
  const removed = items.filter((i) => i.status === "disabled");
  const shown = showRemoved ? items : items.filter((i) => i.status !== "disabled");

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {guide && <GuideModal initialOs={guide} onClose={() => setGuide(null)} />}
      {removing && <RemoveModal item={removing} serverUrl={serverUrl.replace(/\/+$/, "")} pending={action.isPending} onClose={() => setRemoving(null)}
        onConfirm={() => action.mutate({ item: removing, action: "revoke" })} />}

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">Thu log liên tục</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Nối các máy của bạn vào hệ thống. Cài một lần, log đăng nhập tự gửi về để bạn xem trên Tổng quan và hỏi AI.
            Trang này giúp thêm máy và cho biết máy nào còn đang gửi.
          </p>
          <ol className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-slate-500">
            <li className="rounded-full bg-teal-50 px-2.5 py-1 text-teal-800">1 · Thêm máy</li>
            <li aria-hidden="true">→</li>
            <li className="rounded-full bg-slate-100 px-2.5 py-1">2 · Log tự gửi về</li>
            <li aria-hidden="true">→</li>
            <li className="rounded-full bg-slate-100 px-2.5 py-1">
              3 · <Link href="/dashboard" className="text-teal-700 hover:underline">Xem Tổng quan</Link>
              {" "}hoặc <Link href="/search" className="text-teal-700 hover:underline">hỏi AI</Link>
            </li>
          </ol>
        </div>
        <button onClick={() => setGuide(os)}
          className="inline-flex items-center gap-2 border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 rounded-full">
          <span aria-hidden="true" className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-100 text-xs">?</span>
          Hướng dẫn sử dụng
        </button>
      </div>

      {/* Thêm máy */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6">
        <h2 className="font-display text-[19px] font-semibold tracking-apple-tight text-slate-950">Thêm máy</h2>
        {!isAdmin && !user.isLoading ? (
          <p className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">Cần quyền Quản trị viên để thêm máy.</p>
        ) : (
          <div className="mt-4 space-y-4">
            <div>
              <label htmlFor="collector-server-url" className="block text-sm font-medium text-slate-800">Địa chỉ máy chủ AES mà máy thu log kết nối tới</label>
              <input id="collector-server-url" type="url" inputMode="url" value={serverUrl}
                onChange={(e) => setServerUrl(e.target.value)} placeholder="http://192.168.1.10:8000"
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-100" />
              <p className="mt-1.5 text-xs leading-5 text-slate-500">
                Cài trên chính máy chạy Docker: dùng <code>http://localhost:8000</code>. Cài trên máy Linux/Windows khác: nhập IP LAN hoặc tên miền của máy chạy AES, ví dụ <code>http://192.168.1.10:8000</code>. Hai máy phải truy cập được cổng 8000.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3">
              {Object.entries(OS).map(([k, v]) => (
                <button type="button" key={k} onClick={() => setOs(k)} aria-pressed={os === k}
                  className={`rounded-xl border px-4 py-3 text-left transition ${os === k ? "border-teal-600 bg-teal-50/60 ring-1 ring-teal-600" : "border-slate-200 hover:border-slate-300"}`}>
                  <div className="font-medium text-slate-900">{v.label}</div>
                  <div className="text-xs text-slate-500">{v.hint}</div>
                </button>
              ))}
            </div>
            {!enroll && (
              <button onClick={() => create.mutate()} disabled={create.isPending || !isAdmin}
                className="bg-teal-600 px-5 py-2.5 text-sm text-white hover:bg-teal-500 disabled:opacity-50 rounded-full">
                {create.isPending ? "Đang tạo…" : "Tạo lệnh cài"}
              </button>
            )}
            {create.isError && <p className="text-sm text-rose-700">
              {create.error?.response?.data?.detail ?? "Không tạo được lệnh cài. Hãy thử lại."}
            </p>}
          </div>
        )}

        {enroll && (
          <div className="mt-5 rounded-2xl border border-teal-200 bg-teal-50/50 p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="font-medium text-slate-900">Chạy lệnh này trên máy cần theo dõi</div>
              <button onClick={() => setEnroll(null)} className="text-xs text-slate-500 hover:text-slate-800">Đóng</button>
            </div>
            <p className="mt-1 text-sm text-slate-600">
              {os === "windows" ? "Mở PowerShell bằng quyền Admin, dán lệnh rồi Enter." : "Mở Terminal, dán lệnh rồi Enter."}{" "}
              <button onClick={() => setGuide(os)} className="font-medium text-teal-700 hover:underline">Xem từng bước</button>
            </p>
            <div className="mt-3"><CopyBlock text={installCommand(os, enroll.code, serverUrl.trim().replace(/\/+$/, ""))} /></div>
            {!/^https?:\/\//i.test(serverUrl.trim()) && <p className="mt-2 text-xs text-rose-700">Địa chỉ cần bắt đầu bằng http:// hoặc https:// trước khi chạy lệnh.</p>}
            <p className="mt-2 text-xs text-slate-500">
              Dùng được cho nhiều máy tới {expiresText(enroll.expires_at)}.
            </p>

            <div className="mt-4 space-y-3">
              {waiting.length === 0 ? (
                <div className="flex items-center gap-3 rounded-lg border border-dashed border-teal-300 bg-white px-4 py-3 text-sm text-slate-600">
                  <Spinner /> Đang chờ máy chạy lệnh… Trang tự cập nhật, bạn không cần tải lại.
                </div>
              ) : waiting.map((item) => <MachineProgress key={item.id} item={item} />)}
            </div>
          </div>
        )}
      </section>

      {/* Danh sách máy */}
      <section className="rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between px-6 py-4">
          <h2 className="font-display text-[19px] font-semibold tracking-apple-tight text-slate-950">Máy của bạn {shown.length > 0 && <span className="ml-1 text-sm font-normal text-slate-400">{items.length - removed.length}</span>}</h2>
          <button onClick={() => collectors.refetch()} className="text-sm text-slate-500 hover:text-slate-800">Làm mới</button>
        </div>
        {collectors.isLoading ? <p className="px-6 pb-6 text-sm text-slate-500">Đang tải…</p>
          : collectors.isError ? <p className="px-6 pb-6 text-sm text-rose-700">Không tải được danh sách máy.</p>
            : shown.length === 0 ? <p className="px-6 pb-6 text-sm text-slate-500">Chưa có máy nào. Bấm Tạo lệnh cài ở trên để thêm máy đầu tiên.</p>
              : <ul className="divide-y divide-slate-100 border-t border-slate-100">
                {shown.map((item) => {
                  const st = statusOf(item);
                  const seen = ago(item.last_seen_at);
                  const gone = item.status === "disabled";
                  return (
                    <li key={item.id} className={`flex items-start gap-4 px-6 py-4 ${gone ? "opacity-60" : ""}`}>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-slate-900">{item.host_name}</span>
                          <span className="text-xs text-slate-400">{OS[osOf(item.source_key)].label}</span>
                        </div>
                        <div className="mt-0.5 text-sm text-slate-500">
                          {Number(item.events_total ?? 0).toLocaleString("vi-VN")} sự kiện
                          {seen && item.online && <> · cập nhật {seen}</>}
                          {!gone && Number(item.events_total ?? 0) > 0 && (
                            <> · <Link href={askAiHref(item)} className="font-medium text-teal-700 hover:underline">Hỏi AI về máy này →</Link></>
                          )}
                        </div>
                        {!gone && <Diagnosis item={item} />}
                        {!gone && item.last_error && <ErrorNote raw={item.last_error} />}
                      </div>
                      <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${st.cls}`}>
                        {st.dot && <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />}{st.text}
                      </span>
                      {isAdmin && !gone && (
                        <div className="relative shrink-0">
                          <button aria-label={`Tuỳ chọn cho ${item.host_name}`} aria-expanded={menu === item.id}
                            onClick={(e) => { e.stopPropagation(); setMenu(menu === item.id ? null : item.id); }}
                            className="rounded-lg px-2 py-0.5 text-lg leading-none text-slate-400 hover:bg-slate-100 hover:text-slate-700">⋯</button>
                          {menu === item.id && (
                            <div onClick={(e) => e.stopPropagation()}
                              className="absolute right-0 z-10 mt-1 w-48 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 text-sm shadow-lg">
                              {item.status === "paused"
                                ? <button onClick={() => run(item, "resume")} className="block w-full px-4 py-2 text-left hover:bg-slate-50">Tiếp tục gửi</button>
                                : <button onClick={() => run(item, "pause")} className="block w-full px-4 py-2 text-left hover:bg-slate-50">Tạm dừng</button>}
                              <button onClick={() => askRename(item)} className="block w-full px-4 py-2 text-left hover:bg-slate-50">Đổi tên</button>
                              <button onClick={() => { setMenu(null); setRemoving(item); }}
                                className="block w-full px-4 py-2 text-left text-rose-700 hover:bg-rose-50">Gỡ máy</button>
                            </div>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>}
        {removed.length > 0 && (
          <div className="border-t border-slate-100 px-6 py-3">
            <button onClick={() => setShowRemoved(!showRemoved)} className="text-sm text-slate-500 hover:text-slate-800">
              {showRemoved ? "Ẩn máy đã gỡ" : `Hiện ${removed.length} máy đã gỡ`}
            </button>
          </div>
        )}
        {opError && <p className="border-t border-rose-100 bg-rose-50 px-6 py-3 text-xs text-rose-700">Thao tác không thành công: {opError?.response?.data?.detail ?? "hãy thử lại."}</p>}
      </section>
    </div>
  );
}
