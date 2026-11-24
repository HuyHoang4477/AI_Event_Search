"use client";

import { useState } from "react";
import { TokenUsage } from "@/components/token-usage";

/**
 * Timeline "tác tử đang suy nghĩ".
 *
 * Backend lưu trạng thái sau MỖI bước, nên màn hình này có **nội dung thật**
 * (bước nào, gọi công cụ gì, mất bao lâu) chứ không phải một vòng xoay.
 * Đó cũng là thứ làm cho luồng đa tác tử kiểm chứng được bằng mắt.
 */

const NODE_LABEL = {
  plan: "Hiểu câu hỏi, dựng phiếu truy vấn",
  await_approval: "Dừng chờ người duyệt",
  revalidate_edit: "Kiểm lại câu SQL",
  execute: "Chạy truy vấn trên ClickHouse",
  chart: "Dựng biểu đồ (không gọi AI)",
  security: "Phân tích an ninh, đối chiếu MITRE"
};

const TOOL_LABEL = {
  list_columns: "xem danh sách cột",
  describe_column: "xem chi tiết một cột",
  get_distinct_values: "xem các giá trị thực tế",
  get_time_bounds: "xem khoảng thời gian có dữ liệu",
  search_examples: "tra câu hỏi mẫu tương tự",
  preview_query: "chạy thử xem ra bao nhiêu dòng",
  submit_query: "nộp phiếu truy vấn",
  ask_clarification: "hỏi lại cho rõ",
  correlate_entity: "đối chiếu hoạt động của đối tượng",
  check_baseline: "so với lịch sử của chính đối tượng",
  run_probe: "chạy phép kiểm tra phát hiện",
  search_attack_knowledge: "tra tài liệu MITRE",
  get_technique_details: "tra chi tiết kỹ thuật",
  submit_assessment: "nộp kết luận"
};

export function AgentSteps({ steps = [], toolCalls = [], llm }) {
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;

  const total = steps.reduce((s, x) => s + (x.duration_ms ?? 0), 0);
  const failed = steps.filter((s) => !s.ok);

  return (
    <div className="rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))]/60">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-4 py-2.5 text-left text-xs"
      >
        <span className="text-slate-500">
          {open ? "▾" : "▸"} Tác tử đã làm gì —{" "}
          <span className="text-slate-700">
            {steps.length} bước, {toolCalls.length} lượt gọi công cụ
          </span>
          {failed.length > 0 && (
            <span className="ml-2 text-rose-600">({failed.length} bước lỗi)</span>
          )}
        </span>
        <span className="font-mono text-slate-500">
          {(total / 1000).toFixed(1)}s
          {llm?.calls ? ` · ${llm.calls} lượt gọi mô hình` : ""}
          <span className="block"><TokenUsage usage={llm?.usage} /></span>
        </span>
      </button>

      {open && (
        <div className="space-y-3 border-t border-[hsl(var(--border))] px-4 py-3">
          <ol className="space-y-1.5">
            {steps.map((s) => (
              <li key={s.seq} className="flex items-start gap-2 text-[11px]">
                <span className={s.ok ? "text-emerald-600" : "text-rose-600"}>
                  {s.ok ? "✓" : "✕"}
                </span>
                <div className="flex-1">
                  <span className="text-slate-700">
                    {NODE_LABEL[s.node] ?? s.node}
                  </span>
                  {s.detail && (
                    <div className="text-slate-500">{s.detail}</div>
                  )}
                </div>
                <span className="font-mono text-slate-500">{s.duration_ms}ms</span>
              </li>
            ))}
          </ol>

          {toolCalls.length > 0 && (
            <div className="space-y-1 border-t border-[hsl(var(--border))]/50 pt-2.5">
              <div className="text-slate-500 text-xs font-semibold">
                Công cụ đã gọi
              </div>
              {toolCalls.map((t) => (
                <div key={t.seq} className="flex items-center gap-2 text-[11px]">
                  <span className={t.ok ? "text-emerald-600" : "text-rose-600"}>
                    {t.ok ? "✓" : "✕"}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
                    {t.agent === "security" ? "an ninh" : "dữ liệu"}
                  </span>
                  <span className="text-slate-700">
                    {TOOL_LABEL[t.tool_name] ?? t.tool_name}
                  </span>
                  {t.error_code && (
                    <span className="text-rose-600">{t.error_code}</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
