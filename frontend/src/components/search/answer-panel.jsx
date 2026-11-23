"use client";

/**
 * Câu trả lời bằng lời — phong cách Apple (docs/apple.DESIGN.md).
 *
 * Thứ bậc bằng CỠ và ĐỘ ĐẬM chữ, không bằng màu hay viền:
 *   1. Câu kết luận   — kiểu heading-md (24px, 600, kéo sát): đọc một câu là biết.
 *   2. Phần giải thích — body-md (17px, 400).
 *   3. Ý chính         — khối nền #F5F5F7, con số đậm màu mực.
 *   4. Hỏi tiếp        — nút viên thuốc viền xanh.
 * Không bóng đổ: thẻ trắng nổi trên nền trang #F5F5F7 nhờ màu, không nhờ shadow.
 */

// Số (kể cả 1.609, 03:11, 2026-03-07) và cụm trong ngoặc kép ("blocked").
const TOKEN = /("[^"\n]{1,40}"|\d[\d.,:/-]*\d|\d)/g;

function Rich({ text }) {
  const parts = String(text).split(TOKEN);
  return parts.map((p, i) => {
    if (i % 2 === 0) return p;
    if (p.startsWith('"')) {
      return (
        <code key={i} className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[0.85em] text-slate-800">
          {p.slice(1, -1)}
        </code>
      );
    }
    return (
      <strong key={i} className="font-semibold text-slate-950">
        {p}
      </strong>
    );
  });
}

/** Tách câu đầu làm câu kết luận. Chỉ cắt ở dấu câu + khoảng trắng, nên
 *  "1.609" hay "2026-03-07" không bị cắt nhầm. */
function splitLead(text) {
  const m = String(text).match(/^(.+?[.!?])\s+(.+)$/s);
  return m ? [m[1], m[2]] : [text, ""];
}

export function AnswerPanel({ answer, onFollowUp, safe }) {
  if (!answer?.answer) return null;
  const [lead, rest] = splitLead(answer.answer);
  const points = (answer.key_points ?? []).filter(Boolean);
  const followUps = (answer.follow_ups ?? []).filter(Boolean);
  const bad = answer.unverified_numbers ?? [];

  return (
    <section
      aria-label="Câu trả lời"
      className="animate-fade-in rounded-[22px] border border-[hsl(var(--border))] bg-white px-6 py-6 sm:px-8 sm:py-7"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-xs font-semibold text-teal-600">Trả lời</span>
        {safe && (
          <span className="inline-flex items-center gap-1 text-xs text-slate-500">
            <span aria-hidden="true" className="text-[#248A3D]">✓</span>
            Không phát hiện dấu hiệu tấn công
          </span>
        )}
      </div>

      <p className="mt-2 font-display text-[22px] font-semibold leading-[1.22] tracking-apple-tight text-slate-950 sm:text-2xl sm:leading-[1.17]">
        <Rich text={lead} />
      </p>

      {rest && (
        <p className="mt-3 text-[17px] leading-[1.47] tracking-apple-body text-slate-600">
          <Rich text={rest} />
        </p>
      )}

      {points.length > 0 && (
        <ul className="mt-5 space-y-2.5 rounded-2xl bg-slate-100 px-5 py-4">
          {points.map((p) => (
            <li key={p} className="flex gap-3 text-[15px] leading-[1.47] text-slate-800">
              <span aria-hidden="true" className="mt-[0.6em] h-1 w-1 shrink-0 rounded-full bg-slate-400" />
              <span>
                <Rich text={p} />
              </span>
            </li>
          ))}
        </ul>
      )}

      {bad.length > 0 && (
        <p className="mt-3 text-xs text-slate-500">
          Lưu ý: số {bad.join(", ")} trong phần giải thích không khớp với số liệu — hãy
          dựa vào bảng phía trên.
        </p>
      )}

      {followUps.length > 0 && onFollowUp && (
        <div className="mt-6">
          <p className="text-xs font-semibold text-slate-500">Hỏi tiếp</p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {followUps.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => onFollowUp(q)}
                className="group inline-flex items-center gap-1 rounded-full border border-teal-600 px-4 py-1.5 text-left text-sm text-teal-700 transition hover:bg-teal-600 hover:text-white"
              >
                {q}
                <span aria-hidden="true" className="transition group-hover:translate-x-0.5">›</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
