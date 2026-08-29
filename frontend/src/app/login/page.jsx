"use client";

import { useState } from "react";

export default function LoginPage() {
  const [email, setEmail] = useState("analyst@corp.local");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  function onSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setTimeout(() => setLoading(false), 1500);
  }

  return (
    <div className="flex min-h-[70vh] items-center justify-center animate-fade-in">
      <section className="w-full max-w-md">
        {/* ── Branding ───────────────────────────────────────── */}
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400/20 to-violet-500/20 border border-cyan-400/15">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="hsl(174, 96%, 55%)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
            </svg>
          </div>
          <h2 className="text-2xl font-bold gradient-text">AI Event Search</h2>
          <p className="mt-2 text-[13px] text-slate-500">Sign in to access the SOC investigation platform.</p>
        </div>

        {/* ── Card ────────────────────────────────────────────── */}
        <form onSubmit={onSubmit} className="glass-glow rounded-2xl p-6 space-y-5">
          {/* Email */}
          <div className="space-y-2">
            <label className="text-[11px] font-semibold uppercase tracking-[0.15em] text-slate-500" htmlFor="login-email">
              Email
            </label>
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-600">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z" />
                  <polyline points="22,6 12,13 2,6" />
                </svg>
              </span>
              <input
                id="login-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-xl border border-white/[0.08] bg-white/[0.02] py-3 pl-10 pr-4 text-[13px] text-slate-200 placeholder:text-slate-600 outline-none transition-all focus:border-cyan-400/30 focus:bg-white/[0.03] focus:shadow-[0_0_0_3px_hsla(174,96%,45%,0.08)]"
                placeholder="analyst@corp.local"
              />
            </div>
          </div>

          {/* Password */}
          <div className="space-y-2">
            <label className="text-[11px] font-semibold uppercase tracking-[0.15em] text-slate-500" htmlFor="login-password">
              Password
            </label>
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-600">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                  <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                  <path d="M7 11V7a5 5 0 0110 0v4" />
                </svg>
              </span>
              <input
                id="login-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-xl border border-white/[0.08] bg-white/[0.02] py-3 pl-10 pr-4 text-[13px] text-slate-200 placeholder:text-slate-600 outline-none transition-all focus:border-cyan-400/30 focus:bg-white/[0.03] focus:shadow-[0_0_0_3px_hsla(174,96%,45%,0.08)]"
                placeholder="••••••••"
              />
            </div>
          </div>

          {/* Remember + Forgot */}
          <div className="flex items-center justify-between text-[11px]">
            <label className="flex items-center gap-2 text-slate-400 cursor-pointer">
              <input type="checkbox" className="h-3.5 w-3.5 rounded border-white/[0.15] bg-white/[0.03] accent-cyan-400" />
              Remember me
            </label>
            <button type="button" className="text-cyan-400/70 hover:text-cyan-300 transition">
              Forgot password?
            </button>
          </div>

          {/* Submit */}
          <button
            type="submit"
            disabled={loading}
            className="group w-full rounded-xl bg-gradient-to-r from-cyan-500 to-cyan-400 px-5 py-3 text-[13px] font-semibold text-slate-950 transition-all hover:from-cyan-400 hover:to-cyan-300 hover:shadow-[0_0_24px_hsla(174,96%,45%,0.25)] active:scale-[0.98] disabled:opacity-60"
          >
            {loading ? (
              <span className="flex items-center justify-center gap-2">
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-900/30 border-t-slate-900" />
                Signing in...
              </span>
            ) : (
              "Sign in"
            )}
          </button>

          {/* Divider */}
          <div className="relative">
            <div className="absolute inset-0 flex items-center">
              <div className="w-full border-t border-white/[0.06]" />
            </div>
            <div className="relative flex justify-center text-[10px]">
              <span className="bg-[hsl(222,47%,8%)] px-3 text-slate-600">or continue with</span>
            </div>
          </div>

          {/* SSO */}
          <button
            type="button"
            className="w-full rounded-xl border border-white/[0.08] bg-white/[0.02] px-5 py-2.5 text-[12px] text-slate-400 transition hover:border-white/[0.12] hover:bg-white/[0.04] hover:text-slate-300"
          >
            Enterprise SSO (SAML / OIDC)
          </button>
        </form>

        {/* Footer */}
        <p className="mt-6 text-center text-[11px] text-slate-600">
          Protected by enterprise security policies. Audit logging enabled.
        </p>
      </section>
    </div>
  );
}
