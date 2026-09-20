"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getModels } from "@/lib/api/chat";

/**
 * Chọn mô hình cho lượt hỏi.
 *
 * ## Người đọc màn hình này là chuyên viên SOC
 *
 * Họ không biết `.env` là gì và cũng không sửa được nó — đó là việc của người
 * vận hành hệ thống. Nên mô hình chưa bật được thì chỉ nói **trạng thái** và
 * **hỏi ai**, không nói tên biến môi trường. Tên biến có trong `admin_hint`
 * của API, dành cho người vận hành đọc qua công cụ của họ.
 *
 * Bảo một người phải làm một việc họ không làm được, bằng một thuật ngữ họ
 * không có ngữ cảnh để hiểu, thì tệ hơn là không nói gì.
 *
 * ## Mô hình chưa bật vẫn HIỆN RA
 *
 * Ẩn đi thì người dùng không biết hệ thống hỗ trợ nó và có thể yêu cầu bật.
 * Một danh sách ngắn bị mất không giải thích thì khó hiểu hơn một dòng chữ
 * "chưa được bật".
 *
 * ## Khoá API không nằm ở đây, và đó là chủ ý
 *
 * Giao diện chỉ gửi **tên** nhà cung cấp và tên mô hình. Ba lý do không cho
 * nhập khoá dù tiện hơn:
 *
 * 1. Khoá nhập trên trình duyệt phải đi qua mạng mỗi lượt hỏi, nằm trong bộ
 *    nhớ trình duyệt, và rất dễ bị lưu nhầm vào `localStorage`.
 * 2. Khoá là bí mật của TỔ CHỨC, không phải của người dùng. Mỗi chuyên viên
 *    tự dán khoá riêng nghĩa là không ai quản được chi phí và không thu hồi
 *    được khi có người nghỉ việc.
 * 3. Một ô nhập khoá là đích nhắm cho tấn công lừa nhập.
 */
export function ModelPicker({ provider, model, onChange }) {
  const [mo, setMo] = useState(false);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["models"],
    queryFn: getModels,
    staleTime: 5 * 60 * 1000
  });

  const items = data?.items ?? [];
  const dangChon = items.find(
    (x) => x.provider === provider && x.model === model
  );
  const macDinh = items.find((x) => x.is_default);

  // Gom theo nhà cung cấp để danh sách đọc được, nhưng dữ liệu vẫn là danh
  // sách phẳng từ API — một nguồn, hai cách hiển thị, không lệch nhau được.
  const nhom = useMemo(() => {
    const m = new Map();
    for (const it of items) {
      if (!m.has(it.provider)) m.set(it.provider, []);
      m.get(it.provider).push(it);
    }
    return [...m.entries()];
  }, [items]);

  if (isLoading) {
    return <span className="text-[11px] text-slate-400">đang đọc danh mục…</span>;
  }
  if (isError) {
    return (
      <span className="text-[11px] text-slate-400">
        chưa đọc được danh mục mô hình
      </span>
    );
  }

  const nhan = dangChon
    ? dangChon.label
    : macDinh
      ? `${macDinh.label} (mặc định)`
      : "Chọn mô hình";

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setMo(!mo)}
        className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[12px] text-slate-700 transition hover:border-slate-300"
      >
        <span className="max-w-[240px] truncate">{nhan}</span>
        {(dangChon ?? macDinh)?.local && <ChipTrenMay />}
        <span className="text-slate-400">{mo ? "▴" : "▾"}</span>
      </button>

      {mo && (
        <>
          {/* Bấm ra ngoài thì đóng. */}
          <button
            type="button"
            aria-label="Đóng"
            onClick={() => setMo(false)}
            className="fixed inset-0 z-10 cursor-default"
          />
          <div className="absolute right-0 z-20 mt-1 w-[330px] rounded-xl border border-slate-200 bg-white p-2 shadow-lg">
            <button
              type="button"
              onClick={() => {
                onChange({ provider: null, model: null });
                setMo(false);
              }}
              className={
                "w-full rounded-lg px-2.5 py-2 text-left text-[12px] transition hover:bg-slate-50 " +
                (!provider ? "bg-teal-50 text-teal-800" : "text-slate-700")
              }
            >
              <span className="font-medium">Mặc định của hệ thống</span>
              {macDinh && (
                <span className="ml-1.5 text-slate-500">{macDinh.label}</span>
              )}
            </button>

            <div className="my-1.5 border-t border-slate-100" />

            <div className="max-h-[300px] space-y-2 overflow-y-auto">
              {nhom.map(([kind, ds]) => (
                <div key={kind}>
                  <div className="px-1 pb-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-400">
                    {ds[0].provider_label}
                  </div>
                  {ds.map((it) => (
                    <MucModel
                      key={it.id}
                      it={it}
                      dangChon={
                        provider === it.provider && model === it.model
                      }
                      onPick={() => {
                        onChange({ provider: it.provider, model: it.model });
                        setMo(false);
                      }}
                    />
                  ))}
                </div>
              ))}
            </div>

            <GoTayModel
              onPick={(kind, m) => {
                onChange({ provider: kind, model: m });
                setMo(false);
              }}
              nhaCungCap={nhom
                .filter(([, ds]) => ds[0].available)
                .map(([k, ds]) => [k, ds[0].provider_label])}
            />
          </div>
        </>
      )}
    </div>
  );
}

function ChipTrenMay() {
  return (
    <span
      className="rounded bg-emerald-50 px-1 py-0.5 text-[10px] text-emerald-700"
      title="Mô hình chạy ngay trên máy này — câu hỏi và số liệu không gửi ra ngoài"
    >
      trên máy
    </span>
  );
}

function MucModel({ it, dangChon, onPick }) {
  if (!it.available) {
    return (
      <div className="rounded-lg px-2.5 py-1.5 opacity-55">
        <div className="flex items-center gap-1.5">
          <span className="font-mono text-[11px] text-slate-700">
            {it.model}
          </span>
          <span className="rounded bg-slate-100 px-1 py-0.5 text-[10px] text-slate-600">
            chưa bật
          </span>
        </div>
        <p className="mt-0.5 text-[10px] leading-snug text-slate-500">
          {it.reason}
        </p>
      </div>
    );
  }

  return (
    <button
      type="button"
      onClick={onPick}
      className={
        "flex w-full items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-left transition " +
        (dangChon ? "bg-teal-50" : "hover:bg-slate-50")
      }
    >
      <span
        className={
          "font-mono text-[11px] " +
          (dangChon ? "font-medium text-teal-800" : "text-slate-700")
        }
      >
        {it.model}
      </span>
      {it.local && <ChipTrenMay />}
      {it.is_default && (
        <span className="text-[10px] text-slate-400">mặc định</span>
      )}
    </button>
  );
}

/**
 * Gõ tay tên model.
 *
 * Danh sách model của mỗi hãng đổi liên tục — ghi cứng thì tháng nào cũng cũ.
 * Chỉ cho chọn nhà cung cấp đã bật được, vì gõ tên model cho một nhà cung cấp
 * chưa bật thì chắc chắn hỏng.
 */
function GoTayModel({ onPick, nhaCungCap }) {
  const [kind, setKind] = useState(nhaCungCap[0]?.[0] ?? "");
  const [ten, setTen] = useState("");

  if (nhaCungCap.length === 0) return null;

  return (
    <div className="mt-2 rounded-lg bg-slate-50 p-2">
      <div className="mb-1 text-[10px] font-medium uppercase tracking-wide text-slate-500">
        Hoặc gõ tên model khác
      </div>
      <div className="flex items-center gap-1">
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value)}
          className="rounded border border-slate-200 bg-white px-1.5 py-1 text-[11px] outline-none focus:border-teal-500"
        >
          {nhaCungCap.map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
        <input
          value={ten}
          onChange={(e) => setTen(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && ten.trim()) onPick(kind, ten.trim());
          }}
          placeholder="tên model rồi Enter"
          className="min-w-0 flex-1 rounded border border-slate-200 bg-white px-1.5 py-1 font-mono text-[11px] outline-none focus:border-teal-500"
        />
      </div>
    </div>
  );
}
