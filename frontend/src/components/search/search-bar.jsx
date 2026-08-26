"use client";

import { useState } from "react";
import { searchWithFallback } from "@/lib/api/aiSearch";

const MODES = [
  { key: "AI", label: "AI Search", desc: "Natural language → DSL" },
  { key: "DSL", label: "DSL", desc: "Elasticsearch DSL" },
  { key: "KQL", label: "KQL", desc: "Kibana Query Language" },
];

const STATUS_STYLES = {
  ready:   "text-slate-500",
  loading: "text-cyan-400",
  success: "text-emerald-400",
  error:   "text-rose-400",
  fallback:"text-amber-400",
};

export function SearchBar() {
  const [mode, setMode] = useState("AI");
  const [prompt, setPrompt] = useState("Find suspicious PowerShell execution by user alice in the last 24h");
  const [dsl, setDsl] = useState('{\n  "query": {\n    "bool": {\n      "must": [\n        { "match": { "process.name": "powershell.exe" } },\n        { "match": { "actor.user.name": "alice@CORP" } },\n        { "range": { "time": { "gte": "now-24h" } } }\n      ]\n    }\n  }\n}');
  const [status, setStatus] = useState("ready");
  const [statusMsg, setStatusMsg] = useState("Ready");
  const [fallback, setFallback] = useState(false);

  async function onSearch() {
    if (mode === "AI") {
      setStatus("loading");
      setStatusMsg("Calling AI Service...");
      setFallback(false);

      const res = await searchWithFallback(prompt);

      if (res.mode === "FALLBACK") {
        setStatus("fallback");
        setStatusMsg("AI unavailable — switched to manual DSL mode");
        setMode("DSL");
        setFallback(true);
      } else {
        setDsl(res.dsl ?? dsl);
        setStatus("success");
        setStatusMsg("AI Search completed");
      }
      return;
    }

    setStatus("success");
    setStatusMsg(`${mode} Search executed`);
  }

  function copyDSL() {
    navigator.clipboard?.writeText(dsl);
    setStatusMsg("DSL copied to clipboard");
    setTimeout(() => setStatusMsg(status === "success" ? "AI Search completed" : "Ready"), 1500);
  }

  return (
    <section className="glass rounded-2xl p-5 animate-slide-up">
      {/* ── Header ────────────────────────────────────────────── */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100">Investigation Search</h2>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
            NL → Elasticsearch DSL via OCSF-trained model. Graceful fallback to manual DSL/KQL.
          </p>
        </div>

        {/* Mode toggle */}
        <div className="flex rounded-xl border border-white/[0.08] bg-white/[0.02] p-1 text-[11px]">
          {MODES.map((m) => (
            <button
              key={m.key}
              onClick={() => { setMode(m.key); setFallback(false); }}
              className={`relative rounded-lg px-3.5 py-1.5 font-medium transition-all duration-200 ${
                mode === m.key
                  ? "bg-cyan-400/10 text-cyan-300 shadow-sm"
                  : "text-slate-500 hover:text-slate-300"
              }`}
              title={m.desc}
            >
              {m.key === "AI" && (
                <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-emerald-400 align-middle animate-pulse-dot" />
              )}
              {m.label}
            </button>
          ))}
        </div>
      </div>

      {/* ── Fallback Banner ──────────────────────────────────── */}
      {fallback && (
        <div className="mt-4 flex items-center gap-2 rounded-xl border border-amber-400/20 bg-amber-400/[0.06] px-4 py-2.5 text-[12px] text-amber-300 animate-fade-in">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
            <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
          </svg>
          <span>AI Service đang gián đoạn — hệ thống đã chuyển sang DSL Search thủ công.</span>
        </div>
      )}

      {/* ── Prompt & DSL ─────────────────────────────────────── */}
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <label className="space-y-2">
          <div className="flex items-center gap-2">
            <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
              Original Prompt
            </div>
            {mode === "AI" && (
              <span className="rounded-md bg-cyan-400/[0.08] px-1.5 py-0.5 text-[9px] font-semibold text-cyan-400">
                NL INPUT
              </span>
            )}
          </div>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={6}
            placeholder="Describe what you're looking for..."
            className="w-full rounded-xl border border-white/[0.08] bg-white/[0.02] p-4 text-[13px] text-slate-200 placeholder:text-slate-600 outline-none transition-all focus:border-cyan-400/30 focus:bg-white/[0.03] focus:shadow-[0_0_0_3px_hsla(174,96%,45%,0.08)] resize-none"
          />
        </label>

        <label className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
                Generated DSL
              </div>
              <span className="rounded-md bg-violet-400/[0.08] px-1.5 py-0.5 text-[9px] font-semibold text-violet-400">
                OCSF SCHEMA
              </span>
            </div>
            <button
              onClick={copyDSL}
              className="rounded-lg border border-white/[0.06] px-2 py-1 text-[10px] text-slate-500 hover:text-slate-300 hover:border-white/[0.12] transition"
              title="Copy DSL"
            >
              Copy
            </button>
          </div>
          <textarea
            value={dsl}
            onChange={(e) => setDsl(e.target.value)}
            rows={6}
            className="font-mono w-full rounded-xl border border-white/[0.08] bg-white/[0.02] p-4 text-[12px] text-slate-300 outline-none transition-all focus:border-cyan-400/30 focus:bg-white/[0.03] focus:shadow-[0_0_0_3px_hsla(174,96%,45%,0.08)] resize-none"
          />
        </label>
      </div>

      {/* ── Actions ──────────────────────────────────────────── */}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          onClick={onSearch}
          className="group relative inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-cyan-400 px-5 py-2.5 text-[13px] font-semibold text-slate-950 transition-all hover:from-cyan-400 hover:to-cyan-300 hover:shadow-[0_0_20px_hsla(174,96%,45%,0.25)] active:scale-[0.98]"
        >
          {status === "loading" ? (
            <span className="flex items-center gap-2">
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-900/30 border-t-slate-900" />
              Searching...
            </span>
          ) : (
            <>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="11" cy="11" r="7" /><line x1="16.5" y1="16.5" x2="21" y2="21" />
              </svg>
              Run Search
            </>
          )}
        </button>

        <div className={`flex items-center gap-1.5 text-[12px] ${STATUS_STYLES[status]}`}>
          {status === "loading" && <span className="h-1.5 w-1.5 rounded-full bg-cyan-400 animate-pulse-dot" />}
          {status === "success" && <span className="text-emerald-400">✓</span>}
          {status === "error" && <span className="text-rose-400">✕</span>}
          {status === "fallback" && <span className="text-amber-400">⚠</span>}
          {statusMsg}
        </div>
      </div>
    </section>
  );
}
