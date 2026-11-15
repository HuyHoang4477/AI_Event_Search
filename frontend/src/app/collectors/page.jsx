"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { me } from "@/lib/api/chat";
import { collectorAction, listCollectors, provisionCollector } from "@/lib/api/collectors";

function date(value) {
  return value ? new Date(value).toLocaleString("vi-VN") : "Chưa kết nối";
}

export default function CollectorsPage() {
  const [source, setSource] = useState("winsec_logon");
  const [os, setOs] = useState("Windows Server");
  const [host, setHost] = useState("");
  const [key, setKey] = useState("");
  const [tokenResult, setTokenResult] = useState(null);
  const user = useQuery({ queryKey: ["current-user"], queryFn: me });
  const collectors = useQuery({
    queryKey: ["collectors"], queryFn: listCollectors, refetchInterval: 15000
  });
  const provision = useMutation({
    mutationFn: provisionCollector,
    onSuccess: (result) => {
      setTokenResult(result);
      collectors.refetch();
    }
  });
  const action = useMutation({
    mutationFn: ({ id, action }) => collectorAction(id, action),
    onSuccess: (result, variables) => {
      collectors.refetch();
      if (result.token) setTokenResult({ ...result, action: variables.action });
    }
  });

  function changeSource(value) {
    setSource(value);
    setOs(value === "winsec_logon" ? "Windows Server" : "Linux");
  }

  async function copyToken() {
    await navigator.clipboard.writeText(tokenResult.token);
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Thu log liên tục</h1>
        <p className="mt-1 text-sm text-slate-600">
          Collector là agent chạy trên máy cần theo dõi. Agent gửi log mới về đây; hệ thống chuẩn hoá và lưu cùng đường ống với dữ liệu nạp thủ công.
        </p>
      </div>

      <section className="grid gap-3 rounded-2xl border border-teal-100 bg-teal-50/70 p-4 text-sm md:grid-cols-3">
        <div><div className="font-semibold text-teal-900">1. Chọn mapping cho định dạng log</div><p className="mt-1 text-xs text-teal-800">Mapping là quy tắc đọc định dạng, không phải kết nối máy. Có sẵn mẫu Windows Security và Linux SSH. Để kiểm tra, dùng file mẫu demo hoặc xuất vài dòng log từ máy đích rồi nạp thử; file demo sẽ tạo sự kiện demo trong hệ thống.</p></div>
        <div><div className="font-semibold text-teal-900">2. Cấp và cài agent</div><p className="mt-1 text-xs text-teal-800">Đăng ký máy ở dưới, sao chép token một lần, rồi chạy agent trên chính máy đó với URL máy chủ.</p></div>
        <div><div className="font-semibold text-teal-900">3. Kiểm tra rồi điều tra</div><p className="mt-1 text-xs text-teal-800">Trạng thái cập nhật mỗi 15 giây. Khi có sự kiện, mở Điều tra để truy vấn nguồn vừa kết nối.</p></div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold text-slate-900">Đăng ký máy</h2>
        <p className="mt-1 text-xs text-slate-500">
          Chỉ quản trị viên được cấp token. Mapping của nguồn phải được ghi nhận trước; mỗi máy cần một collector riêng. Token chỉ hiện sau khi cấp hoặc xoay token.
        </p>
        {user.data?.role !== "admin" && !user.isLoading ? (
          <div className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
            Cần quyền Quản trị viên để đăng ký máy mới.
          </div>
        ) : (
          <form className="mt-4 grid gap-3 md:grid-cols-2" onSubmit={(event) => {
            event.preventDefault();
            setTokenResult(null);
            provision.mutate({ source_key: source, collector_key: key.trim(),
              host_name: host.trim(), os_name: os });
          }}>
            <label className="text-xs font-medium text-slate-700">
              Nguồn log
              <select value={source} onChange={(e) => changeSource(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm">
                <option value="winsec_logon">Windows Security (4624/4625)</option>
                <option value="sshd_auth">Linux SSH (journald/syslog)</option>
              </select>
            </label>
            <label className="text-xs font-medium text-slate-700">
              Tên máy (hostname)
              <input required value={host} onChange={(e) => setHost(e.target.value)}
                placeholder="VD: DC-01 hoặc web-01"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </label>
            <label className="text-xs font-medium text-slate-700 md:col-span-2">
              Tên collector
              <input required value={key} onChange={(e) => setKey(e.target.value)}
                placeholder="VD: dc-01-security"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </label>
            <div className="flex flex-wrap items-center gap-3 md:col-span-2">
              <button disabled={provision.isPending || user.data?.role !== "admin"}
                className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
                {provision.isPending ? "Đang cấp…" : "Cấp token & hướng dẫn cài"}
              </button>
              <Link href="/ingest" className="text-xs text-teal-700 hover:underline">
                Chưa có mapping? Vào Nạp dữ liệu
              </Link>
            </div>
            {provision.isError && <p className="text-sm text-rose-700 md:col-span-2">
              {provision.error?.response?.data?.detail?.message ??
                provision.error?.response?.data?.detail ?? "Không cấp được collector. Kiểm tra quyền và mapping nguồn."}
            </p>}
          </form>
        )}

        {tokenResult && <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
          <div className="font-semibold text-emerald-900">{tokenResult.action === "rotate-token" ? "Token mới đã được cấp" : "Collector đã được cấp token"}</div>
          <p className="mt-1 text-xs text-emerald-800">Hãy sao chép và lưu token ngay; hệ thống không hiển thị lại.</p>
          <p className="mt-2 text-xs text-emerald-800">
            Repo agent: <a className="font-medium underline" href="https://github.com/huyvnnb/ai-event-search-collector" target="_blank" rel="noreferrer">github.com/huyvnnb/ai-event-search-collector</a>. Clone repo này trên chính máy cần thu log.
          </p>
          <div className="mt-3 flex gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg border border-emerald-200 bg-white p-2 text-xs">{tokenResult.token}</code>
            <button onClick={copyToken} className="shrink-0 rounded-lg border border-emerald-300 bg-white px-3 text-xs font-medium text-emerald-800">Sao chép</button>
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <div>
              <div className="mb-1 text-xs font-semibold text-slate-700">Linux · chạy trong Terminal</div>
              <p className="mb-1 text-[11px] text-slate-600">Cần Git, Python 3.12+ và quyền đọc journald. Ubuntu/Debian có thể cài Git và hỗ trợ venv bằng lệnh đầu tiên:</p>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">{`sudo apt update && sudo apt install -y git python3-venv\ngit clone https://github.com/huyvnnb/ai-event-search-collector.git\ncd ai-event-search-collector\npython3 -m venv .venv\nsource .venv/bin/activate\npython -m pip install -r requirements.txt\nexport AES_URL="http://<IP-may-chu>:8000"\nexport AES_COLLECTOR_TOKEN="${tokenResult.token}"\npython -m collector.agent --dry-run --once\npython -m collector.agent`}</pre>
              <p className="mt-1 text-[11px] text-slate-600">Nếu dùng <code>/var/log/auth.log</code>, đặt thêm <code>AES_LINUX_MODE=file</code> và <code>AES_SYSLOG_FILE=/var/log/auth.log</code> trước khi chạy.</p>
            </div>
            <div>
              <div className="mb-1 text-xs font-semibold text-slate-700">Windows · PowerShell</div>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">{`git clone https://github.com/huyvnnb/ai-event-search-collector.git\ncd ai-event-search-collector\npy -m pip install -r requirements.txt\n$env:AES_URL="http://<IP-may-chu>:8000"\n$env:AES_COLLECTOR_TOKEN="${tokenResult.token}"\npy -m collector.agent --dry-run --once\npy -m collector.agent`}</pre>
              <p className="mt-1 text-[11px] text-slate-600">Cần Git for Windows, Python 3.12+ và PowerShell chạy bằng Administrator hoặc tài khoản thuộc nhóm Event Log Readers.</p>
            </div>
          </div>
          <p className="mt-3 text-[11px] text-slate-600">Thay <code>&lt;IP-may-chu&gt;</code> bằng địa chỉ API mà máy đích truy cập được; không dùng <code>localhost</code> trừ khi API chạy ngay trên máy đó. Lệnh dry-run chỉ kiểm tra khả năng đọc log, lệnh cuối mới bắt đầu gửi. Để chạy sau khi đóng Terminal hoặc khởi động lại máy, cài agent thành dịch vụ systemd (Linux) hoặc Task Scheduler (Windows).</p>
        </div>}
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div><h2 className="font-semibold text-slate-900">Máy đã kết nối</h2>
            <p className="mt-0.5 text-xs text-slate-500">Online nghĩa là vừa gửi heartbeat; lỗi và lần nhận sự kiện gần nhất hiển thị ở từng máy.</p></div>
          <button onClick={() => collectors.refetch()} className="text-xs font-medium text-teal-700">Làm mới</button>
        </div>
        {collectors.isLoading ? <p className="p-5 text-sm text-slate-500">Đang tải…</p>
          : collectors.isError ? <p className="p-5 text-sm text-rose-700">Không tải được danh sách collector.</p>
            : (collectors.data ?? []).length === 0 ? <p className="p-5 text-sm text-slate-500">Chưa có collector. Dùng biểu mẫu phía trên để đăng ký máy đầu tiên.</p>
              : <div className="divide-y divide-slate-100">
                {collectors.data.map((item) => <div key={item.id} className="grid gap-2 px-5 py-4 md:grid-cols-[1.5fr_1fr_1fr_1fr] md:items-center">
                  <div><div className="font-medium text-slate-900">{item.host_name}</div><div className="text-xs text-slate-500">{item.collector_key} · {item.source_key} · {item.os_name}</div></div>
                  <div><span className={`rounded-full px-2 py-1 text-xs font-medium ${item.status === "paused" ? "bg-amber-50 text-amber-700" : item.status === "disabled" ? "bg-rose-50 text-rose-700" : item.online ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>{item.status === "paused" ? "Đã tạm dừng" : item.status === "disabled" ? "Đã thu hồi" : item.online ? "Đang gửi" : "Mất kết nối"}</span></div>
                  <div className="text-xs text-slate-600">Heartbeat: {date(item.last_seen_at)}</div>
                  <div className="text-xs text-slate-600">{Number(item.events_total ?? 0).toLocaleString("vi-VN")} sự kiện · mới nhất {date(item.last_event_at)}</div>
                  {item.last_error && <div className="text-xs text-rose-700 md:col-span-4">Lỗi gần nhất: {item.last_error}</div>}
                  {item.last_batch_at && <div className="text-xs text-slate-500 md:col-span-2">Nhận lô gần nhất: {date(item.last_batch_at)} · agent {item.agent_version || "chưa rõ phiên bản"}</div>}
                  {user.data?.role === "admin" && <div className="flex flex-wrap gap-2 md:col-span-4">
                    {item.status === "paused" ? <button disabled={action.isPending} onClick={() => action.mutate({ id: item.id, action: "resume" })} className="text-xs font-medium text-teal-700 hover:underline">Tiếp tục gửi</button> : item.status !== "disabled" && <button disabled={action.isPending} onClick={() => action.mutate({ id: item.id, action: "pause" })} className="text-xs font-medium text-amber-700 hover:underline">Tạm dừng</button>}
                    {item.status !== "disabled" && <button disabled={action.isPending} onClick={() => { if (window.confirm(`Thu hồi collector ${item.collector_key}? Agent sẽ không gửi được nữa.`)) action.mutate({ id: item.id, action: "revoke" }); }} className="text-xs font-medium text-rose-700 hover:underline">Thu hồi</button>}
                    {item.status !== "disabled" && <button disabled={action.isPending} onClick={() => { if (window.confirm("Xoay token sẽ làm token hiện tại mất hiệu lực ngay. Tiếp tục?")) action.mutate({ id: item.id, action: "rotate-token" }); }} className="text-xs font-medium text-slate-700 hover:underline">Xoay token</button>}
                  </div>}
                </div>)}
              </div>}
        {action.isError && <p className="border-t border-rose-100 bg-rose-50 px-5 py-3 text-xs text-rose-700">Thao tác không thành công: {action.error?.response?.data?.detail ?? "hãy thử lại."}</p>}
      </section>
    </div>
  );
}
