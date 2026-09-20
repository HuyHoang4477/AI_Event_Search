"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { getEvent } from "@/lib/api/chat";

/**
 * Chi tiết một sự kiện — đường của CON NGƯỜI, được xem nguyên văn.
 *
 * Trang này trước đây đọc `mock-data.js` với bộ tên trường kiểu OCSF
 * (`actor.user.name`, `src_endpoint.ip`). Nay đọc dữ liệu thật với bộ tên ECS
 * gạch dưới — cùng một bộ tên chạy từ ClickHouse qua API tới đây, không có
 * lớp dịch nào ở giữa.
 *
 * Chạy bằng tài khoản `soc_explorer_*`, nên nó thấy được cả `raw_source` —
 * thứ mà tài khoản của tác tử KHÔNG được cấp quyền đọc.
 */

const NHOM = [
  {
    ten: "Sự kiện",
    truong: ["timestamp", "source_system", "event_category", "event_action",
             "event_outcome", "event_code", "event_id"]
  },
  {
    ten: "Danh tính",
    truong: ["host_name", "user_name", "user_domain", "logon_type",
             "auth_failure_reason", "auth_package"]
  },
  {
    ten: "Mạng",
    truong: ["source_ip", "source_port", "destination_ip", "destination_port",
             "network_protocol", "network_transport", "network_direction"]
  },
  {
    ten: "Tiến trình và tệp",
    truong: ["process_name", "process_pid", "process_parent_name",
             "process_command_line", "file_path", "file_hash_sha256"]
  },
  {
    ten: "Web",
    truong: ["http_method", "http_response_status_code", "url_path",
             "url_domain", "user_agent"]
  },
  {
    ten: "Nguồn quan sát",
    truong: ["observer_vendor", "observer_product", "observer_type",
             "observer_host", "agent_id"]
  }
];

function Truong({ ten, giaTri }) {
  const rong = giaTri === null || giaTri === undefined || giaTri === "";
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-slate-200 py-1.5 last:border-0">
      <span className="shrink-0 text-[11px] text-slate-500">{ten}</span>
      <span
        className={
          "break-all text-right font-mono text-[11px] " +
          (rong ? "text-slate-400" : "text-slate-800")
        }
      >
        {rong ? "—" : String(giaTri)}
      </span>
    </div>
  );
}

function Khoi({ ten, truong, ev }) {
  // Nhóm nào KHÔNG có trường nào được lấp thì ẩn hẳn. Với bộ cột chung 57
  // trường, mỗi nguồn chỉ lấp được khoảng một phần ba — hiện hết thì màn hình
  // toàn dấu gạch ngang và người đọc không tìm ra thứ cần xem.
  const coData = truong.some((f) => ev[f] !== "" && ev[f] != null);
  if (!coData) return null;
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
        {ten}
      </h3>
      <div>
        {truong.map((f) => (
          <Truong key={f} ten={f} giaTri={ev[f]} />
        ))}
      </div>
    </section>
  );
}

export default function EventDetailPage() {
  const { id } = useParams();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["event", id],
    queryFn: () => getEvent(id),
    enabled: Boolean(id),
    retry: false
  });

  if (isLoading) {
    return <p className="text-sm text-slate-500">Đang tải sự kiện…</p>;
  }

  if (isError) {
    const ma = error?.response?.status;
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6">
        <h2 className="text-sm font-semibold text-slate-900">
          {ma === 404 ? "Không tìm thấy sự kiện" : "Không tải được sự kiện"}
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          {ma === 404
            ? "Mã sự kiện không tồn tại, hoặc nó thuộc về khách hàng khác."
            : "Kiểm tra backend và ClickHouse đang chạy."}
        </p>
        <Link
          href="/search"
          className="mt-4 inline-flex rounded-xl bg-teal-50 px-4 py-2 text-sm text-teal-700 transition hover:bg-teal-100"
        >
          ← Về trang Điều tra
        </Link>
      </div>
    );
  }

  const ev = data?.event ?? {};

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Chi tiết sự kiện</h2>
          <p className="font-mono text-[11px] text-slate-500">{id}</p>
        </div>
        <Link
          href="/search"
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
        >
          ← Điều tra
        </Link>
      </div>

      {ev.message && (
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
            Thông điệp
          </h3>
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-800">
            {ev.message}
          </pre>
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {NHOM.map((n) => (
          <Khoi key={n.ten} ten={n.ten} truong={n.truong} ev={ev} />
        ))}
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-4">
        <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-500">
          Bản ghi gốc
        </h3>
        {data?.raw_source ? (
          <>
            <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-mono text-[10.5px] leading-relaxed text-slate-700">
              {data.raw_source}
            </pre>
            {/* Nói rõ vì sao xem được ở đây mà tác tử thì không — đó là ranh
                giới của cả đề tài, và nó dễ bị hiểu nhầm nhất. */}
            <p className="mt-2 text-[11px] text-slate-500">
              Bản ghi gốc đọc từ bảng <code>soc.event_raw</code> bằng tài khoản
              dành cho người. Tài khoản mà tác tử AI dùng{" "}
              <strong>không được cấp quyền</strong> đọc bảng này.
            </p>
          </>
        ) : (
          <p className="text-[11px] text-slate-500">
            Không có bản ghi gốc cho sự kiện này.
          </p>
        )}
      </section>
    </div>
  );
}
