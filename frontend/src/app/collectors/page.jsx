"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { me } from "@/lib/api/chat";
import { listCollectors, provisionCollector } from "@/lib/api/collectors";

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
        <h1 className="text-2xl font-bold text-slate-900">Collectors</h1>
        <p className="mt-1 text-sm text-slate-600">
          Kết nối máy Windows hoặc Linux để gửi log liên tục về hệ thống.
        </p>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold text-slate-900">Thêm collector</h2>
        <p className="mt-1 text-xs text-slate-500">
          Chỉ quản trị viên được cấp token. Nguồn cần có mapping đã duyệt trước.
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
          <div className="font-semibold text-emerald-900">Collector đã được cấp token</div>
          <p className="mt-1 text-xs text-emerald-800">Hãy sao chép và lưu token ngay; hệ thống không hiển thị lại.</p>
          <div className="mt-3 flex gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg border border-emerald-200 bg-white p-2 text-xs">{tokenResult.token}</code>
            <button onClick={copyToken} className="shrink-0 rounded-lg border border-emerald-300 bg-white px-3 text-xs font-medium text-emerald-800">Sao chép</button>
          </div>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            <div><div className="mb-1 text-xs font-semibold text-slate-700">Windows PowerShell</div>
              <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">{`$env:AES_URL="https://your-server"\n$env:AES_COLLECTOR_TOKEN="${tokenResult.token}"\npython .\\collector\\agent.py`}</pre>
            </div>
            <div><div className="mb-1 text-xs font-semibold text-slate-700">Linux</div>
              <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">{`export AES_URL="https://your-server"\nexport AES_COLLECTOR_TOKEN="${tokenResult.token}"\npython3 collector/agent.py`}</pre>
            </div>
          </div>
          <p className="mt-3 text-[11px] text-slate-600">Chép file <code>collector/agent.py</code> từ project sang máy nguồn. Cài Python 3.12+ và chạy <code>python -m pip install httpx</code> trước. Linux dùng journald mặc định; dùng file syslog thì đặt <code>AES_LINUX_MODE=file</code>.</p>
        </div>}
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div><h2 className="font-semibold text-slate-900">Máy đã kết nối</h2>
            <p className="mt-0.5 text-xs text-slate-500">Tự làm mới mỗi 15 giây</p></div>
          <button onClick={() => collectors.refetch()} className="text-xs font-medium text-teal-700">Làm mới</button>
        </div>
        {collectors.isLoading ? <p className="p-5 text-sm text-slate-500">Đang tải…</p>
          : collectors.isError ? <p className="p-5 text-sm text-rose-700">Không tải được danh sách collector.</p>
            : (collectors.data ?? []).length === 0 ? <p className="p-5 text-sm text-slate-500">Chưa có collector. Dùng biểu mẫu phía trên để đăng ký máy đầu tiên.</p>
              : <div className="divide-y divide-slate-100">
                {collectors.data.map((item) => <div key={item.id} className="grid gap-2 px-5 py-4 md:grid-cols-[1.5fr_1fr_1fr_1fr] md:items-center">
                  <div><div className="font-medium text-slate-900">{item.host_name}</div><div className="text-xs text-slate-500">{item.collector_key} · {item.source_key} · {item.os_name}</div></div>
                  <div><span className={`rounded-full px-2 py-1 text-xs font-medium ${item.online ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>{item.online ? "Online" : "Offline"}</span></div>
                  <div className="text-xs text-slate-600">Heartbeat: {date(item.last_seen_at)}</div>
                  <div className="text-xs text-slate-600">{Number(item.events_total ?? 0).toLocaleString("vi-VN")} sự kiện · mới nhất {date(item.last_event_at)}</div>
                  {item.last_error && <div className="text-xs text-rose-700 md:col-span-4">Lỗi gần nhất: {item.last_error}</div>}
                </div>)}
              </div>}
      </section>
    </div>
  );
}
