"use client";

import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";

function CustomTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass rounded-xl px-3 py-2.5 text-xs min-w-[140px]">
      <div className="font-semibold text-slate-200 mb-1.5">{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full" style={{ background: p.color }} />
            <span className="text-slate-400 capitalize">{p.dataKey}</span>
          </div>
          <span className="font-medium text-slate-200">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

const LAYERS = [
  { key: "auth",    label: "Auth",    color: "#a78bfa" },
  { key: "process", label: "Process", color: "#60a5fa" },
  { key: "network", label: "Network", color: "#22d3ee" },
  { key: "dns",     label: "DNS",     color: "#34d399" },
  { key: "finding", label: "Finding", color: "#f472b6" },
];

export function TimelineChart({ data }) {
  return (
    <div className="glass rounded-2xl p-5 animate-slide-up">
      <h3 className="text-sm font-semibold text-slate-200">Event Timeline</h3>
      <p className="mt-0.5 text-[11px] text-slate-500">24-hour event volume by OCSF class</p>

      <div className="mt-4 h-[280px]">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 5, right: 5, left: -15, bottom: 0 }}>
            <defs>
              {LAYERS.map((l) => (
                <linearGradient key={l.key} id={`grad-${l.key}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={l.color} stopOpacity={0.3} />
                  <stop offset="100%" stopColor={l.color} stopOpacity={0.02} />
                </linearGradient>
              ))}
            </defs>
            <CartesianGrid
              strokeDasharray="3 3"
              stroke="hsla(215, 20%, 30%, 0.12)"
              vertical={false}
            />
            <XAxis
              dataKey="hour"
              tick={{ fill: "#64748b", fontSize: 10 }}
              tickLine={false}
              axisLine={false}
              interval={3}
            />
            <YAxis
              tick={{ fill: "#64748b", fontSize: 10 }}
              tickLine={false}
              axisLine={false}
              width={30}
            />
            <Tooltip content={<CustomTooltip />} />
            {LAYERS.map((l) => (
              <Area
                key={l.key}
                type="monotone"
                dataKey={l.key}
                stackId="1"
                stroke={l.color}
                strokeWidth={1.5}
                fill={`url(#grad-${l.key})`}
              />
            ))}
            <Legend
              iconType="circle"
              iconSize={6}
              wrapperStyle={{ fontSize: 11, color: "#94a3b8", paddingTop: 8 }}
              formatter={(val) => LAYERS.find((l) => l.key === val)?.label || val}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
