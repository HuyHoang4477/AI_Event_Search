import Papa from "papaparse";

const FORMULA_PREFIX = /^[=+\-@\t\r]/;

function sanitizeCell(value) {
  if (value === null || value === undefined) return "";
  const s = typeof value === "object" ? JSON.stringify(value) : String(value);
  return FORMULA_PREFIX.test(s) ? `'${s}` : s;
}

function sanitizeRows(rows) {
  if (!Array.isArray(rows)) return [];
  return rows.map((row) => {
    if (Array.isArray(row)) return row.map(sanitizeCell);
    if (row && typeof row === "object") {
      const out = {};
      for (const [k, v] of Object.entries(row)) out[k] = sanitizeCell(v);
      return out;
    }
    return sanitizeCell(row);
  });
}

export function exportToCSV(rows, filename = "events.csv") {
  const csv = "\ufeff" + Papa.unparse(sanitizeRows(rows));
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
