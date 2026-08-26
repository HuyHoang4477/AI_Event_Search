"use client";

import { useState } from "react";
import Link from "next/link";
import { exportToCSV } from "@/lib/csv";
import { mockEvents, SEVERITY_MAP } from "@/lib/mock-data";

/* ─── Severity Badge ─────────────────────────────────────────────── */
function SeverityBadge({ id }) {
  const classMap = {
    5: "severity-critical",
    4: "severity-high",
    3: "severity-medium",
    2: "severity-low",
    1: "severity-info",
    0: "severity-unknown",
  };
  const sev = SEVERITY_MAP[id] || SEVERITY_MAP[0];
  return (
    <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${classMap[id] || classMap[0]}`}>
      {sev.label}
    </span>
  );
}

/* ─── Status Badge ───────────────────────────────────────────────── */
function StatusBadge({ status }) {
  const isSuccess = status === "Success";
  return (
    <span className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-medium ${isSuccess ? "status-success" : "status-failure"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${isSuccess ? "bg-emerald-400" : "bg-rose-400"}`} />
      {status}
    </span>
  );
}

/* ─── Expandable JSON Row ────────────────────────────────────────── */
function ExpandedRow({ event }) {
  return (
    <tr className="animate-fade-in">
      <td colSpan={9} className="px-4 py-3 border-t border-white/[0.04]">
        <div className="rounded-xl border border-white/[0.06] bg-white/[0.01] p-4">
          <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500 mb-2">
            OCSF Raw Event JSON
          </div>
          <pre className="font-mono text-[11px] text-slate-400 leading-relaxed overflow-x-auto max-h-[300px]">
            {JSON.stringify(event, null, 2)}
          </pre>
        </div>
      </td>
    </tr>
  );
}

/* ─── Results Table ──────────────────────────────────────────────── */
export function ResultsTable({ rows = mockEvents }) {
  const [expandedId, setExpandedId] = useState(null);

  function toggleExpand(id) {
    setExpandedId(expandedId === id ? null : id);
  }

  // Flatten for CSV export
  function flattenForExport(events) {
    return events.map((e) => ({
      id: e.id,
      time: new Date(e.time).toISOString(),
      class_uid: e.class_uid,
      class_name: e.class_name,
      category_name: e.category_name,
      severity: e.severity,
      severity_id: e.severity_id,
      status: e.status,
      actor: e.actor?.user?.name || "",
      src_ip: e.src_endpoint?.ip || "",
      src_host: e.src_endpoint?.hostname || "",
      dst_ip: e.dst_endpoint?.ip || "",
      dst_host: e.dst_endpoint?.hostname || "",
      message: e.message,
      product: e.metadata?.product?.name || "",
    }));
  }

  return (
    <section className="glass rounded-2xl p-5 animate-slide-up">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-200">Search Results</h3>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {rows.length} events · OCSF normalized · click row to expand
          </p>
        </div>
        <button
          onClick={() => exportToCSV(flattenForExport(rows), "ocsf-events.csv")}
          className="inline-flex items-center gap-1.5 rounded-lg border border-white/[0.08] px-3 py-1.5 text-[11px] text-slate-400 transition hover:border-cyan-300/20 hover:text-cyan-300"
        >
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" />
            <polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" />
          </svg>
          Export CSV
        </button>
      </div>

      <div className="mt-4 overflow-x-auto rounded-xl border border-white/[0.06]">
        <table className="w-full text-left text-[12px]">
          <thead>
            <tr className="border-b border-white/[0.06] bg-white/[0.02]">
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Time</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Class</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Severity</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Actor</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Source EP</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Dest EP</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Status</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider">Message</th>
              <th className="px-3 py-2.5 font-semibold text-slate-500 text-[10px] uppercase tracking-wider w-16"></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <>
                <tr
                  key={row.id}
                  onClick={() => toggleExpand(row.id)}
                  className={`border-t border-white/[0.04] cursor-pointer transition-colors table-row-hover ${
                    expandedId === row.id ? "bg-white/[0.03]" : ""
                  }`}
                >
                  <td className="px-3 py-2.5 text-slate-400 whitespace-nowrap tabular-nums">
                    {new Date(row.time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="rounded-md bg-white/[0.04] px-1.5 py-0.5 text-[10px] font-medium text-slate-400 whitespace-nowrap">
                      {row.class_name}
                    </span>
                  </td>
                  <td className="px-3 py-2.5">
                    <SeverityBadge id={row.severity_id} />
                  </td>
                  <td className="px-3 py-2.5 font-mono text-slate-300 whitespace-nowrap">
                    {row.actor?.user?.name || "—"}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-slate-400 whitespace-nowrap text-[11px]">
                    {row.src_endpoint?.hostname || row.src_endpoint?.ip || "—"}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-slate-400 whitespace-nowrap text-[11px]">
                    {row.dst_endpoint?.hostname || row.dst_endpoint?.ip || "—"}
                  </td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={row.status} />
                  </td>
                  <td className="px-3 py-2.5 text-slate-400 max-w-[260px] truncate">
                    {row.message}
                  </td>
                  <td className="px-3 py-2.5">
                    <Link
                      href={`/events/${row.id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/[0.06] px-2 py-1 text-[10px] text-slate-500 hover:text-cyan-300 hover:border-cyan-400/20 transition"
                    >
                      Detail
                      <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                        <polyline points="9 18 15 12 9 6" />
                      </svg>
                    </Link>
                  </td>
                </tr>
                {expandedId === row.id && <ExpandedRow key={`exp-${row.id}`} event={row} />}
              </>
            ))}
          </tbody>
        </table>
      </div>

      {/* ── Pagination placeholder ───────────────────────────── */}
      <div className="mt-4 flex items-center justify-between text-[11px] text-slate-500">
        <span>Showing 1-{rows.length} of {rows.length} results</span>
        <div className="flex gap-1">
          <button className="rounded-lg border border-white/[0.06] px-2.5 py-1 hover:bg-white/[0.04] transition" disabled>
            Previous
          </button>
          <button className="rounded-lg border border-cyan-400/20 bg-cyan-400/[0.06] px-2.5 py-1 text-cyan-300">
            1
          </button>
          <button className="rounded-lg border border-white/[0.06] px-2.5 py-1 hover:bg-white/[0.04] transition" disabled>
            Next
          </button>
        </div>
      </div>
    </section>
  );
}
