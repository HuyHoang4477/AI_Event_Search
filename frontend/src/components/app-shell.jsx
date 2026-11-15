"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useEffect } from "react";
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
      <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">
        Hỏi log bằng tiếng Việt · sinh SQL ClickHouse · ánh xạ MITRE ATT&amp;CK
      </p>
    </div>
  );
}

/* ─── AI Status Indicator ────────────────────────────────────────── */
function AIStatus() {
  const { data, isError, isLoading } = useQuery({
    queryKey: ["provider"],
    queryFn: getProvider,
    staleTime: 60000,
    retry: 1
  });

  const online = Boolean(data?.available) && !isError;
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

function UserAccount({ account }) {
  const pathname = usePathname();
  const isLogin = pathname?.startsWith("/login");
  const name = account?.display_name?.trim() || account?.email || "Tài khoản";
  const initials = name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();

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
          {isLogin ? "Đăng nhập tài khoản" : "Không tải được tài khoản"}
        </div>}
      </div>
    </Link>
  );
}

function AdminNavigation({ role, onNavigate }) {
  const pathname = usePathname();
  if (role !== "admin") return null;
  return <Link href="/users" onClick={(event) => onNavigate(event, "/users")} className={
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
  if (pathname?.startsWith("/collectors")) return "Collectors";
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
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pendingHref, setPendingHref] = useState(null);
  const pageTitle = getPageTitle(pathname);

  useEffect(() => {
    if (pendingHref && pathname === pendingHref) setPendingHref(null);
  }, [pathname, pendingHref]);

  function navigate(event, href, closeMobile = false) {
    if (closeMobile) setMobileOpen(false);
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (pathname === href) return;
    event.preventDefault();
    setPendingHref(href);
    router.push(href);
  }

  const isLogin = pathname?.startsWith("/login");

  // Kiểm tra xác thực người dùng trên các trang được bảo vệ
  const { data: user, isLoading, isError } = useQuery({
    queryKey: ["current-user"],
    queryFn: me,
    enabled: !isLogin,
    retry: false,
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: "always"
  });

  // Tự động chuyển hướng ngay lập tức về /login nếu không xác thực được
  useEffect(() => {
    if (!isLogin && !isLoading && (isError || !user)) {
      router.replace("/login");
    }
  }, [isLogin, isLoading, isError, user, router]);

  // 1. Trang đăng nhập hiển thị giao diện riêng biệt
  if (isLogin) {
    return <div className="min-h-screen text-slate-900 grid-bg">{children}</div>;
  }

  // 2. Đang kiểm tra phiên làm việc: HIỂN THỊ MÀN HÌNH CHỜ, TUYỆT ĐỐI KHÔNG LỘ NỘI DUNG
  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center grid-bg">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-teal-600 border-t-transparent" />
          <p className="text-xs font-medium text-slate-500">Đang xác thực phiên làm việc…</p>
        </div>
      </div>
    );
  }

  // 3. Nếu chưa đăng nhập / phiên hết hạn: giữ màn hình chờ trong lúc router chuyển trang
  if (isError || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center grid-bg">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-teal-600 border-t-transparent" />
          <p className="text-xs font-medium text-slate-500">Đang chuyển hướng đến đăng nhập…</p>
        </div>
      </div>
    );
  }

  // 4. ĐÃ XÁC THỰC THÀNH CÔNG: Mới hiển thị Sidebar, Header và nội dung hệ thống
  return (
    <div className="min-h-screen text-slate-900 grid-bg">
      {pendingHref && (
        <div role="status" aria-live="polite" aria-busy="true" className="fixed inset-0 z-[100] flex items-center justify-center bg-white/80 backdrop-blur-sm">
          <div className="flex flex-col items-center gap-3 rounded-2xl border border-slate-200 bg-white px-8 py-6 shadow-lg">
            <span className="h-10 w-10 animate-spin rounded-full border-[3px] border-teal-600 border-t-transparent" />
            <span className="text-sm font-medium text-slate-700">Đang mở {getPageTitle(pendingHref)}…</span>
          </div>
        </div>
      )}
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
                  onClick={(event) => navigate(event, item.href)}
                  aria-busy={pendingHref === item.href}
                  className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all duration-200 ${active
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
            <AdminNavigation role={user?.role} onNavigate={navigate} />
          </nav>
        </div>

        <div className="px-3 pb-5">
          <AIStatus />

          <UserAccount account={user} />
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
                      onClick={(event) => navigate(event, item.href, true)}
                      aria-busy={pendingHref === item.href}
                      className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all ${active ? "nav-active" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                        }`}
                    >
                      <span className={active ? "text-teal-600" : "text-slate-500"}>{item.icon}</span>
                      {item.label}
                    </Link>
                  );
                })}
                <AdminNavigation role={user?.role} onNavigate={(event, href) => navigate(event, href, true)} />
              </nav>
            </div>
            <div className="px-3 pb-5">
              <AIStatus />
              <UserAccount account={user} />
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

            {/* Mobile nav pills */}
            <div className="flex gap-1.5 lg:hidden">
              {NAV.slice(0, 2).map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={(event) => navigate(event, item.href)}
                  className={`rounded-full px-2.5 py-1.5 text-[11px] transition ${pathname?.startsWith(item.href)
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
