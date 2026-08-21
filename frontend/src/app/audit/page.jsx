import { auditRows } from "@/lib/mock-data";

export default function AuditPage() {
  return (
    <section className="glass rounded-3xl p-5">
      <div>
        <h2 className="text-lg font-semibold">Audit Log</h2>
        <p className="mt-1 text-sm text-slate-300">Prompt, DSL, latency, and result count overview.</p>
      </div>

      <div className="mt-4 overflow-hidden rounded-2xl border border-white/10">
        <table className="w-full text-left text-sm">
          <thead className="bg-white/5 text-slate-300">
            <tr>
              <th className="px-4 py-3">User</th>
              <th className="px-4 py-3">Prompt</th>
              <th className="px-4 py-3">DSL</th>
              <th className="px-4 py-3">Latency</th>
              <th className="px-4 py-3">Results</th>
            </tr>
          </thead>
          <tbody>
            {auditRows.map((row) => (
              <tr key={row.id} className="border-t border-white/10">
                <td className="px-4 py-3">{row.user}</td>
                <td className="px-4 py-3 text-slate-300">{row.prompt}</td>
                <td className="mono px-4 py-3 text-slate-300">{row.dsl}</td>
                <td className="px-4 py-3 text-slate-300">{row.latency}</td>
                <td className="px-4 py-3 text-cyan-200">{row.resultCount}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
