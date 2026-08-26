"use client";

import { useState } from "react";
import { auditRows } from "@/lib/mock-data";

/* ─── Latency Indicator ──────────────────────────────────────────── */
function LatencyBadge({ ms }) {
  let cls = "text-emerald-400 bg-emerald-400/[0.08]";
  if (ms > 5000) cls = "text-rose-400 bg-rose-400/[0.08]";
  else if (ms > 1000) cls = "text-amber-400 bg-amber-400/[0.08]";
  else if (ms > 500) cls = "text-yellow-300 bg-yellow-300/[0.06]";

  return (
    <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${cls}`}>
      {ms.toLocaleString()} ms
    </span>
  );
}

/* ─── Mode Badge ─────────────────────────────────────────────────── */
function ModeBadge({ mode }) {
  const styles = {
    AI:  "bg-cyan-400/[0.08] text-cyan-300 border-cyan-400/20",
    DSL: "bg-violet-400/[0.08] text-violet-300 border-violet-400/20",
    KQL: "bg-blue-400/[0.08] text-blue-300 border-blue-400/20",
  };
  return (
    <span className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${styles[mode] || styles.DSL}`}>
      {mode}
    </span>
  );
}

/* ─── Stats ──────────────────────────────────────────────────────── */
function StatPill({ label, value, color }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.015] px-4 py-3">
      <span className={`h-2 w-2 rounded-full ${color}`} />
      <div>
        <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-slate-500">{label}</div>
        <div className="text-sm font-bold text-slate-200">{value}</div>
      </div>
    </div>
  );
}

export default function AuditPage() {
  const [expandedId, setExpandedId] = useState(null);

  const totalQueries = auditRows.length;
  const avgLatency = Math.round(auditRows.reduce((s, r) => s + r.latency, 0) / totalQueries);
  const aiSuccessRate = Math.round(
    (auditRows.filter((r) => r.mode === "AI" && r.success).length /
      Math.max(auditRows.filter((r) => r.mode === "AI").length, 1)) *
      100
  );

  return (
    <div className="space-y-5">
      {/* ── Stats Bar ────────────────────────────────────────── */}
      <section className="grid gap-3 grid-cols-3 animate-fade-in">
        <StatPill label="Total Queries" value={totalQueries} color="bg-cyan-400" />
        <StatPill label="Avg Latency" value={`${avgLatency} ms`} color="bg-amber-400" />
        <StatPill label="AI Success Rate" value={`${aiSuccessRate}%`} color="bg-emerald-400" />
      </section>

      {/* ── Table ────────────────────────────────────────────── */}
      <section className="glass rounded-2xl p-5 animate-slide-up">
        <div>
          <h2 className="text-base font-semibold text-slate-100">Audit Log</h2>
          <p className="mt-1 text-[11px] text-slate-500">
            Complete history of prompts, DSL, latency, and results for every search query.
          </p>
        </div>

        <div className="mt-4 overflow-x-auto rounded-xl border border-white/[0.06]">
          <table className="w-full text-left text-[12px]">
            <thead>
              <tr className="border-b border-white/[0.06] bg-white/[0.02]">
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Time</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">User</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Mode</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Prompt</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Latency</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Results</th>
                <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Status</th>
              </tr>
            </thead>
            <tbody>
              {auditRows.map((row) => (
                <>
                  <tr
                    key={row.id}
                    onClick={() => setExpandedId(expandedId === row.id ? null : row.id)}
                    className="border-t border-white/[0.04] cursor-pointer table-row-hover transition-colors"
                  >
                    <td className="px-3 py-2.5 text-slate-500 tabular-nums whitespace-nowrap">
                      {new Date(row.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">{row.user}</td>
                    <td className="px-3 py-2.5"><ModeBadge mode={row.mode} /></td>
                    <td className="px-3 py-2.5 text-slate-300 max-w-[260px] truncate">{row.prompt}</td>
                    <td className="px-3 py-2.5"><LatencyBadge ms={row.latency} /></td>
                    <td className="px-3 py-2.5">
                      <span className="inline-flex items-center rounded-md bg-cyan-400/[0.06] px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300 tabular-nums">
                        {row.resultCount}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      {row.success ? (
                        <span className="inline-flex items-center gap-1 text-[10px] text-emerald-400">
                          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />OK
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[10px] text-rose-400">
                          <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />Failed
                        </span>
                      )}
                    </td>
                  </tr>
                  {expandedId === row.id && (
                    <tr key={`exp-${row.id}`} className="animate-fade-in">
                      <td colSpan={7} className="px-3 py-3 border-t border-white/[0.04]">
                        <div className="rounded-xl border border-white/[0.06] bg-white/[0.01] p-4">
                          <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500 mb-2">
                            Generated DSL
                          </div>
                          {row.dsl ? (
                            <pre className="font-mono text-[11px] text-slate-400 leading-relaxed whitespace-pre-wrap break-all">
                              {row.dsl}
                            </pre>
                          ) : (
                            <p className="text-[11px] text-slate-600 italic">No DSL generated — query failed before DSL creation.</p>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
