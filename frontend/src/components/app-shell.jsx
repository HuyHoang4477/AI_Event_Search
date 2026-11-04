"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { getProvider, me } from "@/lib/api/chat";

const NAV = [
  {
    href: "/dashboard",
    label: "Tổng quan",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
      </svg>
    ),
  },
  {
    href: "/ingest",
    label: "Nạp dữ liệu",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 3v12" />
        <path d="m8 11 4 4 4-4" />
        <path d="M3 17v2a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-2" />
      </svg>
    ),
  },
  {
    href: "/collectors",
    label: "Collectors",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="3" y="4" width="18" height="6" rx="1.5" />
        <rect x="3" y="14" width="18" height="6" rx="1.5" />
        <path d="M7 7h.01M7 17h.01M11 7h6M11 17h6" />
      </svg>
    ),
  },
  {
    href: "/search",
    label: "Điều tra",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="11" cy="11" r="7" />
        <line x1="16.5" y1="16.5" x2="21" y2="21" />
      </svg>
    ),
  },
  {
    href: "/audit",
    label: "Nhật ký",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
        <polyline points="14 2 14 8 20 8" />
        <line x1="16" y1="13" x2="8" y2="13" />
        <line x1="16" y1="17" x2="8" y2="17" />
        <line x1="10" y1="9" x2="8" y2="9" />
      </svg>
    ),
  },
];

/* ─── Sidebar Branding ───────────────────────────────────────────── */
function SidebarBrand() {
  return (
    <div className="px-2 pb-6 pt-2">
      {/* Logo mark */}
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-teal-50 to-violet-50 border border-teal-200">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="hsl(173, 80%, 36%)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        </svg>
      </div>
      <div className="text-[10px] font-semibold uppercase tracking-[0.25em] text-teal-700">Nền tảng SOC</div>
      <div className="mt-1 text-lg font-bold gradient-text">AI Event Search</div>
      {/* Dòng cũ ghi "OCSF-native, NL→DSL" — sai cả hai: bộ tên cột là ECS
          gạch dưới, và hệ thống sinh SQL ClickHouse chứ không phải DSL của
          Elasticsearch. Nhãn sai trên màn hình là thứ hội đồng đọc trước khi
          đọc báo cáo. */}
      <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">
        Hỏi log bằng tiếng Việt · sinh SQL ClickHouse · ánh xạ MITRE ATT&amp;CK
      </p>
    </div>
  );
}

/* ─── AI Status Indicator ────────────────────────────────────────── */
function AIStatus() {
  // Badge này TỪNG ghi cứng "Qwen 2.5-3B" và "OCSF v1.3" — cả hai đều sai:
  // mô hình đang dùng đọc từ cấu hình máy chủ, còn bộ tên cột là ECS gạch
  // dưới chứ không phải OCSF. Một badge ghi cứng là thứ sẽ nói dối đúng lúc
  // bảo vệ, khi có người hỏi "đang chạy model nào vậy?".
  const { data, isError, isLoading } = useQuery({
    queryKey: ["provider"],
    queryFn: getProvider,
    staleTime: 60000,
    retry: 1
  });

  const online = Boolean(data?.available) && !isError;
  // Phân biệt ĐANG TẢI với CHƯA CẤU HÌNH. Lúc dựng trang phía máy chủ thì
  // chưa có dữ liệu, mà hiện luôn "Chưa cấu hình mô hình" thì người dùng
  // tưởng hỏng trong khi nó chỉ đang hỏi.
  const nhan = isLoading
    ? "Đang kiểm tra…"
    : online
      ? "AI đang sẵn sàng"
      : "Chưa cấu hình mô hình";

  return (
    <div className="mx-2 mt-auto rounded-xl border border-slate-200 bg-slate-50 p-3">
      <div className="flex items-center gap-2">
        <span className="relative flex h-2 w-2">
          {online && (
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-60" />
          )}
          <span
            className={
              "relative inline-flex h-2 w-2 rounded-full " +
              (online ? "bg-emerald-500" : "bg-slate-500")
            }
          />
        </span>
        <span className="text-[11px] font-medium text-slate-700">
          {nhan}
        </span>
      </div>
      <div className="mt-2 flex items-center gap-2 text-[10px] text-slate-500">
        <span>{data?.model ?? "—"}</span>
        <span>·</span>
        <span>{data?.provider ?? "chưa rõ"}</span>
      </div>
    </div>
  );
}

const ROLE_LABELS = {
  admin: "Quản trị viên",
  senior_analyst: "Chuyên viên cấp cao",
  analyst: "Chuyên viên SOC"
};

function UserAccount() {
  const pathname = usePathname();
  const isLogin = pathname?.startsWith("/login");
  const { data: user, isPending, isError } = useQuery({
    queryKey: ["current-user"],
    queryFn: me,
    enabled: !isLogin,
    retry: false,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: "always"
  });
  const account = !isError ? user : null;
  const name = account?.display_name?.trim() || account?.email || "Tài khoản";
  const initials = name.split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();

  return (
    <Link href="/login" aria-label="Thông tin tài khoản và đăng xuất"
      className="mt-3 flex min-w-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-slate-500 transition hover:bg-slate-100 hover:text-slate-900">
      <div aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-teal-50 to-violet-50 text-xs font-bold text-teal-700">
        {account ? initials : "?"}
      </div>
      <div className="min-w-0 flex-1">
        {account ? <>
          <div title={name} className="truncate text-[12px] font-medium text-slate-700">{name}</div>
          <div title={account.email} className="truncate text-[10px] text-slate-500">{account.email}</div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px]">
            <span title={account.role} className="rounded bg-teal-50 px-1.5 py-0.5 font-medium text-teal-700">
              {ROLE_LABELS[account.role] ?? account.role}
            </span>
            <span title={account.tenant_name ?? account.tenant_id} className="max-w-full truncate">
              {account.tenant_name ?? account.tenant_id}
            </span>
          </div>
        </> : <div className="text-[12px] text-slate-600">
          {isLogin ? "Đăng nhập tài khoản" : isPending ? "Đang tải tài khoản…" : "Không tải được tài khoản"}
        </div>}
      </div>
    </Link>
  );
}

function AdminNavigation({ onNavigate }) {
  const pathname = usePathname();
  const { data } = useQuery({ queryKey: ["current-user"], queryFn: me,
    enabled: !pathname?.startsWith("/login"), retry: false });
  if (data?.role !== "admin") return null;
  return <Link href="/users" onClick={onNavigate} className={
    "mt-1 flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition " +
    (pathname?.startsWith("/users") ? "nav-active" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900")
  }><span aria-hidden="true" className="inline-flex w-[18px] justify-center">♙</span>Quản lý người dùng</Link>;
}

/* ─── Mobile Hamburger ───────────────────────────────────────────── */
function HamburgerButton({ open, onClick }) {
  return (
    <button onClick={onClick} className="lg:hidden flex flex-col gap-1.5 p-2 rounded-lg hover:bg-slate-100 transition" aria-label="Toggle menu">
      <span className={`block h-0.5 w-5 bg-slate-300 transition-transform ${open ? "translate-y-2 rotate-45" : ""}`} />
      <span className={`block h-0.5 w-5 bg-slate-300 transition-opacity ${open ? "opacity-0" : ""}`} />
      <span className={`block h-0.5 w-5 bg-slate-300 transition-transform ${open ? "-translate-y-2 -rotate-45" : ""}`} />
    </button>
  );
}

/* ─── Page Title Map ─────────────────────────────────────────────── */
function getPageTitle(pathname) {
  if (pathname?.startsWith("/dashboard")) return "Tổng quan";
  if (pathname?.startsWith("/ingest")) return "Nạp dữ liệu";
  if (pathname?.startsWith("/search")) return "Điều tra";
  if (pathname?.startsWith("/audit")) return "Nhật ký kiểm toán";
  if (pathname?.startsWith("/events")) return "Chi tiết sự kiện";
  if (pathname?.startsWith("/users")) return "Quản lý người dùng";
  if (pathname?.startsWith("/login")) return "Thông tin cá nhân";
  return "AI Event Search";
}

/* ─── Main Shell ─────────────────────────────────────────────────── */
export function AppShell({ children }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const pageTitle = getPageTitle(pathname);

  return (
    <div className="min-h-screen text-slate-900 grid-bg">
      {/* ── Desktop Sidebar ─────────────────────────────────────── */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[var(--sidebar-w)] flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto px-3 py-5">
          <SidebarBrand />

          <div className="px-2 pb-1 pt-4 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
            Navigation
          </div>
          <nav className="flex flex-col gap-1">
            {NAV.map((item) => {
              const active = pathname?.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all duration-200 ${
                    active
                      ? "nav-active"
                      : "text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <span className={`transition-colors ${active ? "text-teal-600" : "text-slate-500 group-hover:text-slate-700"}`}>
                    {item.icon}
                  </span>
                  {item.label}
                </Link>
              );
            })}
            <AdminNavigation />
          </nav>
        </div>

        <div className="px-3 pb-5">
          <AIStatus />

          <UserAccount />
        </div>
      </aside>

      {/* ── Mobile Overlay ──────────────────────────────────────── */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/30" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-72 flex-col border-r border-slate-200 bg-white shadow-2xl animate-fade-in">
            <div className="flex flex-1 flex-col gap-2 overflow-y-auto px-3 py-5">
              <SidebarBrand />
              <nav className="flex flex-col gap-1 mt-4">
                {NAV.map((item) => {
                  const active = pathname?.startsWith(item.href);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all ${
                        active ? "nav-active" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                      }`}
                    >
                      <span className={active ? "text-teal-600" : "text-slate-500"}>{item.icon}</span>
                      {item.label}
                    </Link>
                  );
                })}
                <AdminNavigation onNavigate={() => setMobileOpen(false)} />
              </nav>
            </div>
            <div className="px-3 pb-5">
              <AIStatus />
              <UserAccount />
            </div>
          </aside>
        </div>
      )}

      {/* ── Main Content ────────────────────────────────────────── */}
      <div className="lg:pl-[var(--sidebar-w)]">
        {/* Header */}
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/80 backdrop-blur-xl">
          <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3">
              <HamburgerButton open={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)} />
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-teal-700/60">
                  AI Event Search
                </div>
                <h1 className="text-base font-semibold text-slate-900 sm:text-lg">{pageTitle}</h1>
              </div>
            </div>

            {/* Header pills — mini stats */}
            <div className="hidden items-center gap-2 md:flex">
              <div className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px]">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse-dot" />
                <span className="text-slate-500">24,831 events</span>
              </div>
              <div className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px]">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse-dot" />
                <span className="text-slate-500">47 alerts</span>
              </div>
              <div className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px]">
                <span className="text-slate-500">OCSF v1.3</span>
              </div>
            </div>

            {/* Mobile nav pills */}
            <div className="flex gap-1.5 lg:hidden">
              {NAV.slice(0, 2).map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`rounded-full px-2.5 py-1.5 text-[11px] transition ${
                    pathname?.startsWith(item.href)
                      ? "bg-teal-50 text-cyan-200 border border-teal-200"
                      : "text-slate-500 border border-transparent"
                  }`}
                >
                  {item.label}
                </Link>
              ))}
            </div>
          </div>
        </header>

        {/* Page */}
        <main className="px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
