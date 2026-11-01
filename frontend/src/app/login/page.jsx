"use client";
import { useEffect, useState } from "react";
import { apiClient } from "@/lib/api/client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { me } from "@/lib/api/chat";

const ROLE_LABELS = { admin: "Quản trị viên", senior_analyst: "Chuyên viên cấp cao", analyst: "Chuyên viên SOC" };

export default function LoginPage() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState(null), [setup, setSetup] = useState(null);
  const [code, setCode] = useState(""), [recovery, setRecovery] = useState(false);
  const [codes, setCodes] = useState([]), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const [tenantId, setTenantId] = useState(""), [note, setNote] = useState("");
  const refresh = () => apiClient.get("/api/auth/status").then(r => setStatus(r.data));
  const profile = useQuery({
    queryKey: ["current-user"], queryFn: me, enabled: Boolean(status?.authenticated),
    retry: false, staleTime: 0, gcTime: 0
  });
  useEffect(() => { localStorage.removeItem("token"); refresh().catch(() => setStatus(null)); }, []);
  useEffect(() => {
    if (!status?.registration) return;
    const timer = setInterval(() => refresh().catch(() => setStatus(null)), 10000);
    return () => clearInterval(timer);
  }, [status?.registration]);
  async function act(fn) {
    setBusy(true); setError("");
    try { await fn(); } catch (e) {
      const detail = e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : detail?.message ?? "Không kết nối được máy chủ");
    }
    finally { setBusy(false); }
  }
  function google() {
    const invitation = new URLSearchParams(window.location.search).get("invitation");
    window.location.replace((process.env.NEXT_PUBLIC_API_GATEWAY_URL ?? "") + "/api/auth/google/start" +
      (invitation ? "?invitation=" + encodeURIComponent(invitation) : ""));
  }
  return <main className="mx-auto my-10 max-w-lg space-y-5 rounded-2xl border border-slate-200 bg-white p-6 sm:p-8">
    <h1 className="text-xl font-semibold">{status?.authenticated ? "Thông tin cá nhân" : status?.registration ? "Yêu cầu tham gia tổ chức" : "Đăng nhập AI Event Search"}</h1>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    {!status ? <>
      <p>Tiếp tục bằng Google để đăng nhập hoặc đăng ký. Người dùng mới có thể gửi yêu cầu tham gia tổ chức ngay tại đây.</p>
      <button onClick={google} className="rounded bg-teal-700 px-4 py-2 text-white">Đăng nhập / Đăng ký bằng Google</button>
    </> : status.registration ? <>
      <p className="break-all text-sm text-slate-600">Đã xác minh Google: {status.email}</p>
      {status.request_status === "approved" ? <>
        <p className="rounded-lg bg-emerald-50 p-3 text-emerald-800">Yêu cầu đã được duyệt. Đăng nhập lại để thiết lập hoặc xác minh Google Authenticator.</p>
        <button onClick={google} className="rounded bg-teal-700 px-4 py-2 text-white">Đăng nhập để tiếp tục</button>
      </> : status.request_status === "pending" ? <>
        <p className="rounded-lg bg-amber-50 p-3 text-amber-800">Đang chờ quản trị viên tổ chức {status.tenant_id} phê duyệt. Trang tự cập nhật mỗi 10 giây.</p>
        <button disabled={busy} onClick={() => act(refresh)} className="text-teal-700 underline">Kiểm tra trạng thái</button>
      </> : <form className="space-y-4" onSubmit={e => { e.preventDefault(); act(async () => {
        await apiClient.post("/api/auth/join-request", { tenant_id: tenantId.trim(), note }); await refresh();
      }); }}>
        {status.request_status === "rejected" && <p className="text-red-700">Yêu cầu trước đã bị từ chối. Bạn có thể liên hệ quản trị viên hoặc gửi lại thông tin.</p>}
        <label className="block text-sm">Mã tổ chức
          <input required maxLength={100} value={tenantId} onChange={e => setTenantId(e.target.value)} placeholder="Nhập mã do quản trị viên cung cấp"
            className="mt-1 w-full rounded-lg border p-2.5" /></label>
        <label className="block text-sm">Lời nhắn cho quản trị viên
          <textarea maxLength={500} value={note} onChange={e => setNote(e.target.value)} className="mt-1 w-full rounded-lg border p-2.5" /></label>
        <button disabled={busy} className="rounded-lg bg-teal-700 px-4 py-2 text-white disabled:opacity-50">Gửi yêu cầu tham gia</button>
      </form>}
      <button disabled={busy} className="text-sm font-semibold text-red-600 hover:text-red-700" onClick={() => act(async () => {
        await apiClient.post("/api/auth/logout"); setStatus(null); queryClient.setQueryData(["current-user"], null);
      })}>Đăng xuất / Đổi tài khoản</button>
    </> : status.authenticated ? <>
      <div className="flex items-center gap-2 text-sm text-emerald-700">
        <span aria-hidden="true" className="h-2 w-2 rounded-full bg-emerald-500" />Đã xác thực Google và TOTP
      </div>
      {profile.isError ? <p role="alert" className="text-sm text-red-700">Không tải được thông tin cá nhân.
        <button onClick={() => profile.refetch()} className="ml-2 underline">Thử lại</button>
      </p> : profile.isPending ? <p className="text-sm text-slate-500">Đang tải thông tin…</p> : <dl className="divide-y divide-slate-100 text-sm">
        {[
          ["Họ và tên", profile.data?.display_name || "Chưa cập nhật"],
          ["Email", profile.data?.email || status.email],
          ["Vai trò", ROLE_LABELS[profile.data?.role] ?? profile.data?.role ?? "—"],
          ["Tổ chức", profile.data?.tenant_name || profile.data?.tenant_id || "—"]
        ].map(([label, value]) => <div key={label} className="grid gap-1 py-3 sm:grid-cols-[110px_1fr] sm:gap-4">
          <dt className="text-slate-500">{label}</dt><dd className="break-words font-medium text-slate-800">{value}</dd>
        </div>)}
      </dl>}
      {codes.length > 0 && <section><p>Lưu mã khôi phục an toàn. Mỗi mã dùng một lần.</p>
        <pre className="my-3 select-all rounded bg-slate-100 p-3">{codes.join("\n")}</pre></section>}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
        <a href="/search" className="text-sm font-medium text-teal-700 underline underline-offset-4">Vào hệ thống</a>
        <button disabled={busy} className="rounded-lg px-3 py-2 text-sm font-semibold text-red-600 transition hover:bg-red-50 hover:text-red-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-500 disabled:opacity-50" onClick={() => act(async () => {
          await apiClient.post("/api/auth/logout"); setStatus(null); setCodes([]); setSetup(null);
          queryClient.setQueryData(["current-user"], null);
        })}>{busy ? "Đang đăng xuất…" : "Đăng xuất"}</button>
      </div>
    </> : <>
      <p>{status.email}</p>
      {status.needs_setup ? <>
        <p>Thêm tài khoản vào Google Authenticator bằng QR hoặc khóa bên dưới.</p>
        {!setup ? <button type="button" disabled={busy}
          className="inline-flex items-center justify-center rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:opacity-50"
          onClick={() => act(async () => {
          setSetup((await apiClient.post("/api/auth/mfa/setup")).data);
        })}>{busy ? "Đang tạo mã QR…" : "Thiết lập Authenticator · Tạo mã QR"}</button> : <>
          <img src={setup.qr_data_url} width="240" height="240" alt="QR thiết lập TOTP" />
          <code className="block break-all select-all">{setup.secret}</code>
        </>}
      </> : <button onClick={() => { setRecovery(!recovery); setCode(""); }}>
        {recovery ? "Dùng mã Authenticator" : "Dùng mã khôi phục"}</button>}
      <form className="space-y-3" onSubmit={e => { e.preventDefault(); act(async () => {
        const endpoint = status.needs_setup ? "confirm" : recovery ? "recovery" : "verify";
        const { data } = await apiClient.post("/api/auth/mfa/" + endpoint, { code });
        setCodes(data.recovery_codes ?? []); setCode(""); setSetup(null); await refresh();
      }); }}>
        <label className="block">{recovery ? "Mã khôi phục" : "Mã 6 số"}
          <input value={code} onChange={e => setCode(e.target.value.trim())} autoComplete="one-time-code"
            inputMode={recovery ? "text" : "numeric"} required className="mt-1 w-full rounded border p-2" /></label>
        <button disabled={busy || (status.needs_setup && !setup)} className="rounded bg-teal-700 px-4 py-2 text-white">Xác minh</button>
      </form>
    </>}
  </main>;
}
