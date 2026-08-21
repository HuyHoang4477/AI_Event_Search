import { dashboardStats, mockEvents } from "@/lib/mock-data";
import { SummaryCard } from "@/components/dashboard/summary-card";
import { SimpleChart } from "@/components/dashboard/simple-chart";

const severityChart = [
  { name: "Info", value: 6, color: "#22c55e" },
  { name: "Low", value: 11, color: "#eab308" },
  { name: "Medium", value: 18, color: "#f97316" },
  { name: "High", value: 9, color: "#dc2626" }
];

const entityChart = [
  { name: "10.8.1.10", value: 22, color: "#22d3ee" },
  { name: "bob", value: 15, color: "#60a5fa" },
  { name: "dc-01", value: 12, color: "#a78bfa" }
];

export default function DashboardPage() {
  return (
    <div className="space-y-6">
      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {dashboardStats.map((stat) => (
          <SummaryCard key={stat.label} label={stat.label} value={stat.value} />
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-2">
        <SimpleChart title="Top Entities" items={entityChart} />
        <SimpleChart title="Severity Distribution" items={severityChart} />
      </section>

      <section className="glass rounded-3xl p-5">
        <h3 className="text-lg font-semibold">Recent Timeline</h3>
        <div className="mt-4 space-y-3">
          {mockEvents.map((event) => (
            <div key={event.id} className="flex items-start gap-3 rounded-2xl border border-white/10 bg-white/5 p-4">
              <div className="mt-1 h-3 w-3 rounded-full bg-cyan-300" />
              <div>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium">{event.id}</span>
                  <span className="text-slate-400">{new Date(event.timestamp).toLocaleString()}</span>
                </div>
                <p className="mt-1 text-sm text-slate-300">{event.description}</p>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
