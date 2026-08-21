export function SimpleChart({ title, items }) {
  const max = Math.max(...items.map((item) => item.value), 1);

  return (
    <section className="glass rounded-3xl p-5">
      <h3 className="text-lg font-semibold">{title}</h3>
      <div className="mt-4 space-y-4">
        {items.map((item) => (
          <div key={item.name}>
            <div className="mb-2 flex items-center justify-between text-sm text-slate-300">
              <span>{item.name}</span>
              <span>{item.value}</span>
            </div>
            <div className="h-3 rounded-full bg-white/5">
              <div
                className="h-3 rounded-full"
                style={{
                  width: `${(item.value / max) * 100}%`,
                  background: item.color
                }}
              />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
