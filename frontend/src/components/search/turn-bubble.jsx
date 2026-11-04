"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { approveRun, drilldown, getRun, isTerminal, rejectRun } from "@/lib/api/chat";
import { AgentSteps } from "./agent-steps";
import { ApprovalPanel } from "./approval-panel";
import { AssessmentPanel } from "./assessment-panel";
import { ChartPanel } from "./chart-panel";
import { DrilldownPanel } from "./drilldown-panel";
import { MarkdownContent } from "./markdown-content";
import { ResultTable } from "./result-table";

/**
 * Một lượt hỏi–đáp trong khung chat.
 *
 * Tự hỏi lại `GET /api/runs/{id}` mỗi giây cho tới khi lượt chạy dừng ở một
 * trạng thái kết thúc. Dùng cách hỏi lại thay vì SSE: react-query đã có sẵn,
 * hỏi lại là năm dòng code và dễ gỡ lỗi.
 */
export function TurnBubble({ initialRun, onFollowUp }) {
  const [dd, setDd] = useState(null);
  // Đã bấm Duyệt/Từ chối chưa. Cần biết vì `awaiting_approval` vừa là trạng
  // thái NGHỈ (trước khi duyệt) vừa là trạng thái ĐANG CHẠY (ngay sau khi
  // duyệt, trước khi máy chủ kịp ghi 'executing').
  const [daGui, setDaGui] = useState(false);
  const qc = useQueryClient();

  const { data: run = initialRun } = useQuery({
    queryKey: ["run", initialRun.run_id],
    queryFn: () => getRun(initialRun.run_id),
    initialData: initialRun,
    refetchInterval: (q) => {
      const st = q.state.data?.status;
      if (!st) return 1000;
      // ĐÃ VẤP: `awaiting_approval` nằm trong danh sách trạng thái nghỉ, nên
      // sau khi bấm Duyệt thì giao diện NGỪNG hỏi lại — màn hình đứng im ở
      // bảng duyệt, không báo gì. Người dùng tưởng chưa ăn nên bấm lần nữa,
      // và lần đó trả 409.
      //
      // Đúng ra: bấm Duyệt rồi thì đó không còn là trạng thái nghỉ nữa.
      if (daGui && st === "awaiting_approval") return 1000;
      return isTerminal(st) ? false : 1000;
    }
  });

  const lamMoi = () =>
    qc.invalidateQueries({ queryKey: ["run", initialRun.run_id] });

  const approve = useMutation({
    mutationFn: (sql) => approveRun(run.run_id, sql),
    onMutate: () => setDaGui(true),
    onSuccess: lamMoi,
    // Duyệt hỏng thì phải cho bấm lại được, không khoá cứng nút.
    onError: () => setDaGui(false)
  });
  const reject = useMutation({
    mutationFn: (r) => rejectRun(run.run_id, r),
    onMutate: () => setDaGui(true),
    onSuccess: lamMoi,
    onError: () => setDaGui(false)
  });

  const ddMut = useMutation({
    mutationFn: (row) => drilldown(run.run_id, row),
    onSuccess: (data) => setDd(data)
  });

  const running = ["planning", "executing", "analyzing"].includes(run.status);

  return (
    <div className="space-y-3">
      {/* Câu hỏi của người */}
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-teal-50 px-4 py-2.5 text-sm text-slate-900">
          {run.prompt}
          {/* Cho chuyên viên THẤY hệ thống hiểu "IP đó" là gì, và sửa lại nếu
              hiểu sai. Không có dòng này thì đa lượt thành hộp đen. */}
          {run.context_used?.based_on_turn && (
            <div className="mt-1 text-[11px] text-teal-700">
              ↳ dựa trên lượt {run.context_used.based_on_turn}
              {run.context_used.entities_referenced?.length > 0 &&
                ` · ${run.context_used.entities_referenced.join(", ")}`}
            </div>
          )}
        </div>
      </div>

      {/* Trả lời của hệ thống */}
      <div className="space-y-3">
        {running && (
          <div className="flex items-center gap-2 text-sm text-teal-600">
            <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
            {run.status === "planning" && "Đang hiểu câu hỏi…"}
            {run.status === "executing" && "Đang chạy truy vấn…"}
            {run.status === "analyzing" && "Đang phân tích an ninh…"}
          </div>
        )}

        {run.status === "needs_clarification" && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
            <p className="text-sm text-amber-800">{run.clarification?.question}</p>
            {run.clarification?.suggestions?.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {run.clarification.suggestions.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => onFollowUp?.(s)}
                    className="rounded-md bg-amber-50 px-2 py-1 text-[11px] text-amber-800 hover:bg-amber-100"
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {run.status === "awaiting_approval" && !daGui && (
          <ApprovalPanel
            run={run}
            busy={approve.isPending || reject.isPending}
            onApprove={(sql) => approve.mutate(sql)}
            onReject={(r) => reject.mutate(r)}
          />
        )}

        {/* Đã bấm nhưng máy chủ chưa kịp đổi trạng thái. Không có khối này
            thì màn hình trống một nhịp và người dùng tưởng bấm hụt. */}
        {run.status === "awaiting_approval" && daGui && (
          <div className="flex items-center gap-2 text-sm text-teal-700">
            <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
            Đã duyệt — đang chạy truy vấn…
          </div>
        )}

        {(approve.isError || reject.isError) && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
            Không gửi được yêu cầu. Kiểm tra máy chủ rồi thử lại.
          </div>
        )}

        {run.status === "rejected" && (
          <div className="rounded-xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-3 text-sm text-slate-500">
            Đã từ chối — không truy vấn nào được chạy.
            {run.reject_reason && (
              <span className="text-slate-500"> Lý do: {run.reject_reason}</span>
            )}
          </div>
        )}

        {run.status === "failed" && (
          <div className="space-y-2 rounded-xl border border-rose-200 bg-rose-50 p-4">
            <p className="text-sm font-medium text-rose-700">Không thực hiện được</p>
            <MarkdownContent
              className="text-sm leading-relaxed text-slate-600"
            >
              {run.error}
            </MarkdownContent>
            {run.guardrail && !run.guardrail.passed && (
              <p className="text-[11px] text-slate-500">
                Câu lệnh bị bộ kiểm duyệt chặn. Nếu bạn cần xem dòng log thật,
                dùng nút <strong>Đào sâu</strong> ở bảng kết quả hoặc trang Tra cứu
                — đường đó dành cho con người và được phép trả về log thô.
              </p>
            )}
          </div>
        )}

        {run.result && (
          <ResultTable
            result={run.result}
            onDrilldown={(row) => ddMut.mutate(row)}
          />
        )}

        {run.chart && (
          <ChartPanel chart={run.chart} onPointClick={(row) => ddMut.mutate(row)} />
        )}

        <DrilldownPanel
          data={dd}
          loading={ddMut.isPending}
          error={ddMut.isError ? "Không tải được log thô." : null}
          onClose={() => {
            setDd(null);
            ddMut.reset();
          }}
        />

        <AssessmentPanel
          assessment={run.assessment}
          evidenceVerification={run.evidence_verification}
        />

        <AgentSteps
          steps={run.steps}
          toolCalls={run.tool_calls}
          llm={run.llm}
        />
      </div>
    </div>
  );
}
