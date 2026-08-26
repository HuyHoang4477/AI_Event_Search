"use client";

import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Cell,
} from "recharts";

function CustomTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0];
  return (
    <div className="glass rounded-xl px-3 py-2 text-xs">
      <div className="font-medium text-slate-200">{d.payload.name}</div>
      <div className="mt-0.5 text-slate-400">{d.value} events</div>
    </div>
  );
}

export function CategoryChart({ data }) {
  return (
    <div className="glass rounded-2xl p-5 animate-slide-up">
      <h3 className="text-sm font-semibold text-slate-200">OCSF Category Distribution</h3>
      <p className="mt-0.5 text-[11px] text-slate-500">Events grouped by category_uid</p>

      <div className="mt-4 h-[220px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            layout="vertical"
            margin={{ top: 5, right: 10, left: 0, bottom: 0 }}
          >
            <CartesianGrid
              strokeDasharray="3 3"
              stroke="hsla(215, 20%, 30%, 0.12)"
              horizontal={false}
            />
            <XAxis
              type="number"
              tick={{ fill: "#64748b", fontSize: 10 }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              dataKey="name"
              type="category"
              tick={{ fill: "#94a3b8", fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              width={140}
            />
            <Tooltip content={<CustomTooltip />} cursor={{ fill: "hsla(215, 20%, 30%, 0.08)" }} />
            <Bar dataKey="value" radius={[0, 6, 6, 0]} barSize={20}>
              {data.map((entry, i) => (
                <Cell key={i} fill={entry.color} fillOpacity={0.8} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
