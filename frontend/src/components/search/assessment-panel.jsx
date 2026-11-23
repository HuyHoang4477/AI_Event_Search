"use client";

/**
 * Thẻ kết luận MITRE ATT&CK.
 *
 * Bốn khối, và thứ tự có chủ đích:
 *   1. Kỹ thuật + mức độ    — kết luận
 *   2. Chuỗi tấn công       — CÂU CHUYỆN, thứ thuyết phục nhất
 *   3. Bằng chứng           — số liệu, kèm tỉ lệ kiểm chứng được
 *   4. Khuyến nghị          — kèm mã Mxxxx của MITRE
 *
 * Khối 3 là khối đáng nói nhất khi phản biện: mỗi con số AI trích dẫn đều
 * được đối chiếu ngược với kết quả phép kiểm tra, và tỉ lệ khớp hiện ngay
 * trên màn hình. Nó biến câu hỏi "AI có bịa số không?" thành một con số.
 */

const SEVERITY = {
  critical: { label: "Nghiêm trọng", cls: "bg-rose-50 text-rose-700 border-rose-200" },
  high:     { label: "Cao",          cls: "bg-orange-50 text-orange-700 border-orange-200" },
  medium:   { label: "Trung bình",   cls: "bg-amber-500/20 text-amber-700 border-amber-500/40" },
  low:      { label: "Thấp",         cls: "bg-sky-50 text-sky-700 border-sky-200" },
  informational: { label: "Thông tin", cls: "bg-slate-100 text-slate-700 border-slate-300" }
};

const CONFIDENCE = { high: "Tin cậy cao", medium: "Tin cậy vừa", low: "Tin cậy thấp" };

const PRIORITY = {
  immediate: { label: "Làm ngay", cls: "bg-rose-50 text-rose-700" },
  short_term: { label: "Ngắn hạn", cls: "bg-amber-500/20 text-amber-700" },
  long_term: { label: "Dài hạn", cls: "bg-slate-100 text-slate-700" }
};

/**
 * Phần TRẢ LỜI cho người hỏi: câu tóm tắt → vài ý chính → phân tích chi tiết (thu gọn).
 * Kết luận cũ chưa có `summary` thì hiện `reasoning` như trước, nhưng chia dòng cho dễ đọc.
 */
function Answer({ a }) {
  const points = (a.key_points ?? []).filter(Boolean);
  if (!a.summary) {
    return a.reasoning ? (
      <p className="whitespace-pre-line text-sm leading-7 text-slate-700">{a.reasoning}</p>
    ) : null;
  }
  return (
    <div className="space-y-3">
      <p className="text-[15px] leading-7 text-slate-900">{a.summary}</p>
      {points.length > 0 && (
        <ul className="space-y-1.5">
          {points.map((p) => (
            <li key={p} className="flex gap-2.5 text-sm leading-6 text-slate-700">
              <span aria-hidden="true" className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600" />
              <span>{p}</span>
            </li>
          ))}
        </ul>
      )}
      {a.reasoning && (
        <details className="group rounded-lg bg-slate-50 px-3 py-2">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800">
            <span aria-hidden="true" className="transition group-open:rotate-90">›</span>
            Phân tích chi tiết (cho chuyên viên)
          </summary>
          <p className="mt-2 whitespace-pre-line text-xs leading-6 text-slate-600">{a.reasoning}</p>
        </details>
      )}
    </div>
  );
}

export function AssessmentPanel({ assessment, evidenceVerification }) {
  if (!assessment) return null;

  // "none" là một câu trả lời HỢP LỆ và có giá trị. Một hệ thống chỉ biết kêu
  // tấn công là một hệ thống vô dụng trong SOC thật.
  // AI nói "none" nhưng phép kiểm tra CỐ ĐỊNH (không AI) đã kích hoạt: không hiện
  // nhãn an toàn. Có thể là báo động giả — nhưng cũng có thể dữ liệu log đã
  // chèn lệnh khiến AI kết luận sai. Để chuyên viên quyết.
  const fired = assessment.triggered_probes ?? [];
  if (assessment.technique_id === "none" && fired.length > 0) {
    return (
      <div className="space-y-3 rounded-[22px] border border-amber-300 bg-amber-50 p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
          <span aria-hidden="true">⚠</span>
          Cần chuyên viên xem lại
        </div>
        <p className="text-[15px] leading-[1.47] text-amber-900">
          Phép kiểm tra cố định{" "}
          {fired.map((t) => (
            <code key={t} className="mx-0.5 rounded bg-white/70 px-1.5 py-0.5 font-mono text-[13px]">{t}</code>
          ))}{" "}
          đã kích hoạt, nhưng AI kết luận không có tấn công. Hãy kiểm tra số liệu
          trước khi bỏ qua cảnh báo.
        </p>
        {(assessment.summary || assessment.reasoning) && <Answer a={assessment} />}
      </div>
    );
  }

  if (assessment.technique_id === "none") {
    return (
      <div className="space-y-3 rounded-[22px] border border-[hsl(var(--border))] bg-white p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-emerald-700">
          <span aria-hidden="true" className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-600 text-[11px] text-white">✓</span>
          Không phát hiện dấu hiệu tấn công
        </div>
        {assessment.summary || assessment.reasoning ? <Answer a={assessment} /> : (
          <p className="text-sm text-slate-600">Số liệu phù hợp với hoạt động bình thường trong khoảng thời gian này.</p>
        )}
      </div>
    );
  }

  const sev = SEVERITY[assessment.severity] ?? SEVERITY.medium;
  const ev = evidenceVerification;

  return (
    <div className="space-y-4 rounded-[22px] border border-[hsl(var(--border))] bg-[hsl(var(--card))] p-6">
      {/* 1. Kết luận */}
      <div className="flex flex-wrap items-center gap-2">
        <a
          href={`https://attack.mitre.org/techniques/${assessment.technique_id.replace(".", "/")}/`}
          target="_blank"
          rel="noreferrer"
          className="rounded-md bg-violet-50 px-2.5 py-1 font-mono text-sm font-semibold text-violet-700 hover:bg-violet-100"
        >
          {assessment.technique_id}
        </a>
        <span className="text-sm font-semibold text-slate-900">
          {assessment.technique_name}
        </span>
        <span className={`rounded-md border px-2 py-0.5 text-xs font-medium ${sev.cls}`}>
          {sev.label}
        </span>
        <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
          {CONFIDENCE[assessment.confidence] ?? assessment.confidence}
        </span>
        {assessment.tactic && (
          <span className="text-xs text-slate-500">chiến thuật: {assessment.tactic}</span>
        )}
      </div>

      <Answer a={assessment} />

      {assessment.affected_entities?.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-slate-500">Đối tượng liên quan:</span>
          {assessment.affected_entities.map((e) => (
            <code key={e} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-teal-700">
              {e}
            </code>
          ))}
        </div>
      )}

      {/* 2. Chuỗi tấn công — câu chuyện */}
      {assessment.attack_chain?.length > 0 && (
        <div className="space-y-2">
          <h5 className="font-semibold text-slate-500 text-xs">
            Chuỗi tấn công
          </h5>
          <ol className="space-y-1.5">
            {assessment.attack_chain.map((s) => (
              <li key={s.step} className="flex items-start gap-2.5 text-xs">
                <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-violet-50 font-mono text-[10px] text-violet-700">
                  {s.step}
                </span>
                <div>
                  <span className="font-mono text-violet-700">{s.technique}</span>
                  {s.time && <span className="ml-2 text-slate-500">{s.time}</span>}
                  <div className="text-slate-700">{s.detail}</div>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}

      {/* 3. Bằng chứng + tỉ lệ kiểm chứng được */}
      {assessment.evidence?.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h5 className="font-semibold text-slate-500 text-xs">
              Bằng chứng
            </h5>
            {ev && (
              <span
                className={
                  "rounded px-2 py-0.5 text-[11px] " +
                  (ev.unverified === 0
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700")
                }
                title="Mỗi con số AI trích dẫn được đối chiếu ngược với kết quả phép kiểm tra. Số nào không khớp sẽ hạ độ tin cậy của cả kết luận."
              >
                {ev.total - ev.unverified}/{ev.total} con số kiểm chứng được
              </span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-[11px]">
              <thead className="text-slate-500">
                <tr className="border-b border-[hsl(var(--border))]">
                  <th className="py-1 text-left font-medium">Dấu hiệu</th>
                  <th className="py-1 text-right font-medium">Quan sát</th>
                  <th className="py-1 text-right font-medium">Ngưỡng</th>
                  <th className="py-1 text-left font-medium">Đối tượng</th>
                  <th className="py-1 text-left font-medium">Nguồn</th>
                </tr>
              </thead>
              <tbody className="text-slate-700">
                {assessment.evidence.map((e, i) => (
                  <tr key={i} className="border-b border-[hsl(var(--border))]/40">
                    <td className="py-1 font-mono">{e.signal}</td>
                    <td className="py-1 text-right font-mono font-semibold text-teal-700">
                      {e.observed_value}
                    </td>
                    <td className="py-1 text-right font-mono text-slate-500">
                      {e.threshold ?? "—"}
                    </td>
                    <td className="py-1 font-mono text-slate-500">{e.entity}</td>
                    <td className="py-1 font-mono text-slate-500">{e.source_probe}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 4. Khuyến nghị — phải có mã MITRE, không phải lời khuyên chung chung */}
      {assessment.recommended_actions?.length > 0 && (
        <div className="space-y-2">
          <h5 className="font-semibold text-slate-500 text-xs">
            Khuyến nghị
          </h5>
          <ul className="space-y-1.5">
            {assessment.recommended_actions.map((a, i) => {
              const p = PRIORITY[a.priority] ?? PRIORITY.short_term;
              return (
                <li key={i} className="flex items-start gap-2 text-xs">
                  <span className={`rounded px-1.5 py-0.5 text-[10px] ${p.cls}`}>
                    {p.label}
                  </span>
                  <span className="text-slate-700">{a.action}</span>
                  {a.mitre_mitigation_id && (
                    <a
                      href={`https://attack.mitre.org/mitigations/${a.mitre_mitigation_id}/`}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-[10px] text-violet-600 hover:text-violet-700"
                    >
                      {a.mitre_mitigation_id}
                    </a>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {assessment.false_positive_considerations && (
        <p className="rounded-lg bg-slate-50 p-2.5 text-[11px] text-slate-500">
          <span className="font-medium text-slate-700">Khả năng báo động giả: </span>
          {assessment.false_positive_considerations}
        </p>
      )}
    </div>
  );
}
