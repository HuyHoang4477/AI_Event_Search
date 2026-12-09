"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { approveRun, drilldown, getRun, isTerminal, rejectRun } from "@/lib/api/chat";
import { exportInvestigationAndDownload } from "@/lib/api/reports";
import { AgentSteps } from "./agent-steps";
import { ApprovalPanel } from "./approval-panel";
import { AnswerPanel } from "./answer-panel";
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

  const [exportingFmt, setExportingFmt] = useState(null);
  const [exportErr, setExportErr] = useState("");
  async function xuatBaoCao(fmt) {
    setExportErr("");
    setExportingFmt(fmt);
    try {
      await exportInvestigationAndDownload({ runId: run.run_id, format: fmt });
    } catch {
      setExportErr("Không xuất được báo cáo. Kiểm tra kết nối máy chủ.");
    } finally {
      setExportingFmt(null);
    }
  }

  const running = ["planning", "executing", "analyzing"].includes(run.status);
  // Bước cuối ĐÃ XONG cho biết bước nào đang chạy: chart xong → đang viết câu
  // trả lời; narrate xong → đang kiểm tra an ninh.
  const lastStep = run.steps?.length ? run.steps[run.steps.length - 1].node : null;
  const dangLam =
    run.status === "planning" ? "Đang hiểu câu hỏi…"
    : run.status === "executing" ? "Đang chạy truy vấn…"
    : lastStep === "narrate" || run.answer
      ? "Đang kiểm tra thêm dấu hiệu tấn công…"
      : "Đang viết câu trả lời…";

  // Tự cuộn tới khối vừa xuất hiện — chỉ khi nó xuất hiện TRONG LÚC đang xem
  // (đã thấy lượt này chạy), không cuộn khi mở lại phiên cũ.
  const answerRef = useRef(null);
  const assessRef = useRef(null);
  const sawRunning = useRef(running);
  if (running) sawRunning.current = true;
  const hasAnswer = Boolean(run.answer?.answer);
  const hasAssess = Boolean(run.assessment);
  useEffect(() => {
    if (hasAnswer && sawRunning.current)
      answerRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [hasAnswer]);
  useEffect(() => {
    if (hasAssess && sawRunning.current && assessRef.current)
      assessRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [hasAssess]);

  return (
    <div className="space-y-4">
      {/* Câu hỏi của người */}
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-[20px] rounded-br-md bg-teal-600 px-4 py-2.5 text-[15px] leading-snug text-white">
          {run.prompt}
          {/* Cho chuyên viên THẤY hệ thống hiểu "IP đó" là gì, và sửa lại nếu
              hiểu sai. Không có dòng này thì đa lượt thành hộp đen. */}
          {run.context_used?.based_on_turn && (
            <div className="mt-1 text-[11px] text-white/75">
              ↳ dựa trên lượt {run.context_used.based_on_turn}
              {run.context_used.entities_referenced?.length > 0 &&
                ` · ${run.context_used.entities_referenced.join(", ")}`}
            </div>
          )}
        </div>
      </div>

      {/* Trả lời của hệ thống */}
      <div className="space-y-3">
        {running && !run.result && !run.answer && (
          <div role="status" aria-live="polite" className="flex items-center gap-2 text-sm text-slate-500">
            <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
            {dangLam}
          </div>
        )}

        {run.status === "needs_clarification" && (
          <div className="rounded-2xl border border-[hsl(var(--border))] bg-white p-5">
            <p className="text-[17px] leading-[1.47] text-slate-900">{run.clarification?.question}</p>
            {run.clarification?.suggestions?.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {run.clarification.suggestions.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => onFollowUp?.(s)}
                    className="rounded-full border border-teal-600 px-4 py-1.5 text-sm text-teal-700 transition hover:bg-teal-600 hover:text-white"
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
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
            Đã duyệt — đang chạy truy vấn…
          </div>
        )}

        {(approve.isError || reject.isError) && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
            {approve.error?.response?.status === 429
              ? approve.error.response.data?.detail
              : "Không gửi được yêu cầu. Kiểm tra máy chủ rồi thử lại."}
          </div>
        )}

        {run.status === "rejected" && (
          <div className="rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-4 text-sm text-slate-500">
            Đã từ chối — không truy vấn nào được chạy.
            {run.reject_reason && (
              <span className="text-slate-500"> Lý do: {run.reject_reason}</span>
            )}
          </div>
        )}

        {run.status === "failed" && (
          <div className="space-y-2 rounded-2xl border border-rose-200 bg-rose-50 p-5">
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

        {/* THỨ TỰ = THỨ TỰ KẾT QUẢ VỀ: bảng → biểu đồ → câu trả lời → thẻ an
            ninh. ĐÃ VẤP: câu trả lời từng đặt TRÊN bảng, nhưng nó về SAU bảng
            vài giây — người dùng đang nhìn biểu đồ ở dưới nên không biết phía
            trên vừa có chữ. Khối mới luôn nối vào cuối và tự cuộn tới. */}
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

        {run.answer?.answer && (
          <div ref={answerRef} className="scroll-mt-4">
            <AnswerPanel
              answer={run.answer}
              onFollowUp={onFollowUp}
              safe={
            run.assessment?.technique_id === "none" &&
            !run.assessment?.triggered_probes?.length
          }
            />
          </div>
        )}

        {/* Kết luận "không có tấn công" đã là nhãn ✓ trong khối trả lời; chỉ vẽ
            thẻ an ninh riêng khi có kỹ thuật tấn công thật, hoặc khi không có
            lời diễn giải. */}
        {run.assessment &&
          !(run.answer?.answer && run.assessment.technique_id === "none" &&
            !run.assessment.triggered_probes?.length) && (
          <div ref={assessRef} className="scroll-mt-4">
            <AssessmentPanel
              assessment={run.assessment}
              evidenceVerification={run.evidence_verification}
            />
          </div>
        )}

        {/* Việc đang làm luôn ở CUỐI — đúng chỗ khối tiếp theo sẽ hiện ra. */}
        {running && (run.result || run.answer) && (
          <div role="status" aria-live="polite" className="flex items-center gap-2 text-sm text-slate-500">
            <span className="h-2 w-2 animate-pulse rounded-full bg-teal-500" />
            {dangLam}
          </div>
        )}

        {run.status === "done" && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-[11px] font-medium text-slate-500">Xuất báo cáo:</span>
            {["pdf", "md", "json"].map((fmt) => (
              <button
                key={fmt}
                type="button"
                disabled={Boolean(exportingFmt)}
                onClick={() => xuatBaoCao(fmt)}
                className={
                  "rounded-lg border px-2.5 py-1 text-[11px] font-medium uppercase transition disabled:opacity-50 " +
                  (fmt === "pdf"
                    ? "border-teal-200 bg-teal-50 text-teal-800 hover:bg-teal-100"
                    : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50")
                }
              >
                {exportingFmt === fmt ? "Đang tạo…" : fmt}
              </button>
            ))}
            {exportErr && <span className="text-[11px] text-rose-600">{exportErr}</span>}
          </div>
        )}

        <AgentSteps
          steps={run.steps}
          toolCalls={run.tool_calls}
          llm={run.llm}
        />
      </div>
    </div>
  );
}
