"use client";

import { useState } from "react";

const TABS = [
  { key: "ips", label: "Top IPs" },
  { key: "users", label: "Top Users" },
  { key: "hosts", label: "Top Hosts" },
];

const TAB_COLORS = {
  ips: "#22d3ee",
  users: "#a78bfa",
  hosts: "#60a5fa",
};

export function TopEntities({ ips, users, hosts }) {
  const [tab, setTab] = useState("ips");
  const dataMap = { ips, users, hosts };
  const items = dataMap[tab] || [];
  const max = Math.max(...items.map((i) => i.value), 1);
  const color = TAB_COLORS[tab];

  return (
    <div className="glass rounded-2xl p-5 animate-slide-up">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-200">Top Entities</h3>
          <p className="mt-0.5 text-[11px] text-slate-500">Most active OCSF actors & endpoints</p>
        </div>
        <div className="flex rounded-lg border border-white/[0.08] bg-white/[0.02] p-0.5 text-[11px]">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`rounded-md px-2.5 py-1 transition-all ${
                tab === t.key
                  ? "bg-white/[0.08] text-white font-medium"
                  : "text-slate-500 hover:text-slate-300"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-5 space-y-3">
        {items.map((item, i) => (
          <div key={item.name} className="group">
            <div className="mb-1.5 flex items-center justify-between text-[12px]">
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 items-center justify-center rounded-md bg-white/[0.04] text-[10px] font-bold text-slate-500">
                  {i + 1}
                </span>
                <span className="font-mono text-slate-300 group-hover:text-white transition-colors">
                  {item.name}
                </span>
              </div>
              <span className="font-semibold tabular-nums" style={{ color }}>
                {item.value}
              </span>
            </div>
            <div className="h-1.5 rounded-full bg-white/[0.04] overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-700 ease-out"
                style={{
                  width: `${(item.value / max) * 100}%`,
                  background: `linear-gradient(90deg, ${color}cc, ${color}66)`,
                }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
