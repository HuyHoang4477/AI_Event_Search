import Link from "next/link";
import { notFound } from "next/navigation";
import { mockEvents } from "@/lib/mock-data";

export default async function EventDetailPage({ params }) {
  const { id } = await params;
  const event = mockEvents.find((item) => item.id === id);

  if (!event) {
    notFound();
  }

  return (
    <section className="glass rounded-3xl p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{event.id}</h2>
          <p className="mt-1 text-sm text-slate-300">{event.description}</p>
        </div>
        <Link href="/search" className="rounded-full border border-white/10 px-4 py-2 text-sm hover:bg-white/5">
          Back to Search
        </Link>
      </div>

      <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Info label="Severity" value={event.severity} />
        <Info label="User" value={event.user} />
        <Info label="Host" value={event.host} />
        <Info label="IP" value={event.ip} />
      </div>
    </section>
  );
}

function Info({ label, value }) {
  return (
    <div className="rounded-3xl border border-white/10 bg-white/5 p-4">
      <div className="text-xs uppercase tracking-[0.24em] text-slate-400">{label}</div>
      <div className="mt-2 text-base font-medium">{value}</div>
    </div>
  );
}
