"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/search", label: "Search" },
  { href: "/audit", label: "Audit" },
  { href: "/login", label: "Login" }
];

export function AppShell({ children }) {
  const pathname = usePathname();

  return (
    <div className="min-h-screen text-slate-100">
      <div className="mx-auto flex min-h-screen max-w-7xl gap-6 px-4 py-4 sm:px-6 lg:px-8">
        <aside className="glass hidden w-64 shrink-0 rounded-3xl p-5 lg:block">
          <div className="mb-8">
            <div className="text-xs uppercase tracking-[0.3em] text-cyan-300/80">SOC Platform</div>
            <div className="mt-2 text-2xl font-semibold">AI Event Search</div>
            <p className="mt-2 text-sm text-slate-300">
              AI-assisted investigation, DSL/KQL fallback, dashboards, and audit visibility.
            </p>
          </div>
          <nav className="space-y-2">
            {NAV.map((item) => {
              const active = pathname?.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`block rounded-2xl px-4 py-3 text-sm transition ${
                    active ? "bg-cyan-400/15 text-cyan-200" : "text-slate-300 hover:bg-white/5 hover:text-white"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </aside>

        <main className="flex-1">
          <header className="glass mb-6 rounded-3xl px-5 py-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-xs uppercase tracking-[0.28em] text-cyan-300/80">AI Event Search Platform</div>
                <h1 className="mt-1 text-xl font-semibold">Investigation workspace</h1>
              </div>
              <div className="flex gap-2 text-xs">
                {NAV.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`rounded-full border px-3 py-2 transition ${
                      pathname?.startsWith(item.href)
                        ? "border-cyan-300/40 bg-cyan-300/10 text-cyan-100"
                        : "border-white/10 text-slate-300 hover:border-white/20 hover:text-white"
                    }`}
                  >
                    {item.label}
                  </Link>
                ))}
              </div>
            </div>
          </header>

          {children}
        </main>
      </div>
    </div>
  );
}
