/**
 * Lớp gọi API cho luồng điều tra đa lượt.
 *
 * Thay cho `aiSearch.js` cũ — cái đó gọi `/ai-search` (endpoint không tồn tại)
 * và trả về DSL Elasticsearch (hệ thống không dùng Elasticsearch).
 *
 * GIỮ LẠI `searchWithFallback`: logic try/catch lùi về chế độ thủ công khi AI
 * không dùng được chính là Demo 3 trong đề cương, và nó đã đúng. Chỉ đổi thứ
 * nó gọi.
 */

import { apiClient } from "./client";

/** Gửi một câu hỏi. Trả về lượt chạy đang CHỜ DUYỆT — chưa chạy truy vấn nào. */
export async function postChat({
  prompt,
  sessionId = null,
  language = "vi",
  sourceSystems = [],
  llmProvider = null,
  llmModel = null
}) {
  const { data } = await apiClient.post(
    "/api/chat",
    {
      prompt,
      session_id: sessionId,
      language,
      source_systems: sourceSystems,
      // Chỉ gửi TÊN nhà cung cấp và tên mô hình. Khoá API không đi qua đây —
      // nó nằm trong .env của máy chủ, và máy chủ tự tra theo tên. Giao diện
      // không bao giờ nhìn thấy khoá, kể cả khoá của nhà cung cấp đang dùng.
      llm_provider: llmProvider || null,
      llm_model: llmModel || null
    },
    { timeout: 120000 }  // tác tử có thể gọi công cụ nhiều lượt
  );
  return data;
}

/** Đích hỏi lại mỗi giây. */
export async function getRun(runId) {
  const { data } = await apiClient.get(`/api/runs/${runId}`);
  return data;
}

/**
 * Duyệt. Trả 202 NGAY rồi chạy nền — giao diện chuyển sang hỏi lại `getRun`.
 * `editedSql` khác null nghĩa là chuyên viên đã sửa tay; câu đó chạy lại đủ
 * lớp 2 và lớp 3 trước khi thực thi.
 */
export async function approveRun(runId, editedSql = null) {
  const { data } = await apiClient.post(`/api/runs/${runId}/approve`, {
    edited_sql: editedSql
  });
  return data;
}

export async function rejectRun(runId, reason = "") {
  const { data } = await apiClient.post(`/api/runs/${runId}/reject`, { reason });
  return data;
}

/** Toàn bộ lượt của phiên — để vẽ lại khung chat sau khi tải lại trang. */
export async function getSession(sessionId) {
  const { data } = await apiClient.get(`/api/sessions/${sessionId}`);
  return data;
}

/** "Bắt đầu lại" — xoá ngữ cảnh mang theo, GIỮ lịch sử các lượt. */
export async function clearSessionContext(sessionId) {
  const { data } = await apiClient.delete(`/api/sessions/${sessionId}/context`);
  return data;
}

/**
 * Đào sâu: từ một dòng kết quả tổng hợp -> các dòng log tạo ra con số đó.
 *
 * Đây là đường CỦA CON NGƯỜI. Nó chạy bằng tài khoản `soc_explorer_*` và kết
 * quả của nó KHÔNG BAO GIỜ vào ngữ cảnh hội thoại hay prompt của tác tử.
 * Dòng log thô tới trình duyệt chuyên viên thì được, tới mô hình thì không.
 */
export async function drilldown(runId, row, limit = 50) {
  const { data } = await apiClient.post(`/api/runs/${runId}/drilldown`, {
    row,
    limit
  });
  return data;
}

export async function getProvider() {
  const { data } = await apiClient.get("/api/meta/provider");
  return data;
}

/**
 * Danh mục nhà cung cấp để người dùng chọn.
 *
 * Trả về `co_khoa: true/false` chứ KHÔNG trả về khoá. Nhà cung cấp chưa có
 * khoá vẫn hiện ra, chỉ là bấm không được — ẩn đi thì người dùng không biết
 * hệ thống hỗ trợ nó và phải thêm gì vào `.env`.
 */
export async function getProviders() {
  const { data } = await apiClient.get("/api/meta/providers");
  return data;
}

/**
 * Danh sách PHẲNG từng model một — cho hộp chọn mô hình.
 *
 * Model chưa bật được có `available: false` kèm `reason` viết cho **chuyên
 * viên** đọc (trạng thái + hỏi ai), không phải hướng dẫn sửa cấu hình. Tên
 * biến môi trường nằm ở `admin_hint`, dành cho người vận hành.
 *
 * Không trường nào chứa khoá API — máy chủ chỉ nói có hay chưa.
 */
export async function getModels() {
  const { data } = await apiClient.get("/api/meta/models");
  return data;
}

export async function getTimeBounds() {
  const { data } = await apiClient.get("/api/meta/time-bounds");
  return data;
}

/** Trạng thái mà vòng chạy DỪNG lại — giao diện ngừng hỏi lại khi thấy chúng. */
export const TERMINAL_STATUS = [
  "done",
  "failed",
  "rejected",
  "needs_clarification",
  "awaiting_approval"
];

export function isTerminal(status) {
  return TERMINAL_STATUS.includes(status);
}

/**
 * Bọc `postChat` bằng đường lùi — đúng kịch bản Demo 3 của đề cương.
 *
 * Backend trả mã `LLM_UNAVAILABLE` (HTTP 503) khi không gọi được mô hình.
 * Bắt đúng mã đó thì giao diện báo được "AI không dùng được, chuyển sang chế
 * độ thủ công" thay vì hiện một lỗi mạng khó hiểu.
 */
export async function searchWithFallback(prompt, sessionId = null) {
  try {
    const run = await postChat({ prompt, sessionId });
    return { mode: "AI", run };
  } catch (error) {
    const code = error?.response?.data?.error?.code;
    return {
      mode: "FALLBACK",
      run: null,
      code: code ?? "NETWORK_ERROR",
      error:
        error?.response?.data?.error?.message ??
        error?.message ??
        "Không gọi được dịch vụ AI"
    };
  }
}

/** Lich su hoi thoai — scope="mine" (mac dinh) hoac "all" (Truong nhom/ca SOC & Admin). */
export async function listSessions(limit = 30, scope = "mine", memberId = null) {
  const params = { limit, scope };
  if (memberId != null && memberId !== "") params.member_id = memberId;
  const { data } = await apiClient.get("/api/sessions", { params });
  return data.items ?? [];
}

/* ─── Nguon du lieu ────────────────────────────────────────────────── */

/** Sức khoẻ nguồn (B14): tỉ lệ bóc tụt, cột rỗng dần, agent sống mà hết sự kiện. */
export async function sourcesHealth() {
  const { data } = await apiClient.get("/api/sources/health");
  return data.items ?? [];
}

/** Câu hỏi gợi ý theo nội dung các nguồn đang chọn (rỗng = mọi nguồn). */
export async function listSuggestions(sources = []) {
  const { data } = await apiClient.get("/api/chat/suggestions", {
    params: { sources: sources.join(",") }
  });
  return data.items ?? [];
}

export async function listSources() {
  const { data } = await apiClient.get("/api/sources");
  return data.items ?? [];
}

export async function getSource(id) {
  const { data } = await apiClient.get(`/api/sources/${id}`);
  return data;
}

export async function listIngestJobs(limit = 30) {
  const { data } = await apiClient.get("/api/ingest/jobs", { params: { limit } });
  return data.items ?? [];
}

/* ─── Dashboard ────────────────────────────────────────────────────── */

export async function dashSummary(hours = 24) {
  const { data } = await apiClient.get("/api/dashboard/summary", { params: { hours } });
  return data;
}

export async function dashTimeline(bucket = "1h", hours = 24) {
  const { data } = await apiClient.get("/api/dashboard/timeline", { params: { bucket, hours } });
  return data.items ?? [];
}

export async function dashDistribution(by = "event_category", hours = 24) {
  const { data } = await apiClient.get("/api/dashboard/distribution", { params: { by, hours } });
  return data.items ?? [];
}

export async function dashTop(field = "source_ip", limit = 10, hours = 24) {
  const { data } = await apiClient.get("/api/dashboard/top", { params: { field, limit, hours } });
  return data.items ?? [];
}

/** Cả trang Tổng quan trong một lần gọi (thay cho 6 request riêng). */
export async function dashOverview(hours = 24, field = "source_ip", source = "", hideSystem = true, mlFrom = "", mlTo = "") {
  const { data } = await apiClient.get("/api/dashboard/overview", {
    params: { hours, field, source, hide_system: hideSystem, ml_from: mlFrom || undefined, ml_to: mlTo || undefined }
  });
  return data;
}

export async function dashRecent(limit = 8) {
  const { data } = await apiClient.get("/api/dashboard/recent", { params: { limit } });
  return data.items ?? [];
}

export async function listAudit(limit = 50, action = null) {
  const { data } = await apiClient.get("/api/audit", { params: { limit, action } });
  return data.items ?? [];
}

export async function getEvent(eventId) {
  const { data } = await apiClient.get(`/api/events/${eventId}`);
  return data;
}

/* ─── Xac thuc ─────────────────────────────────────────────────────── */

export async function login(email, password = "") {
  const { data } = await apiClient.post("/api/auth/login", { email, password });
  return data;
}

export async function loginOptions() {
  const { data } = await apiClient.get("/api/auth/users");
  return data.items ?? [];
}

export async function me() {
  const { data } = await apiClient.get("/api/auth/me");
  return data;
}

export async function schemaValues(column, limit = 30) {
  const { data } = await apiClient.get("/api/schema/values", {
    params: { column, limit }
  });
  return data.items ?? [];
}

/* ─── Nap du lieu ──────────────────────────────────────────────────── */

export async function analyzeFile(file, sourceKey) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("source_key", sourceKey);
  const { data } = await apiClient.post("/api/ingest/analyze", fd, {
    timeout: 60000
  });
  return data;
}

export async function dryRun(yaml, sampleText) {
  const { data } = await apiClient.post("/api/ingest/dry-run", {
    yaml,
    sample_text: sampleText
  });
  return data;
}

/**
 * Nạp file có nghĩa gì với dữ liệu hiện có? Không ghi gì. Đếm theo THÁNG vì
 * chế độ "thay thế" xoá nguyên tháng của nguồn đó.
 */
export async function ingestImpact(file, yaml) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("yaml", yaml);
  const { data } = await apiClient.post("/api/ingest/impact", fd, {
    timeout: 120000
  });
  return data;
}

/** File mẫu có sẵn để thử ngay (danh sách cố định ở máy chủ). */
export async function listSamples() {
  const { data } = await apiClient.get("/api/ingest/samples");
  return data.items ?? [];
}

/** Tải một file mẫu về máy (qua axios để mang cookie phiên). */
export async function downloadSample(key, fileName) {
  const res = await apiClient.get(`/api/ingest/samples/${key}`, {
    responseType: "blob"
  });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** mode: "replace" (thay cả tháng) | "append" (chỉ thêm sự kiện chưa có). */
export async function commitIngest(file, yaml, mode = "replace") {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("yaml", yaml);
  fd.append("mode", mode);
  const { data } = await apiClient.post("/api/ingest/commit", fd, {
    timeout: 180000
  });
  return data;
}

/* ─── Anh xa ───────────────────────────────────────────────────────── */

export async function mappingColumns() {
  const { data } = await apiClient.get("/api/mapping/columns");
  return data;
}

/** Log text chưa có mẫu: suy ra regex bóc trường (useAi: AI đặt tên, đã kiểm trên mẫu). */
export async function inferPattern(sampleText, useAi) {
  const { data } = await apiClient.post("/api/mapping/infer-pattern", {
    sample_text: sampleText, use_ai: !!useAi
  });
  return data;
}

/** Trường bộ máy nạp sẽ thấy sau khi đổi cách bóc (derive, multiline). */
export async function previewFields(payload) {
  const { data } = await apiClient.post("/api/mapping/preview-fields", payload);
  return data;
}

export async function buildYaml(payload) {
  const { data } = await apiClient.post("/api/mapping/build-yaml", payload);
  return data;
}

export async function proposeMapping(fields, includeSamples = true) {
  const { data } = await apiClient.post(
    "/api/mapping/propose",
    { fields, include_samples: includeSamples },
    { timeout: 120000 }
  );
  return data;
}

export async function listTemplates() {
  const { data } = await apiClient.get("/api/mapping/templates");
  return data.items ?? [];
}

export async function getTemplate(id) {
  const { data } = await apiClient.get(`/api/mapping/templates/${id}`);
  return data;
}

export async function saveTemplate(payload) {
  const { data } = await apiClient.post("/api/mapping/templates", payload);
  return data;
}

/* ─── Noi toi CSDL co san cua khach ────────────────────────────────── */

export async function dbPreview(payload) {
  const { data } = await apiClient.post("/api/ingest/db-preview", payload, {
    timeout: 120000
  });
  return data;
}

export async function dbImport(payload) {
  const { data } = await apiClient.post("/api/ingest/db-import", payload, {
    timeout: 300000
  });
  return data;
}

/* ─── ML Phát hiện MITRE (T1046, T1110, T1078) ─────────────────────── */

export async function getMlModels() {
  const { data } = await apiClient.get("/api/ml/models");
  return data;
}

export async function updateMlMode(techniqueId, mode) {
  const { data } = await apiClient.put("/api/ml/settings", {
    technique_id: techniqueId,
    mode
  });
  return data;
}

export async function runMlScore({ hours = 24, techniques = null, sourceSystem = null } = {}) {
  const { data } = await apiClient.post(
    "/api/ml/score",
    {
      hours: Math.min(Math.max(Number(hours) || 24, 1), 168),
      techniques,
      source_system: sourceSystem || null
    },
    { timeout: 120000 }
  );
  return data;
}

export async function getMlScores({ technique = "", onlyAlerts = true, limit = 50 } = {}) {
  const { data } = await apiClient.get("/api/ml/scores", {
    params: { technique, only_alerts: onlyAlerts, limit }
  });
  return data.items ?? [];
}
