"use client";

import Link from "next/link";
import { exportToCSV } from "@/lib/csv";
import { mockEvents } from "@/lib/mock-data";

export function ResultsTable({ rows = mockEvents }) {
  return (
    <section className="glass rounded-3xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Search Results</h3>
          <p className="mt-1 text-sm text-slate-300">Sortable table placeholder with export support.</p>
        </div>
        <button
          onClick={() => exportToCSV(rows.map((row) => ({ ...row })), "events.csv")}
          className="rounded-full border border-white/10 px-4 py-2 text-sm text-slate-200 transition hover:border-cyan-300/40 hover:bg-cyan-400/10"
        >
          Export CSV
        </button>
      </div>

      <div className="mt-4 overflow-hidden rounded-2xl border border-white/10">
        <table className="w-full text-left text-sm">
          <thead className="bg-white/5 text-slate-300">
            <tr>
              <th className="px-4 py-3">Time</th>
              <th className="px-4 py-3">Severity</th>
              <th className="px-4 py-3">User</th>
              <th className="px-4 py-3">Host</th>
              <th className="px-4 py-3">Description</th>
              <th className="px-4 py-3">Detail</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className="border-t border-white/10">
                <td className="px-4 py-3 text-slate-300">{new Date(row.timestamp).toLocaleString()}</td>
                <td className="px-4 py-3">
                  <span className="rounded-full bg-cyan-400/10 px-3 py-1 text-xs text-cyan-200">{row.severity}</span>
                </td>
                <td className="px-4 py-3">{row.user}</td>
                <td className="px-4 py-3">{row.host}</td>
                <td className="px-4 py-3 text-slate-300">{row.description}</td>
                <td className="px-4 py-3">
                  <Link className="text-cyan-200 hover:text-cyan-100" href={`/events/${row.id}`}>
                    Open
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
