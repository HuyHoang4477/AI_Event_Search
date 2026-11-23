"use client";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

/**
 * Vẽ biểu đồ từ `run.chart`.
 *
 * Backend trả `chart.data` đã đúng hình dạng Recharts ăn trực tiếp, nên ở đây
 * KHÔNG có bước biến đổi dữ liệu nào. Và bước sinh `chart` bên backend cũng
 * không gọi AI — nó chỉ đọc ô `chart` trong phiếu truy vấn.
 *
 * Không có AI trong cả đường vẽ nghĩa là **không có biểu đồ bịa**.
 */

// Mau cho NEN SANG. Bang cu la mau neon (#22d3ee, #a78bfa...) — ruc tren nen
// toi nhung tren nen trang thi nhat va choi mat. Day la bang da ham do sang,
// van phan biet duoc khi in den trang va voi nguoi mu mau do-xanh.
// Màu hệ thống của Apple: xanh trước tiên, rồi các màu dễ phân biệt.
const COLORS = ["#0071E3", "#5E5CE6", "#C93400", "#248A3D", "#AF52DE", "#86868B"];

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass rounded-xl px-3 py-2.5 text-xs min-w-[140px]">
      <div className="mb-1.5 font-semibold text-slate-900">{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-1.5">
            <span
              className="h-2 w-2 rounded-full"
              style={{ background: p.color }}
            />
            <span className="text-slate-500">{p.dataKey}</span>
          </div>
          <span className="font-mono text-slate-900">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

export function ChartPanel({ chart, onPointClick }) {
  if (!chart?.data?.length) return null;

  const { type, xKey, yKeys = [], title, data } = chart;
  const axis = { stroke: "#86868B", fontSize: 11, tickLine: false };
  // Luoi phai RAT nhat: no la thu de doc bieu do, khong phai thu de nhin.
  const grid = <CartesianGrid strokeDasharray="3 3" stroke="#E8E8ED" vertical={false} />;

  // Bấm vào một cột/điểm -> mở ngăn đào sâu. Cảnh "bấm cột thấy 87 dòng log
  // thật" là cảnh chứng minh hệ thống dùng được thật, không chỉ đẹp.
  const handleClick = (state) => {
    const row = state?.activePayload?.[0]?.payload;
    if (row && onPointClick) onPointClick(row);
  };

  let body;
  if (type === "line") {
    body = (
      <LineChart data={data} onClick={handleClick}>
        {grid}
        <XAxis dataKey={xKey} {...axis} />
        <YAxis {...axis} />
        <Tooltip content={<ChartTooltip />} />
        {yKeys.map((k, i) => (
          <Line
            key={k}
            type="monotone"
            dataKey={k}
            stroke={COLORS[i % COLORS.length]}
            strokeWidth={2}
            dot={false}
          />
        ))}
      </LineChart>
    );
  } else if (type === "area") {
    body = (
      <AreaChart data={data} onClick={handleClick}>
        {grid}
        <XAxis dataKey={xKey} {...axis} />
        <YAxis {...axis} />
        <Tooltip content={<ChartTooltip />} />
        {yKeys.map((k, i) => (
          <Area
            key={k}
            type="monotone"
            dataKey={k}
            stroke={COLORS[i % COLORS.length]}
            fill={COLORS[i % COLORS.length]}
            fillOpacity={0.15}
          />
        ))}
      </AreaChart>
    );
  } else if (type === "pie") {
    body = (
      <PieChart>
        <Tooltip content={<ChartTooltip />} />
        <Pie
          data={data}
          dataKey={yKeys[0]}
          nameKey={xKey}
          outerRadius={95}
          onClick={(d) => onPointClick?.(d?.payload)}
        >
          {data.map((_, i) => (
            <Cell key={i} fill={COLORS[i % COLORS.length]} />
          ))}
        </Pie>
      </PieChart>
    );
  } else {
    body = (
      <BarChart data={data} onClick={handleClick}>
        {grid}
        <XAxis dataKey={xKey} {...axis} />
        <YAxis {...axis} />
        <Tooltip content={<ChartTooltip />} cursor={{ fill: "#0071E30D" }} />
        {yKeys.map((k, i) => (
          <Bar
            key={k}
            dataKey={k}
            fill={COLORS[i % COLORS.length]}
            radius={[4, 4, 0, 0]}
            cursor="pointer"
          />
        ))}
      </BarChart>
    );
  }

  return (
    <div className="rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-5">
      <div className="mb-3 flex items-center justify-between">
        <h4 className="font-display text-[17px] font-semibold tracking-apple-tight text-slate-950">{title}</h4>
        {onPointClick && (
          <span className="text-[11px] text-slate-500">
            bấm vào cột để xem log thật
          </span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={260}>
        {body}
      </ResponsiveContainer>
    </div>
  );
}
