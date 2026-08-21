"use client";

import { useState } from "react";
import { searchWithFallback } from "@/lib/api/aiSearch";

export function SearchBar() {
  const [mode, setMode] = useState("AI");
  const [prompt, setPrompt] = useState("Find suspicious PowerShell execution by user alice");
  const [dsl, setDsl] = useState("process.name:powershell.exe AND user.name:alice");
  const [status, setStatus] = useState("Ready");

  async function onSearch() {
    if (mode === "AI") {
      setStatus("Calling AI Search...");
      const res = await searchWithFallback(prompt);
      if (res.mode === "FALLBACK") {
        setStatus("AI unavailable, switched to manual DSL mode");
        setMode("DSL");
      } else {
        setDsl(res.dsl ?? "");
        setStatus("AI Search completed");
      }
      return;
    }

    setStatus(`${mode} Search executed`);
  }

  return (
    <section className="glass rounded-3xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">AI Search</h2>
          <p className="mt-1 text-sm text-slate-300">
            Keep the original prompt visible, and use DSL/KQL when AI is interrupted.
          </p>
        </div>
        <div className="flex gap-2 rounded-full border border-white/10 bg-white/5 p-1 text-sm">
          {["AI", "DSL", "KQL"].map((item) => (
            <button
              key={item}
              onClick={() => setMode(item)}
              className={`rounded-full px-4 py-2 transition ${mode === item ? "bg-cyan-400/15 text-cyan-200" : "text-slate-300"}`}
            >
              {item}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <label className="space-y-2">
          <div className="text-xs uppercase tracking-[0.2em] text-slate-400">Original prompt</div>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={5}
            className="w-full rounded-2xl border border-white/10 bg-slate-950/70 p-4 text-sm outline-none focus:border-cyan-300/50"
          />
        </label>
        <label className="space-y-2">
          <div className="text-xs uppercase tracking-[0.2em] text-slate-400">Generated DSL</div>
          <textarea
            value={dsl}
            onChange={(e) => setDsl(e.target.value)}
            rows={5}
            className="mono w-full rounded-2xl border border-white/10 bg-slate-950/70 p-4 text-sm outline-none focus:border-cyan-300/50"
          />
        </label>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          onClick={onSearch}
          className="rounded-full bg-cyan-400 px-5 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-300"
        >
          Run Search
        </button>
        <span className="text-sm text-slate-300">{status}</span>
      </div>
    </section>
  );
}
