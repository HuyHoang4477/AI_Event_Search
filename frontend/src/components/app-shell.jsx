"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";

import { getProvider, me } from "@/lib/api/chat";
import { BrandLockup } from "@/components/brand";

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
    href: "/reports",
    label: "Báo cáo",
    icon: (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
        <polyline points="14 2 14 8 20 8" />
        <path d="M12 18v-6" />
        <path d="m9 15 3 3 3-3" />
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
    <div className="px-2 pb-4 pt-1">
      <BrandLockup />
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

  // Một dòng, không hộp: trạng thái là thông tin phụ, không tranh chỗ với
  // điều hướng. Chấm xanh lá chỉ để báo "đang chạy" — không nhấp nháy.
  return (
    <div className="mx-2 mt-auto px-3 py-2" title={data?.provider ?? undefined}>
      <div className="flex items-center gap-2 text-xs text-slate-700">
        <span
          aria-hidden="true"
          className={"h-1.5 w-1.5 rounded-full " + (online ? "bg-[#248A3D]" : "bg-slate-700")}
        />
        {nhan}
      </div>
      <div className="mt-0.5 truncate pl-3.5 text-xs text-slate-400">
        {data?.model ?? "—"}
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
      className="mt-2 flex min-w-0 items-center gap-3 rounded-2xl border-t border-slate-200 px-3 py-3 text-sm text-slate-500 transition hover:bg-slate-100 hover:text-slate-900">
      <div aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-400 text-[13px] font-semibold text-white">
        {account ? initials : "?"}
      </div>
      <div className="min-w-0 flex-1">
        {account ? <>
          <div title={name} className="truncate text-sm font-semibold text-slate-950">{name}</div>
          <div title={`${account.email} · ${account.tenant_name ?? account.tenant_id}`} className="truncate text-xs text-slate-500">
            {account.is_platform_admin ? "Quản trị viên hệ thống" : ROLE_LABELS[account.role] ?? account.role}
            {account.tenant_id && ` · ${account.tenant_name ?? account.tenant_id}`}
          </div>
        </> : <div className="text-sm text-slate-600">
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
    "mt-1 flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition " +
    (pathname?.startsWith("/users") ? "nav-active" : "text-slate-700 hover:bg-slate-100 hover:text-slate-950")
  }><span aria-hidden="true" className="inline-flex w-[18px] justify-center">♙</span>Quản lý người dùng</Link>;
}

/* ─── Mobile Hamburger ───────────────────────────────────────────── */
function HamburgerButton({ open, onClick }) {
  return (
    <button onClick={onClick} className="lg:hidden flex flex-col gap-1.5 p-2 rounded-lg hover:bg-slate-100 transition" aria-label="Toggle menu">
      <span className={`block h-0.5 w-5 bg-slate-700 transition-transform ${open ? "translate-y-2 rotate-45" : ""}`} />
      <span className={`block h-0.5 w-5 bg-slate-700 transition-opacity ${open ? "opacity-0" : ""}`} />
      <span className={`block h-0.5 w-5 bg-slate-700 transition-transform ${open ? "-translate-y-2 -rotate-45" : ""}`} />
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
  if (pathname?.startsWith("/companies")) return "Quản lý công ty";
  if (pathname?.startsWith("/users")) return "Quản lý người dùng";
  if (pathname?.startsWith("/login")) return "Thông tin cá nhân";
  return "AI Event Search";
}

/* ─── Main Shell ─────────────────────────────────────────────────── */
export function AppShell({ children }) {
  const pathname = usePathname();
  if (pathname === "/gioi-thieu") return children;
  return <WorkspaceShell>{children}</WorkspaceShell>;
}

function WorkspaceShell({ children }) {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pendingHref, setPendingHref] = useState(null);
  const pageTitle = getPageTitle(pathname);

  useEffect(() => {
    if (pendingHref && pathname === pendingHref) setPendingHref(null);
  }, [pathname, pendingHref]);

  // Tải trước MỌI module ngay khi vào app. ĐO ĐƯỢC: ở bản dev, lần đầu mở
  // /audit mất 4,4s và /users 1,9s chỉ để biên dịch trang; prefetch làm việc đó
  // ở nền, nên lúc bấm trang đã sẵn. Ở bản production nó tải trước dữ liệu RSC.
  useEffect(() => {
    if (pathname?.startsWith("/login")) return;
    const hrefs = [...NAV.map((n) => n.href), "/users"].filter((h) => h !== pathname);
    const run = async () => {
      if (process.env.NODE_ENV === "production") {
        hrefs.forEach((h) => router.prefetch(h));
        return;
      }
      // Bản dev TẮT router.prefetch. Gọi thẳng từng trang, LẦN LƯỢT (không
      // song song — tránh dồn việc biên dịch làm chậm trang đang xem), để dev
      // server biên dịch sẵn trước khi người dùng bấm.
      for (const h of hrefs) {
        try {
          await fetch(h, { credentials: "include", headers: { "x-warmup": "1" } });
        } catch {
          /* làm nóng hỏng thì thôi — trang vẫn mở bình thường khi bấm */
        }
      }
    };
    const id = typeof window !== "undefined" && "requestIdleCallback" in window
      ? window.requestIdleCallback(run, { timeout: 2000 })
      : setTimeout(run, 300);
    return () => {
      if (typeof window !== "undefined" && "cancelIdleCallback" in window) window.cancelIdleCallback(id);
      else clearTimeout(id);
    };
    // Chỉ chạy một lần mỗi phiên — prefetch lặp lại không cần thiết.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  const platformOnly = user?.is_platform_admin && !user.tenant_active;
  const redirectCompany = platformOnly && !isLogin && pathname !== "/companies";
  useEffect(() => {
    if (redirectCompany) router.replace("/companies");
  }, [redirectCompany, router]);
  const nav = platformOnly ? [] : [...NAV];
  if (user?.is_platform_admin) nav.unshift({ href: "/companies", label: "Quản lý công ty", icon: "▦" });
  if (redirectCompany) return <p>Đang mở trang quản lý công ty…</p>;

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
      {/* Thanh tiến trình mảnh ở đỉnh, KHÔNG chặn màn hình. Trước đây là một
          lớp phủ trắng toàn màn hình + vòng xoay: kể cả trang mở trong 100ms
          cũng tạo cảm giác "đứng". Giờ trang cũ vẫn dùng được trong lúc chờ. */}
      {pendingHref && (
        <div role="status" aria-live="polite" aria-label={`Đang mở ${getPageTitle(pendingHref)}`}
          className="pointer-events-none fixed inset-x-0 top-0 z-[100] h-0.5 overflow-hidden bg-teal-600/15">
          <div className="h-full w-1/3 animate-nav-progress rounded-full bg-teal-600" />
        </div>
      )}
      {/* ── Desktop Sidebar ─────────────────────────────────────── */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[var(--sidebar-w)] flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex flex-1 flex-col gap-2 overflow-y-auto px-3 py-5">
          <SidebarBrand />

          <div className="px-3 pb-1 pt-3 text-xs font-semibold text-slate-500">
            Navigation
          </div>
          <nav className="flex flex-col gap-1">
            {nav.map((item) => {
              const active = (pendingHref ?? pathname)?.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={(event) => navigate(event, item.href)}
                  aria-busy={pendingHref === item.href}
                  className={`group flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition-all duration-200 ${active
                    ? "nav-active"
                    : "text-slate-700 hover:bg-slate-100 hover:text-slate-950"
                    }`}
                >
                  <span className={`transition-colors ${active ? "text-teal-600" : "text-slate-500 group-hover:text-slate-700"}`}>
                    {item.icon}
                  </span>
                  {item.label}
                </Link>
              );
            })}
            <AdminNavigation role={user?.tenant_active ? user.role : null} onNavigate={navigate} />
          </nav>
        </div>

        <div className="px-3 pb-5">
          <Link
            href="/gioi-thieu"
            className="mx-2 mb-1 flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-950"
          >
            <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" />
              <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
              <path d="M12 17h.01" />
            </svg>
            Giới thiệu &amp; Hướng dẫn
          </Link>
          {!platformOnly && <AIStatus />}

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
                {nav.map((item) => {
                  const active = (pendingHref ?? pathname)?.startsWith(item.href);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={(event) => navigate(event, item.href, true)}
                      aria-busy={pendingHref === item.href}
                      className={`group flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition-all ${active ? "nav-active" : "text-slate-700 hover:bg-slate-100 hover:text-slate-950"
                        }`}
                    >
                      <span className={active ? "text-teal-600" : "text-slate-500"}>{item.icon}</span>
                      {item.label}
                    </Link>
                  );
                })}
                <AdminNavigation role={user?.tenant_active ? user.role : null} onNavigate={(event, href) => navigate(event, href, true)} />
              </nav>
            </div>
            <div className="px-3 pb-5">
              <Link
                href="/gioi-thieu"
                onClick={() => setMobileOpen(false)}
                className="mx-2 mb-1 flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-950"
              >
                <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10" />
                  <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
                  <path d="M12 17h.01" />
                </svg>
                Giới thiệu &amp; Hướng dẫn
              </Link>
              {!platformOnly && <AIStatus />}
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
                <div className="text-xs text-slate-500">AI Event Search</div>
                <h1 className="font-display text-[17px] font-semibold tracking-apple-tight text-slate-950 sm:text-lg">{pageTitle}</h1>
              </div>
            </div>

            {/* Mobile nav pills */}
            <div className="flex gap-1.5 lg:hidden">
              {nav.slice(0, 2).map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={(event) => navigate(event, item.href)}
                  className={`rounded-full px-2.5 py-1.5 text-[11px] transition ${pathname?.startsWith(item.href)
                    ? "bg-teal-50 text-teal-800 border border-teal-200"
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
        <main id="main-content" className="px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
