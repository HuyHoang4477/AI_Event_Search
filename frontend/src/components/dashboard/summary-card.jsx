export function SummaryCard({ label, value, icon, change, up, index = 0 }) {
  const colorMap = {
    events:   "from-cyan-500/20 to-cyan-400/5",
    alerts:   "from-amber-500/20 to-amber-400/5",
    users:    "from-violet-500/20 to-violet-400/5",
    shield:   "from-rose-500/20 to-rose-400/5",
    category: "from-blue-500/20 to-blue-400/5",
    sources:  "from-emerald-500/20 to-emerald-400/5",
  };

  const iconColorMap = {
    events:   "text-cyan-400",
    alerts:   "text-amber-400",
    users:    "text-violet-400",
    shield:   "text-rose-400",
    category: "text-blue-400",
    sources:  "text-emerald-400",
  };

  const icons = {
    events: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <polyline points="22 12 18 12 15 21 9 3 6 12 2 12" />
      </svg>
    ),
    alerts: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
        <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
      </svg>
    ),
    users: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2" /><circle cx="9" cy="7" r="4" />
        <path d="M23 21v-2a4 4 0 00-3-3.87" /><path d="M16 3.13a4 4 0 010 7.75" />
      </svg>
    ),
    shield: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        <line x1="15" y1="9" x2="9" y2="15" /><line x1="9" y1="9" x2="15" y2="15" />
      </svg>
    ),
    category: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="3" y="3" width="7" height="7" /><rect x="14" y="3" width="7" height="7" />
        <rect x="14" y="14" width="7" height="7" /><rect x="3" y="14" width="7" height="7" />
      </svg>
    ),
    sources: (
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <ellipse cx="12" cy="5" rx="9" ry="3" /><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
        <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
      </svg>
    ),
  };

  const gradient = colorMap[icon] || colorMap.events;
  const iconColor = iconColorMap[icon] || iconColorMap.events;
  const IconEl = icons[icon] || icons.events;

  return (
    <div className={`glass rounded-2xl p-4 animate-slide-up delay-${index + 1} group relative overflow-hidden`}>
      {/* Gradient accent at top */}
      <div className={`absolute inset-x-0 top-0 h-[2px] bg-gradient-to-r ${gradient} opacity-80`} />

      <div className="flex items-start justify-between">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">{label}</div>
          <div className="mt-2 text-2xl font-bold tracking-tight">{value}</div>
        </div>
        <div className={`flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br ${gradient} ${iconColor}`}>
          {IconEl}
        </div>
      </div>

      {change && (
        <div className="mt-3 flex items-center gap-1.5 text-[11px]">
          {up !== null && (
            <span className={up ? "text-emerald-400" : "text-rose-400"}>
              {up ? "↑" : "↓"}
            </span>
          )}
          <span className={`${up === true ? "text-emerald-400" : up === false ? "text-rose-400" : "text-slate-500"}`}>
            {change}
          </span>
          <span className="text-slate-600">vs last 24h</span>
        </div>
      )}
    </div>
  );
}
