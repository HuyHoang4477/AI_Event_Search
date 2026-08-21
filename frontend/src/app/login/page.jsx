"use client";

import { useState } from "react";

export default function LoginPage() {
  const [email, setEmail] = useState("analyst@example.com");
  const [password, setPassword] = useState("");

  return (
    <section className="mx-auto max-w-lg glass rounded-3xl p-6">
      <h2 className="text-2xl font-semibold">Login</h2>
      <p className="mt-2 text-sm text-slate-300">Bootstrap screen for future auth integration.</p>
      <div className="mt-6 space-y-4">
        <label className="block space-y-2">
          <div className="text-sm text-slate-300">Email</div>
          <input
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-2xl border border-white/10 bg-slate-950/70 px-4 py-3 outline-none focus:border-cyan-300/50"
          />
        </label>
        <label className="block space-y-2">
          <div className="text-sm text-slate-300">Password</div>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-2xl border border-white/10 bg-slate-950/70 px-4 py-3 outline-none focus:border-cyan-300/50"
          />
        </label>
        <button className="w-full rounded-full bg-cyan-400 px-5 py-3 font-semibold text-slate-950 transition hover:bg-cyan-300">
          Sign in
        </button>
      </div>
    </section>
  );
}
