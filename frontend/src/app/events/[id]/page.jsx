"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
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
    <span className={`inline-flex items-center rounded-lg px-2.5 py-1 text-[11px] font-semibold ${classMap[id] || classMap[0]}`}>
      {sev.label}
    </span>
  );
}

/* ─── Status Badge ───────────────────────────────────────────────── */
function StatusBadge({ status }) {
  const isSuccess = status === "Success";
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[11px] font-medium ${isSuccess ? "status-success" : "status-failure"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${isSuccess ? "bg-emerald-400" : "bg-rose-400"}`} />
      {status}
    </span>
  );
}

/* ─── Info Card ───────────────────────────────────────────────────── */
function InfoField({ label, value, mono = false }) {
  if (!value) return null;
  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.015] p-3.5">
      <div className="text-[9px] font-semibold uppercase tracking-[0.2em] text-slate-500">{label}</div>
      <div className={`mt-1.5 text-[13px] font-medium text-slate-200 ${mono ? "font-mono text-[12px]" : ""}`}>
        {value}
      </div>
    </div>
  );
}

/* ─── Section Card ───────────────────────────────────────────────── */
function Section({ title, icon, children }) {
  return (
    <div className="glass rounded-2xl p-5 animate-slide-up">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-200 mb-4">
        <span className="text-slate-500">{icon}</span>
        {title}
      </h3>
      {children}
    </div>
  );
}

/* ─── Page ────────────────────────────────────────────────────────── */
export default function EventDetailPage() {
  const params = useParams();
  const id = params?.id;
  const event = mockEvents.find((e) => e.id === id);
  const [showJson, setShowJson] = useState(false);

  if (!event) {
    return (
      <div className="glass rounded-2xl p-8 text-center animate-fade-in">
        <div className="text-4xl mb-3">🔍</div>
        <h2 className="text-lg font-semibold text-slate-200">Event not found</h2>
        <p className="mt-1 text-sm text-slate-500">No event with ID "{id}" exists.</p>
        <Link href="/search" className="mt-4 inline-flex items-center gap-1 rounded-xl bg-cyan-400/10 px-4 py-2 text-sm text-cyan-300 hover:bg-cyan-400/20 transition">
          ← Back to Search
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-5 animate-fade-in">
      {/* ── Breadcrumb ───────────────────────────────────────── */}
      <nav className="flex items-center gap-1.5 text-[11px] text-slate-500">
        <Link href="/dashboard" className="hover:text-slate-300 transition">Dashboard</Link>
        <span>›</span>
        <Link href="/search" className="hover:text-slate-300 transition">Search</Link>
        <span>›</span>
        <span className="text-slate-400">{event.id}</span>
      </nav>

      {/* ── Header ───────────────────────────────────────────── */}
      <div className="glass rounded-2xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <SeverityBadge id={event.severity_id} />
              <StatusBadge status={event.status} />
              <span className="rounded-lg bg-white/[0.04] px-2 py-0.5 text-[10px] font-medium text-slate-400">
                {event.class_name}
              </span>
              <span className="rounded-lg bg-white/[0.04] px-2 py-0.5 text-[10px] text-slate-500">
                {event.category_name}
              </span>
            </div>
            <h2 className="text-lg font-semibold text-slate-100">{event.message}</h2>
            <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
              <span>ID: <span className="font-mono text-slate-400">{event.id}</span></span>
              <span>·</span>
              <span>class_uid: <span className="font-mono text-slate-400">{event.class_uid}</span></span>
              <span>·</span>
              <span>{new Date(event.time).toLocaleString()}</span>
            </div>
          </div>
          <Link
            href="/search"
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/[0.08] px-3.5 py-2 text-[12px] text-slate-400 hover:border-cyan-300/20 hover:text-cyan-300 transition"
          >
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <polyline points="15 18 9 12 15 6" />
            </svg>
            Back to Search
          </Link>
        </div>
      </div>

      {/* ── OCSF Fields Grid ─────────────────────────────────── */}
      <div className="grid gap-4 md:grid-cols-2">
        {/* Actor */}
        <Section
          title="Actor"
          icon={
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2" /><circle cx="12" cy="7" r="4" />
            </svg>
          }
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <InfoField label="User Name" value={event.actor?.user?.name} mono />
            <InfoField label="User UID" value={event.actor?.user?.uid} mono />
            <InfoField label="Domain" value={event.actor?.user?.domain} mono />
            {event.auth_protocol && <InfoField label="Auth Protocol" value={event.auth_protocol} />}
            {event.logon_type && <InfoField label="Logon Type" value={event.logon_type} />}
            {event.auth_orientation && <InfoField label="LANL Orientation" value={event.auth_orientation} />}
          </div>
        </Section>

        {/* Endpoints */}
        <Section
          title="Endpoints"
          icon={
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <rect x="2" y="3" width="20" height="14" rx="2" /><line x1="8" y1="21" x2="16" y2="21" /><line x1="12" y1="17" x2="12" y2="21" />
            </svg>
          }
        >
          <div className="space-y-3">
            {event.src_endpoint?.ip && (
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-cyan-400/60 mb-2">Source Endpoint</div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <InfoField label="IP" value={event.src_endpoint.ip} mono />
                  <InfoField label="Hostname" value={event.src_endpoint.hostname} mono />
                  {event.src_endpoint.port && <InfoField label="Port" value={event.src_endpoint.port} mono />}
                </div>
              </div>
            )}
            {event.dst_endpoint?.ip && (
              <div className="mt-3 pt-3 border-t border-white/[0.04]">
                <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-violet-400/60 mb-2">Destination Endpoint</div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <InfoField label="IP" value={event.dst_endpoint.ip} mono />
                  <InfoField label="Hostname" value={event.dst_endpoint.hostname} mono />
                  {event.dst_endpoint.port && <InfoField label="Port" value={event.dst_endpoint.port} mono />}
                </div>
              </div>
            )}
          </div>
        </Section>

        {/* Process (if exists) */}
        {event.process && (
          <Section
            title="Process"
            icon={
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="4 17 10 11 4 5" /><line x1="12" y1="19" x2="20" y2="19" />
              </svg>
            }
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <InfoField label="Process Name" value={event.process.name} mono />
              <InfoField label="PID" value={event.process.pid} mono />
              {event.process.parent && (
                <>
                  <InfoField label="Parent Process" value={event.process.parent.name} mono />
                  <InfoField label="Parent PID" value={event.process.parent.pid} mono />
                </>
              )}
            </div>
            {event.process.cmd_line && (
              <div className="mt-3 rounded-xl border border-white/[0.06] bg-white/[0.015] p-3.5">
                <div className="text-[9px] font-semibold uppercase tracking-[0.2em] text-slate-500 mb-1.5">Command Line</div>
                <code className="font-mono text-[11px] text-amber-300/80 break-all leading-relaxed">{event.process.cmd_line}</code>
              </div>
            )}
          </Section>
        )}

        {/* Finding (if exists) */}
        {event.finding && (
          <Section
            title="Detection Finding"
            icon={
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
                <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
              </svg>
            }
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <InfoField label="Finding Title" value={event.finding.title} />
              <InfoField label="Finding UID" value={event.finding.uid} mono />
            </div>
            {event.finding.attacks?.length > 0 && (
              <div className="mt-3 space-y-2">
                <div className="text-[10px] font-semibold uppercase tracking-[0.15em] text-rose-400/60">MITRE ATT&CK</div>
                {event.finding.attacks.map((atk, i) => (
                  <div key={i} className="flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.015] p-3">
                    <span className="rounded-md bg-rose-400/10 px-2 py-0.5 text-[10px] font-bold text-rose-400">
                      {atk.technique}
                    </span>
                    <span className="text-[12px] text-slate-300">{atk.tactic}</span>
                    <span className="text-[10px] text-slate-600 ml-auto">v{atk.version}</span>
                  </div>
                ))}
              </div>
            )}
          </Section>
        )}

        {/* DNS (if exists) */}
        {event.dns && (
          <Section
            title="DNS Activity"
            icon={
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" /><line x1="2" y1="12" x2="22" y2="12" />
                <path d="M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10 15.3 15.3 0 014-10z" />
              </svg>
            }
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <InfoField label="Query" value={event.dns.query} mono />
              <InfoField label="Type" value={event.dns.type} />
              <InfoField label="Answer" value={event.dns.answer || "(empty)"} mono />
              <InfoField label="Response Code" value={event.dns.rcode} />
            </div>
          </Section>
        )}

        {/* Metadata */}
        <Section
          title="OCSF Metadata"
          icon={
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83 0 2 2 0 010-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 010-2.83 2 2 0 012.83 0l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 0 2 2 0 010 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z" />
            </svg>
          }
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <InfoField label="Product" value={event.metadata?.product?.name} />
            <InfoField label="Vendor" value={event.metadata?.product?.vendor_name} />
            <InfoField label="Version" value={event.metadata?.version} />
            <InfoField label="Activity" value={event.activity_name} />
          </div>
        </Section>
      </div>

      {/* ── Raw JSON ─────────────────────────────────────────── */}
      <div className="glass rounded-2xl p-5 animate-slide-up">
        <button
          onClick={() => setShowJson(!showJson)}
          className="flex items-center gap-2 text-sm font-semibold text-slate-300 hover:text-slate-100 transition"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
            className={`transition-transform ${showJson ? "rotate-90" : ""}`}
          >
            <polyline points="9 18 15 12 9 6" />
          </svg>
          Raw OCSF JSON
          <span className="text-[10px] font-normal text-slate-500">({JSON.stringify(event).length} bytes)</span>
        </button>
        {showJson && (
          <pre className="mt-4 rounded-xl border border-white/[0.06] bg-white/[0.01] p-4 font-mono text-[11px] text-slate-400 leading-relaxed overflow-x-auto max-h-[500px] animate-fade-in">
            {JSON.stringify(event, null, 2)}
          </pre>
        )}
      </div>
    </div>
  );
}
