"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  clearSessionContext,
  getSession,
  listSessions,
  listSources,
  postChat
} from "@/lib/api/chat";
import { ModelPicker } from "./model-picker";
import { TurnBubble } from "./turn-bubble";

const GOI_Y = [
  "IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công?",
  "IP nào quét nhiều cổng khác nhau nhất?",
  "Vẽ biểu đồ số lần đăng nhập hỏng theo từng giờ",
  "Máy nào đang bị dò mật khẩu vậy?"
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
  // Nguồn dữ liệu được chọn. Rỗng = hỏi trên mọi nguồn.
  const [nguon, setNguon] = useState([]);
  // Mô hình người dùng chọn. null = theo cấu hình máy chủ (.env).
  // Chỉ giữ TÊN — khoá API không bao giờ đi qua trình duyệt.
  const [moHinh, setMoHinh] = useState({ provider: null, model: null });
  const endRef = useRef(null);

  const dsNguon = useQuery({
    queryKey: ["sources"],
    queryFn: listSources,
    staleTime: 60000
  });

  // ĐÃ VẤP: các lượt chỉ sống trong bộ nhớ trình duyệt, nên tải lại trang là
  // mất sạch — dù máy chủ đã lưu đủ trong PostgreSQL. Khối này lấy lại được.
  const lichSu = useQuery({
    queryKey: ["sessions"],
    queryFn: () => listSessions(30),
    enabled: moLichSu,
    staleTime: 10000
  });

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
          code: error?.response?.data?.error?.code ?? "NETWORK_ERROR",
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
      setTurns(
        (data.turns ?? []).map((t) => ({
          run_id: t.run_id,
          session_id: id,
          turn_index: t.turn_index,
          prompt: t.prompt,
          status: t.status,
          steps: [],
          tool_calls: []
        }))
      );
      setMoLichSu(false);
      setFallback(null);
    }
  });

  function submit(text) {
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
    if (sessionId) {
      try {
        await clearSessionContext(sessionId);
      } catch {
        /* xoá ngữ cảnh hỏng thì vẫn cho bắt đầu phiên mới ở giao diện */
      }
    }
    setTurns([]);
    setSessionId(null);
    setFallback(null);
  }

  return (
    <div className="flex h-[calc(100vh-9rem)] flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Điều tra</h2>
          <p className="text-xs text-slate-500">
            Hỏi bằng tiếng Việt. Mọi truy vấn đều chờ bạn duyệt trước khi chạy.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMoLichSu((v) => !v)}
            className="rounded-lg border border-[hsl(var(--border))] px-3 py-1.5 text-xs text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
          >
            {moLichSu ? "Đóng lịch sử" : "Lịch sử hội thoại"}
          </button>
          {turns.length > 0 && (
            <button
              type="button"
              onClick={phienMoi}
              className="rounded-lg border border-[hsl(var(--border))] px-3 py-1.5 text-xs text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
              title="Bắt đầu một phiên mới. Phiên cũ vẫn giữ trong lịch sử."
            >
              Phiên mới
            </button>
          )}
        </div>
      </div>

      {moLichSu && (
        <div className="max-h-64 space-y-1 overflow-y-auto rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-2">
          {lichSu.isLoading && (
            <p className="p-2 text-xs text-slate-500">Đang tải…</p>
          )}
          {lichSu.isError && (
            <p className="p-2 text-xs text-rose-700">Không tải được lịch sử.</p>
          )}
          {lichSu.data?.length === 0 && (
            <p className="p-2 text-xs text-slate-500">
              Chưa có phiên nào. Hỏi một câu để bắt đầu.
            </p>
          )}
          {lichSu.data?.map((s) => (
            <button
              key={s.session_id}
              type="button"
              onClick={() => moPhien.mutate(s.session_id)}
              className={
                "flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left transition hover:bg-slate-50 " +
                (s.session_id === sessionId ? "bg-teal-50" : "")
              }
            >
              <span className="truncate text-xs text-slate-700">{s.title}</span>
              <span className="shrink-0 text-[11px] text-slate-500">
                {s.turn_count} lượt · {khiNao(s.updated_at)}
              </span>
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 space-y-6 overflow-y-auto pr-1">
        {turns.length === 0 && !send.isPending && !moPhien.isPending && (
          <div className="space-y-3 rounded-xl border border-dashed border-[hsl(var(--border))] p-6">
            <p className="text-sm text-slate-500">Thử một trong các câu sau:</p>
            <div className="flex flex-wrap gap-2">
              {GOI_Y.map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => submit(g)}
                  className="rounded-lg bg-slate-100 px-3 py-1.5 text-left text-xs text-slate-700 transition hover:bg-slate-200"
                >
                  {g}
                </button>
              ))}
            </div>
          </div>
        )}

        {moPhien.isPending && (
          <p className="text-sm text-slate-500">Đang mở phiên…</p>
        )}

        {turns.map((run) => (
          <TurnBubble key={run.run_id} initialRun={run} onFollowUp={submit} />
        ))}

        {pendingPrompt && send.isPending && (
          <div className="space-y-3">
            <div className="flex justify-end">
              <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-teal-50 px-4 py-2.5 text-sm text-slate-900">
                {pendingPrompt}
              </div>
            </div>
            <div role="status" aria-live="polite" className="flex items-center gap-2 text-sm text-teal-600">
              <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
              Đang gửi câu hỏi tới trợ lý…
            </div>
          </div>
        )}

        {fallback?.prompt && (
          <div className="flex justify-end">
            <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-teal-50 px-4 py-2.5 text-sm text-slate-900">
              {fallback.prompt}
            </div>
          </div>
        )}

        {/* Đường lùi khi không gọi được mô hình — đúng kịch bản Demo 3. */}
        {fallback && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
            <p className="text-sm font-medium text-amber-800">
              Dịch vụ AI không dùng được
            </p>
            <p className="mt-1 text-xs text-slate-600">{fallback.error}</p>
            <p className="mt-2 text-[11px] text-slate-500">
              Mã lỗi: <code className="text-slate-600">{fallback.code}</code>.
              Bạn vẫn tra cứu log bằng bộ lọc bấm chọn ở trang Tra cứu được —
              đường đó không phụ thuộc vào AI.
            </p>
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
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-500">Nguồn dữ liệu:</span>
          <button
            type="button"
            onClick={() => setNguon([])}
            className={
              "rounded-md px-2 py-1 text-[11px] transition " +
              (nguon.length === 0
                ? "bg-teal-50 font-medium text-teal-700"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200")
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
                  "rounded-md px-2 py-1 text-[11px] transition " +
                  (chon
                    ? "bg-teal-50 font-medium text-teal-700"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200")
                }
              >
                {tenNguon(s)}
                <span className="ml-1 text-slate-400">{s.event_count.toLocaleString("vi-VN")}</span>
                {s.hosts?.length > 0 && (
                  <span className="ml-1 text-slate-400">
                    · {s.hosts.length === 1 ? s.hosts[0] : `${s.hosts.length} máy`}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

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
          className="flex-1 rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] px-4 py-3 text-sm outline-none placeholder:text-slate-400 focus:border-teal-500"
        />
        <button
          type="submit"
          disabled={send.isPending || !prompt.trim()}
          className="rounded-xl bg-teal-600 px-5 py-3 text-sm font-semibold text-white transition hover:bg-teal-700 disabled:opacity-40"
        >
          Gửi
        </button>
      </form>
    </div>
  );
}
