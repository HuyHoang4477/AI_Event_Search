"use client";

import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer, Legend } from "recharts";
import { SEVERITY_MAP } from "@/lib/mock-data";

const SEVERITY_COLORS = {
  5: "#ef4444",
  4: "#f97316",
  3: "#eab308",
  2: "#3b82f6",
  1: "#22c55e",
  0: "#64748b",
};

function CustomTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0];
  return (
    <div className="glass rounded-xl px-3 py-2 text-xs">
      <div className="font-medium">{d.name}</div>
      <div className="mt-0.5 text-slate-400">{d.value} events</div>
    </div>
  );
}

function CustomLegend({ payload }) {
  return (
    <div className="flex flex-wrap justify-center gap-x-4 gap-y-1 mt-2">
      {payload?.map((entry) => (
        <div key={entry.value} className="flex items-center gap-1.5 text-[11px] text-slate-400">
          <span className="h-2 w-2 rounded-full" style={{ background: entry.color }} />
          {entry.value}
        </div>
      ))}
    </div>
  );
}

export function SeverityChart({ data }) {
  const chartData = data.map((d) => ({
    ...d,
    color: SEVERITY_COLORS[d.severity_id] || "#64748b",
  }));

  return (
    <div className="glass rounded-2xl p-5 animate-slide-up">
      <h3 className="text-sm font-semibold text-slate-200">Severity Distribution</h3>
      <p className="mt-0.5 text-[11px] text-slate-500">OCSF severity_id breakdown</p>

      <div className="mt-4 h-[260px]">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={chartData}
              dataKey="value"
              nameKey="name"
              cx="50%"
              cy="45%"
              innerRadius={55}
              outerRadius={90}
              paddingAngle={3}
              stroke="none"
            >
              {chartData.map((entry, i) => (
                <Cell key={i} fill={entry.color} />
              ))}
            </Pie>
            <Tooltip content={<CustomTooltip />} />
            <Legend content={<CustomLegend />} />
          </PieChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
