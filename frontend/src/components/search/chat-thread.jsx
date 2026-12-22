"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  clearSessionContext,
  getSession,
  listSessions,
  listSources,
  listSuggestions,
  me,
  postChat
} from "@/lib/api/chat";
import { ROLE_LABELS, isLeadOrAdmin } from "@/lib/roles";
import { ModelPicker } from "./model-picker";
import { TurnBubble } from "./turn-bubble";

// Chỉ dùng khi chưa tải được gợi ý theo nguồn (máy chủ lỗi). Câu chung, đúng
// với mọi loại log.
const GOI_Y_CHUNG = [
  "Các nguồn log này ghi lại những gì?",
  "Vẽ biểu đồ số sự kiện theo từng giờ"
];

function khiNao(iso) {
  const phut = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (phut < 1) return "vừa xong";
  if (phut < 60) return `${phut} phút trước`;
  const gio = Math.round(phut / 60);
  if (gio < 24) return `${gio} giờ trước`;
  return `${Math.round(gio / 24)} ngày trước`;
}

/**
 * Khung hội thoại đa lượt kèm lịch sử phiên.
 *
 * Thay cho ô tìm kiếm một lượt cũ. Lý do không phải thẩm mỹ: chuyên viên SOC
 * hỏi NỐI TIẾP ("IP đó còn làm gì khác?", "chỉ xem trên máy mail thôi"), và
 * backend đã mang ngữ cảnh sang lượt sau.
 */
/** Tên nguồn cho người đọc: "Đăng nhập Windows (Security 4624/4625)" → "Đăng nhập Windows".
 *  Cùng cách rút gọn với trang Tổng quan; chưa có tên hiển thị thì dùng mã nguồn. */
function tenNguon(s) {
  const ten = (s.display_name || "").replace(/\s*\(.*?\)\s*/g, " ").trim();
  return ten || s.source_key;
}

export function ChatThread() {
  const [turns, setTurns] = useState([]);
  const [prompt, setPrompt] = useState("");
  const [pendingPrompt, setPendingPrompt] = useState(null);

  // /search?q=... (từ trang Tổng quan): chỉ ĐIỀN SẴN ô hỏi. Không tự gửi —
  // chuyên viên đọc, sửa nếu muốn, rồi gửi và duyệt như mọi câu hỏi khác.
  useEffect(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const q = params.get("q");
      if (q) setPrompt(q.slice(0, 2000));
      // ?source=<mã nguồn>: chọn sẵn nguồn vừa nạp. Máy chủ vẫn đối chiếu
      // danh sách này với nguồn của chính khách hàng trước khi dùng.
      const src = params.get("source");
      if (src && /^[a-z][a-z0-9_]{2,40}$/.test(src)) setNguon([src]);
    } catch {
      /* không có window (SSR) hoặc URL lạ: bỏ qua */
    }
  }, []);
  const [sessionId, setSessionId] = useState(null);
  const [fallback, setFallback] = useState(null);
  const [moLichSu, setMoLichSu] = useState(false);
  const [phamViLichSu, setPhamViLichSu] = useState("mine");
  const [locThanhVien, setLocThanhVien] = useState("");
  const [chuPhien, setChuPhien] = useState(null);
  // Nguồn dữ liệu được chọn. Rỗng = hỏi trên mọi nguồn.
  const [nguon, setNguon] = useState([]);
  // Thu gọn/mở rộng danh sách nút chọn nguồn dữ liệu phía trên ô nhập.
  const [moNguon, setMoNguon] = useState(true);
  // Mô hình người dùng chọn. null = theo cấu hình máy chủ (.env).
  // Chỉ giữ TÊN — khoá API không bao giờ đi qua trình duyệt.
  const [moHinh, setMoHinh] = useState({ provider: null, model: null });
  const endRef = useRef(null);

  const profile = useQuery({
    queryKey: ["current-user"],
    queryFn: me
  });
  const canViewTeam = isLeadOrAdmin(profile.data?.role);

  const dsNguon = useQuery({
    queryKey: ["sources"],
    queryFn: listSources,
    staleTime: 60000
  });

  // Gợi ý đổi theo nguồn đang chọn: log tường lửa thì hỏi về kết nối bị chặn,
  // log web thì hỏi về đường dẫn và lỗi HTTP — không phải bộ log nào cũng như nhau.
  const goiY = useQuery({
    queryKey: ["suggestions", [...nguon].sort().join(",")],
    queryFn: () => listSuggestions(nguon),
    staleTime: 60000
  });
  const dsGoiY = goiY.data?.length ? goiY.data : goiY.isError ? GOI_Y_CHUNG : [];
  const tenDangChon = nguon
    .map((k) => dsNguon.data?.find((s) => s.source_key === k))
    .filter(Boolean)
    .map(tenNguon);

  // ĐÃ VẤP: các lượt chỉ sống trong bộ nhớ trình duyệt, nên tải lại trang là
  // mất sạch — dù máy chủ đã lưu đủ trong PostgreSQL. Khối này lấy lại được.
  const scopeThucTe = canViewTeam ? phamViLichSu : "mine";
  const lichSu = useQuery({
    queryKey: ["sessions", scopeThucTe],
    queryFn: () => listSessions(50, scopeThucTe),
    enabled: moLichSu,
    staleTime: 10000
  });
  const dsThanhVienPhien = Array.from(
    new Map(
      (lichSu.data ?? [])
        .filter((s) => s.user_id != null)
        .map((s) => [String(s.user_id), { id: String(s.user_id), name: s.user_name || s.user_email, email: s.user_email }])
    ).values()
  );
  const dsPhienLoc = (lichSu.data ?? []).filter(
    (s) => scopeThucTe !== "all" || !locThanhVien || String(s.user_id) === locThanhVien
  );

  const send = useMutation({
    mutationFn: async (p) => {
      try {
        const run = await postChat({
          prompt: p, sessionId, sourceSystems: nguon,
          llmProvider: moHinh.provider, llmModel: moHinh.model
        });
        return { mode: "AI", run };
      } catch (error) {
        // Đường lùi khi không gọi được mô hình — đúng kịch bản Demo 3.
        return {
          mode: "FALLBACK",
          // 429 = hết lượt hỏi AI (app/ratelimit.py): chỉ cần chờ, không
          // phải dịch vụ hỏng — báo khác đi để người dùng khỏi hoảng.
          limited: error?.response?.status === 429,
          code: error?.response?.data?.error?.code ??
            (error?.response?.status === 429 ? "RATE_LIMITED" : "NETWORK_ERROR"),
          error:
            error?.response?.data?.error?.message ??
            error?.response?.data?.detail ??
            error?.message ??
            "Không gọi được dịch vụ AI"
        };
      }
    },
    onSuccess: (res, submittedPrompt) => {
      setPendingPrompt(null);
      if (res.mode === "FALLBACK") {
        setFallback({ ...res, prompt: submittedPrompt });
        return;
      }
      setFallback(null);
      setSessionId(res.run.session_id);
      setTurns((t) => [...t, res.run]);
      setTimeout(
        () => endRef.current?.scrollIntoView({ behavior: "smooth" }),
        50
      );
    }
  });

  // Mở lại một phiên cũ. Chỉ cần `run_id` — `TurnBubble` tự hỏi máy chủ phần
  // còn lại, nên ở đây không phải tải sẵn toàn bộ dữ liệu từng lượt.
  const moPhien = useMutation({
    mutationFn: (id) => getSession(id),
    onSuccess: (data, id) => {
      setSessionId(id);
      setChuPhien(data.is_owner === false ? data.owner : null);
      setTurns((data.turns ?? []).map((t) => ({ ...t, session_id: id })));
      const latest = data.turns?.at(-1);
      if (latest?.source_systems) setNguon(latest.source_systems);
      setMoLichSu(false);
      setFallback(null);
    }
  });

  function submit(text) {
    if (chuPhien) return;
    const p = (text ?? prompt).trim();
    if (!p || send.isPending) return;
    setPrompt("");
    setFallback(null);
    setPendingPrompt(p);
    send.mutate(p);
    setTimeout(
      () => endRef.current?.scrollIntoView({ behavior: "smooth" }),
      50
    );
  }

  async function phienMoi() {
    if (sessionId && !chuPhien) {
      try {
        await clearSessionContext(sessionId);
      } catch {
        /* xoá ngữ cảnh hỏng thì vẫn cho bắt đầu phiên mới ở giao diện */
      }
    }
    setTurns([]);
    setSessionId(null);
    setChuPhien(null);
    setFallback(null);
  }

  return (
    <div className="flex h-[calc(100vh-9rem)] flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">Điều tra</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            Hỏi bằng tiếng Việt. Mọi truy vấn đều chờ bạn duyệt trước khi chạy.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMoLichSu((v) => !v)}
            className="rounded-full bg-white px-4 py-1.5 text-sm text-teal-700 transition hover:bg-slate-200/60"
          >
            {moLichSu ? "Đóng lịch sử" : "Lịch sử hội thoại"}
          </button>
          {turns.length > 0 && (
            <button
              type="button"
              onClick={phienMoi}
              className="rounded-full bg-white px-4 py-1.5 text-sm text-teal-700 transition hover:bg-slate-200/60"
              title="Bắt đầu một phiên mới. Phiên cũ vẫn giữ trong lịch sử."
            >
              Phiên mới
            </button>
          )}
        </div>
      </div>

      {moLichSu && (
        <div className="max-h-72 space-y-2 overflow-y-auto rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-3">
          {canViewTeam && (
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
              <div className="flex items-center gap-1.5">
                {[
                  ["mine", "Phiên của tôi"],
                  ["all", "Phiên của thành viên"]
                ].map(([v, label]) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => {
                      setPhamViLichSu(v);
                      if (v === "mine") setLocThanhVien("");
                    }}
                    className={
                      "rounded-full px-3 py-1 text-xs font-medium transition " +
                      (scopeThucTe === v
                        ? "bg-teal-600 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200")
                    }
                  >
                    {label}
                  </button>
                ))}
              </div>
              {scopeThucTe === "all" && dsThanhVienPhien.length > 1 && (
                <select
                  aria-label="Lọc theo thành viên"
                  value={locThanhVien}
                  onChange={(e) => setLocThanhVien(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-700 outline-none focus:border-teal-500"
                >
                  <option value="">Tất cả thành viên ({dsThanhVienPhien.length})</option>
                  {dsThanhVienPhien.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}{m.email && m.email !== m.name ? ` (${m.email})` : ""}
                    </option>
                  ))}
                </select>
              )}
            </div>
          )}

          {lichSu.isLoading && (
            <p className="p-2 text-xs text-slate-500">Đang tải…</p>
          )}
          {lichSu.isError && (
            <p className="p-2 text-xs text-rose-700">Không tải được lịch sử.</p>
          )}
          {!lichSu.isLoading && dsPhienLoc.length === 0 && (
            <p className="p-2 text-xs text-slate-500">
              {scopeThucTe === "all"
                ? "Chưa có phiên điều tra nào của thành viên."
                : "Chưa có phiên nào. Hỏi một câu để bắt đầu."}
            </p>
          )}
          {dsPhienLoc.map((s) => (
            <button
              key={s.session_id}
              type="button"
              onClick={() => moPhien.mutate(s.session_id)}
              className={
                "flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2 text-left transition hover:bg-slate-100 " +
                (s.session_id === sessionId ? "bg-teal-50" : "")
              }
            >
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-medium text-slate-800">{s.title}</div>
                {scopeThucTe === "all" && (
                  <div className="mt-0.5 truncate text-[11px] text-slate-500">
                    {s.user_name || s.user_email}
                    {s.is_owner ? " (bạn)" : ""}
                    {s.user_role ? ` · ${ROLE_LABELS[s.user_role] ?? s.user_role}` : ""}
                  </div>
                )}
              </div>
              <span className="shrink-0 text-[11px] text-slate-500">
                {s.turn_count} lượt · {khiNao(s.updated_at)}
              </span>
            </button>
          ))}
        </div>
      )}

      {chuPhien && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-teal-200 bg-teal-50/70 px-4 py-2.5 text-xs text-teal-900">
          <div>
            <strong>Chế độ giám sát phiên thành viên:</strong>{" "}
            {chuPhien.display_name || chuPhien.email}
            {chuPhien.email && chuPhien.display_name && chuPhien.display_name !== chuPhien.email
              ? ` (${chuPhien.email})`
              : ""}
            {chuPhien.role ? ` · ${ROLE_LABELS[chuPhien.role] ?? chuPhien.role}` : ""}
          </div>
          <button
            type="button"
            onClick={phienMoi}
            className="rounded-full bg-teal-600 px-3 py-1 text-xs font-medium text-white transition hover:bg-teal-700"
          >
            Mở phiên mới của tôi
          </button>
        </div>
      )}

      <div className="flex-1 space-y-6 overflow-y-auto pr-1">
        {turns.length === 0 && !send.isPending && !moPhien.isPending && (
          <div className="space-y-5 rounded-[22px] bg-white px-6 py-7 sm:px-8">
            <div>
              <p className="font-display text-xl font-semibold tracking-apple-tight text-slate-950">
                Bắt đầu từ một câu hỏi
              </p>
              <p className="mt-0.5 text-sm text-slate-500">
                {tenDangChon.length
                  ? `Gợi ý dựa trên nội dung của: ${tenDangChon.join(", ")}`
                  : "Gợi ý dựa trên nội dung của tất cả nguồn log. Chọn một nguồn bên dưới để có câu hỏi sát hơn."}
              </p>
            </div>
            {goiY.isLoading ? (
              <div className="flex flex-wrap gap-2" aria-hidden="true">
                {[180, 240, 210].map((w) => (
                  <span key={w} style={{ width: w }} className="h-9 animate-pulse rounded-full bg-slate-100" />
                ))}
              </div>
            ) : (
              <div className="flex flex-wrap gap-2">
                {dsGoiY.map((g) => (
                  <button
                    key={g}
                    type="button"
                    onClick={() => submit(g)}
                    className="rounded-full bg-slate-100 px-4 py-2 text-left text-sm text-slate-800 transition hover:bg-teal-600 hover:text-white"
                  >
                    {g}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {moPhien.isPending && (
          <p className="text-sm text-slate-500">Đang mở phiên…</p>
        )}

        {turns.map((run) => (
          <TurnBubble key={run.run_id} initialRun={run} onFollowUp={chuPhien ? undefined : submit} />
        ))}

        {pendingPrompt && send.isPending && (
          <div className="space-y-3">
            <div className="flex justify-end">
              <div className="max-w-[80%] rounded-[20px] rounded-br-md bg-teal-600 px-4 py-2.5 text-[15px] leading-snug text-white">
                {pendingPrompt}
              </div>
            </div>
            <div role="status" aria-live="polite" className="flex items-center gap-2 text-sm text-slate-500">
              <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
              Đang gửi câu hỏi tới trợ lý…
            </div>
          </div>
        )}

        {fallback?.prompt && (
          <div className="flex justify-end">
            <div className="max-w-[80%] rounded-[20px] rounded-br-md bg-teal-600 px-4 py-2.5 text-[15px] leading-snug text-white">
              {fallback.prompt}
            </div>
          </div>
        )}

        {/* Đường lùi khi không gọi được mô hình — đúng kịch bản Demo 3. */}
        {fallback && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-5">
            <p className="text-sm font-medium text-amber-800">
              {fallback.limited ? "Tạm hết lượt hỏi AI" : "Dịch vụ AI không dùng được"}
            </p>
            <p className="mt-1 text-sm text-slate-700">{fallback.error}</p>
            {!fallback.limited && (
              <p className="mt-2 text-[11px] text-slate-500">
                Mã lỗi: <code className="text-slate-600">{fallback.code}</code>.
                Bạn vẫn tra cứu log bằng bộ lọc bấm chọn ở trang Tra cứu được —
                đường đó không phụ thuộc vào AI.
              </p>
            )}
          </div>
        )}

        <div ref={endRef} />
      </div>

      {/* Chọn nguồn. Người dùng quyết, BỘ DỊCH SQL tự chèn bộ lọc — tác tử
          không có ô nào trong phiếu để đổi. Cùng cơ chế với tenant_id, và vì
          cùng một lý do: thứ gì người dùng đã quyết thì không đưa cho mô hình
          quyết lại. */}
      {/* Chọn mô hình. Cùng hàng với chọn nguồn vì cùng một loại quyết định:
          thứ người dùng chọn trước khi hỏi, và tác tử không được đổi. */}
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] text-slate-500">Mô hình trả lời:</span>
        <ModelPicker
          provider={moHinh.provider}
          model={moHinh.model}
          onChange={setMoHinh}
        />
      </div>

      {dsNguon.data?.length > 0 && (
        <div className="flex items-start justify-between gap-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-slate-500">Nguồn dữ liệu:</span>
            {moNguon ? (
              <>
                <button
                  type="button"
                  onClick={() => setNguon([])}
                  className={
                    "rounded-full px-3 py-1 text-xs transition " +
                    (nguon.length === 0
                      ? "bg-teal-600 text-white"
                      : "border border-[hsl(var(--border))] bg-white text-slate-700 hover:bg-slate-100")
                  }
                >
                  Tất cả
                </button>
                {dsNguon.data.map((s) => {
                  const chon = nguon.includes(s.source_key);
                  return (
                    <button
                      key={s.source_key}
                      type="button"
                      onClick={() =>
                        setNguon((v) =>
                          chon
                            ? v.filter((x) => x !== s.source_key)
                            : [...v, s.source_key]
                        )
                      }
                      title={`${s.display_name || s.source_key} · ${s.event_count.toLocaleString("vi-VN")} sự kiện`
                        + (s.hosts?.length ? ` · máy: ${s.hosts.join(", ")}` : "")}
                      className={
                        "rounded-full px-3 py-1 text-xs transition " +
                        (chon
                          ? "bg-teal-600 text-white"
                          : "border border-[hsl(var(--border))] bg-white text-slate-700 hover:bg-slate-100")
                      }
                    >
                      {tenNguon(s)}
                      <span className={"ml-1 " + (chon ? "text-white/70" : "text-slate-400")}>{s.event_count.toLocaleString("vi-VN")}</span>
                      {s.hosts?.length > 0 && (
                        <span className={"ml-1 " + (chon ? "text-white/70" : "text-slate-400")}>
                          · {s.hosts.length === 1 ? s.hosts[0] : `${s.hosts.length} máy`}
                        </span>
                      )}
                    </button>
                  );
                })}
              </>
            ) : (
              <button
                type="button"
                onClick={() => setMoNguon(true)}
                title="Bấm để mở rộng danh sách nguồn dữ liệu"
                className="rounded-full bg-teal-600 px-3 py-1 text-xs text-white transition hover:bg-teal-500"
              >
                {nguon.length === 0
                  ? `Tất cả (${dsNguon.data.length})`
                  : tenDangChon.length === 0
                    ? `${nguon.length} nguồn`
                    : tenDangChon.length <= 2
                      ? tenDangChon.join(", ")
                      : `${tenDangChon.slice(0, 2).join(", ")} +${tenDangChon.length - 2}`}
              </button>
            )}
          </div>
          <button
            type="button"
            aria-expanded={moNguon}
            aria-label={moNguon ? "Thu gọn nguồn dữ liệu" : "Mở rộng nguồn dữ liệu"}
            title={moNguon ? "Thu gọn nguồn dữ liệu" : "Mở rộng nguồn dữ liệu"}
            onClick={() => setMoNguon((v) => !v)}
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[hsl(var(--border))] bg-white text-slate-500 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <svg
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
              className={"h-4 w-4 transition-transform duration-200 " + (moNguon ? "rotate-180" : "")}
            >
              <path
                fillRule="evenodd"
                d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                clipRule="evenodd"
              />
            </svg>
          </button>
        </div>
      )}

      {chuPhien ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-full border border-slate-200 bg-white px-5 py-3 text-sm text-slate-600">
          <span>
            Bạn đang xem lại phiên điều tra của thành viên (có thể đào sâu log thô hoặc xuất báo cáo).
          </span>
          <button
            type="button"
            onClick={phienMoi}
            className="rounded-full bg-teal-600 px-4 py-1.5 text-xs font-medium text-white transition hover:bg-teal-500"
          >
            Bắt đầu phiên riêng để đặt câu hỏi
          </button>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
          className="flex gap-2"
        >
          <input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={
              turns.length
                ? 'Hỏi tiếp… (ví dụ: "IP đó còn làm gì khác?")'
                : "Đêm qua có IP nào đăng nhập hỏng nhiều lần rồi thành công không?"
            }
            className="flex-1 rounded-full border border-[hsl(var(--border))] bg-white px-5 py-3 text-[15px] outline-none placeholder:text-slate-400 focus:border-teal-600 focus:ring-4 focus:ring-teal-600/15"
          />
          <button
            type="submit"
            disabled={send.isPending || !prompt.trim()}
            className="rounded-full bg-teal-600 px-6 py-3 text-[15px] text-white transition hover:bg-teal-500 disabled:opacity-40"
          >
            Gửi
          </button>
        </form>
      )}
    </div>
  );
}
