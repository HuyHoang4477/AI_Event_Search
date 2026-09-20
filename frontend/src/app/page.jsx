"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { dashSummary, listSources } from "@/lib/api/chat";

/**
 * Trang đầu — chọn việc muốn làm.
 *
 * Trước đây trang này chuyển thẳng sang /dashboard. Nhưng hệ thống có HAI
 * công việc khác hẳn nhau, và người mới vào không đoán được cái nào ở đâu:
 *
 *   ĐIỀU TRA   dữ liệu đã có -> hỏi bằng tiếng Việt
 *   NẠP DỮ LIỆU  chưa có dữ liệu -> đưa log của mình vào
 *
 * Một khách hàng mới bao giờ cũng cần việc thứ hai trước. Chuyển thẳng vào
 * dashboard trống rỗng là cách nhanh nhất để họ nghĩ hệ thống hỏng.
 */

function The({ href, tieu_de, mo_ta, diem, icon, chinh }) {
  return (
    <Link
      href={href}
      className={
        "group block rounded-2xl border p-6 transition " +
        (chinh
          ? "border-teal-200 bg-teal-50/40 hover:border-teal-400 hover:bg-teal-50"
          : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50")
      }
    >
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-white text-teal-700 ring-1 ring-slate-200">
        {icon}
      </div>
      <h3 className="text-base font-semibold text-slate-900">{tieu_de}</h3>
      <p className="mt-1 text-[13px] leading-relaxed text-slate-600">{mo_ta}</p>
      <ul className="mt-3 space-y-1">
        {diem.map((d) => (
          <li key={d} className="flex items-start gap-1.5 text-[12px] text-slate-500">
            <span className="mt-[3px] h-1 w-1 shrink-0 rounded-full bg-slate-400" />
            {d}
          </li>
        ))}
      </ul>
      <span className="mt-4 inline-block text-[13px] font-medium text-teal-700 group-hover:text-teal-800">
        Mở →
      </span>
    </Link>
  );
}

export default function HomePage() {
  // Có dữ liệu chưa? Câu trả lời quyết định nên mời người dùng làm gì trước.
  const nguon = useQuery({
    queryKey: ["sources"],
    queryFn: listSources,
    retry: 1,
    staleTime: 30000
  });
  const tong = useQuery({
    queryKey: ["dash-summary", 24],
    queryFn: () => dashSummary(24),
    retry: 1,
    staleTime: 30000
  });

  const coDuLieu = (nguon.data?.length ?? 0) > 0;
  const dangTai = nguon.isLoading;

  return (
    <div className="mx-auto max-w-4xl space-y-8 py-4">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">AI Event Search</h1>
        <p className="mt-1 text-sm text-slate-600">
          Hỏi log an ninh bằng tiếng Việt. Mọi truy vấn đều chờ bạn duyệt trước
          khi chạy.
        </p>
      </div>

      {!dangTai && !coDuLieu && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
          <p className="text-sm font-medium text-amber-800">
            Chưa có nguồn dữ liệu nào
          </p>
          <p className="mt-1 text-[13px] text-slate-600">
            Bắt đầu bằng việc nạp log của bạn. Sau đó mọi màn hình khác mới có
            dữ liệu để hiển thị.
          </p>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <The
          href="/ingest"
          chinh={!coDuLieu}
          tieu_de="Nạp dữ liệu"
          mo_ta="Đưa log của bạn vào hệ thống. Tự dò định dạng, tự đề xuất cách ánh xạ, bạn chỉ sửa và duyệt."
          diem={[
            "Tải file lên hoặc nối tới cơ sở dữ liệu có sẵn",
            "AI gợi ý ánh xạ, bạn quyết định",
            "Xem trước kết quả trước khi ghi"
          ]}
          icon={
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 3v12" />
              <path d="m8 11 4 4 4-4" />
              <path d="M3 17v2a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-2" />
            </svg>
          }
        />
        <The
          href="/search"
          chinh={coDuLieu}
          tieu_de="Điều tra"
          mo_ta="Hỏi bằng tiếng Việt, hệ thống dựng truy vấn và đối chiếu MITRE ATT&CK."
          diem={[
            "Hỏi nối tiếp nhiều lượt",
            "Xem SQL và các mục kiểm duyệt trước khi chạy",
            "Bấm vào biểu đồ để xem log thật"
          ]}
          icon={
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="11" cy="11" r="7" />
              <line x1="16.5" y1="16.5" x2="21" y2="21" />
            </svg>
          }
        />
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        {[
          { href: "/dashboard", ten: "Tổng quan",
            so: tong.data?.total_events, don_vi: "sự kiện" },
          { href: "/ingest", ten: "Nguồn dữ liệu",
            so: nguon.data?.length, don_vi: "nguồn" },
          { href: "/audit", ten: "Nhật ký kiểm toán",
            so: null, don_vi: "mọi thao tác đều được ghi" }
        ].map((x) => (
          <Link
            key={x.ten}
            href={x.href}
            className="rounded-xl border border-slate-200 bg-white p-4 transition hover:border-slate-300 hover:bg-slate-50"
          >
            <div className="text-[11px] uppercase tracking-wide text-slate-500">
              {x.ten}
            </div>
            {x.so != null ? (
              <div className="mt-1 text-xl font-bold tabular-nums text-slate-900">
                {x.so.toLocaleString("vi-VN")}{" "}
                <span className="text-[11px] font-normal text-slate-500">
                  {x.don_vi}
                </span>
              </div>
            ) : (
              <div className="mt-1 text-[12px] text-slate-600">{x.don_vi}</div>
            )}
          </Link>
        ))}
      </div>

      <p className="text-[11px] leading-relaxed text-slate-500">
        Trong suốt quá trình phân tích, mô hình AI{" "}
        <strong className="text-slate-700">không nhìn thấy dòng log gốc nào</strong>{" "}
        — nó chỉ nhận tên cột và số liệu đã tổng hợp. Ranh giới đó được ép ở
        tầng kiến trúc, không phải bằng cách dặn AI đừng đọc.
      </p>
    </div>
  );
}
