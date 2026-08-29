"use client";

import {
  dashboardStats,
  mockEvents,
  severityDistribution,
  categoryDistribution,
  timelineData,
  topIPs,
  topUsers,
  topHosts,
  SEVERITY_MAP,
} from "@/lib/mock-data";
import { SummaryCard } from "@/components/dashboard/summary-card";
import { SeverityChart } from "@/components/dashboard/severity-chart";
import { TimelineChart } from "@/components/dashboard/timeline-chart";
import { CategoryChart } from "@/components/dashboard/category-chart";
import { TopEntities } from "@/components/dashboard/top-entities";
import Link from "next/link";

/* ─── Severity badge helper ──────────────────────────────────────── */
function sevClass(id) {
  const map = { 5: "severity-critical", 4: "severity-high", 3: "severity-medium", 2: "severity-low", 1: "severity-info", 0: "severity-unknown" };
  return map[id] || map[0];
}

export default function DashboardPage() {
  // take 6 most recent events
  const recentEvents = [...mockEvents].sort((a, b) => b.time - a.time).slice(0, 6);

  return (
    <div className="space-y-6">
      {/* ── Summary Cards ────────────────────────────────────────── */}
      <section className="grid gap-3 grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {dashboardStats.map((stat, i) => (
          <SummaryCard
            key={stat.label}
            label={stat.label}
            value={stat.value}
            icon={stat.icon}
            change={stat.change}
            up={stat.up}
            index={i}
          />
        ))}
      </section>

      {/* ── Charts Row 1: Timeline (full width) ─────────────────── */}
      <section>
        <TimelineChart data={timelineData} />
      </section>

      {/* ── Charts Row 2: Severity + Category + Top Entities ─────── */}
      <section className="grid gap-4 lg:grid-cols-3">
        <SeverityChart data={severityDistribution} />
        <CategoryChart data={categoryDistribution} />
        <TopEntities ips={topIPs} users={topUsers} hosts={topHosts} />
      </section>

      {/* ── Recent Alerts Timeline ───────────────────────────────── */}
      <section className="glass rounded-2xl p-5 animate-slide-up">
        <div className="flex items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-200">Recent Events</h3>
            <p className="mt-0.5 text-[11px] text-slate-500">Latest OCSF-normalized events across all sources</p>
          </div>
          <Link
            href="/search"
            className="rounded-lg border border-white/[0.08] px-3 py-1.5 text-[11px] text-slate-400 hover:border-cyan-300/20 hover:text-cyan-300 transition"
          >
            View All →
          </Link>
        </div>

        <div className="space-y-2">
          {recentEvents.map((event) => {
            const sev = SEVERITY_MAP[event.severity_id] || SEVERITY_MAP[0];
            return (
              <Link
                key={event.id}
                href={`/events/${event.id}`}
                className="group flex items-start gap-3 rounded-xl border border-white/[0.04] bg-white/[0.015] p-3.5 transition-all hover:border-white/[0.08] hover:bg-white/[0.03]"
              >
                {/* Severity dot */}
                <div className="mt-1.5 flex-shrink-0">
                  <span
                    className="block h-2.5 w-2.5 rounded-full"
                    style={{ background: sev.color, boxShadow: `0 0 8px ${sev.color}40` }}
                  />
                </div>

                {/* Content */}
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-[12px]">
                    <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${sevClass(event.severity_id)}`}>
                      {event.severity}
                    </span>
                    <span className="rounded-md bg-white/[0.04] px-1.5 py-0.5 text-[10px] font-medium text-slate-400">
                      {event.class_name}
                    </span>
                    <span className="text-slate-600">·</span>
                    <span className="text-slate-500">{new Date(event.time).toLocaleString()}</span>
                  </div>
                  <p className="mt-1 text-[12px] leading-relaxed text-slate-300 group-hover:text-slate-200 transition-colors truncate">
                    {event.message}
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-2 text-[10px] text-slate-500">
                    {event.actor?.user?.name && (
                      <span>Actor: <span className="text-slate-400 font-mono">{event.actor.user.name}</span></span>
                    )}
                    {event.src_endpoint?.hostname && (
                      <span>Src: <span className="text-slate-400 font-mono">{event.src_endpoint.hostname}</span></span>
                    )}
                    {event.dst_endpoint?.hostname && (
                      <span>Dst: <span className="text-slate-400 font-mono">{event.dst_endpoint.hostname}</span></span>
                    )}
                  </div>
                </div>

                {/* Arrow */}
                <span className="mt-2 text-slate-600 group-hover:text-cyan-400 transition-colors flex-shrink-0">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="9 18 15 12 9 6" />
                  </svg>
                </span>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
