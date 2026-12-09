import { apiClient } from "./client";

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function filenameFromDisposition(header, fallback) {
  if (!header) return fallback;
  const m = /filename="([^"]+)"/i.exec(header);
  return m?.[1] || fallback;
}

export async function createInvestigationReport({ runId, sessionId, title, rowsLimit = 200 }) {
  const { data } = await apiClient.post("/api/reports/investigation", {
    run_id: runId ?? null,
    session_id: sessionId ?? null,
    title: title ?? null,
    rows_limit: rowsLimit,
  });
  return data;
}

export async function createSummaryReport({ hours = 24, source = "", hideSystem = true, title }) {
  const { data } = await apiClient.post("/api/reports/summary", {
    hours,
    source,
    hide_system: hideSystem,
    title: title ?? null,
  });
  return data;
}

export async function listReports(limit = 50, offset = 0) {
  const { data } = await apiClient.get("/api/reports", { params: { limit, offset } });
  return data;
}

export async function downloadReportFile(reportId, format = "pdf") {
  const res = await apiClient.get(`/api/reports/${reportId}/download`, {
    params: { format },
    responseType: "blob",
    timeout: 60000,
  });
  const fallback = `aes_report_${String(reportId).slice(0, 8)}.${format}`;
  const name = filenameFromDisposition(res.headers?.["content-disposition"], fallback);
  triggerBlobDownload(res.data, name);
}

export async function exportInvestigationAndDownload({ runId, sessionId, format = "pdf", title }) {
  const created = await createInvestigationReport({ runId, sessionId, title });
  await downloadReportFile(created.id, format);
  return created;
}

export async function exportSummaryAndDownload({ hours = 24, source = "", hideSystem = true, format = "pdf" }) {
  const created = await createSummaryReport({ hours, source, hideSystem });
  await downloadReportFile(created.id, format);
  return created;
}

export async function downloadAuditCsv(action = null, limit = 1000) {
  const res = await apiClient.get("/api/reports/audit/csv", {
    params: { limit, ...(action ? { action } : {}) },
    responseType: "blob",
    timeout: 60000,
  });
  const name = filenameFromDisposition(res.headers?.["content-disposition"], "aes_audit.csv");
  triggerBlobDownload(res.data, name);
}
