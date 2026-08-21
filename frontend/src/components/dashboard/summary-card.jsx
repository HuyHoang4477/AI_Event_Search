export function SummaryCard({ label, value }) {
  return (
    <div className="glass rounded-3xl p-5">
      <div className="text-xs uppercase tracking-[0.24em] text-slate-400">{label}</div>
      <div className="mt-3 text-2xl font-semibold">{value}</div>
    </div>
  );
}
