"use client";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { me } from "@/lib/api/chat";
import { ROLE_LABELS, isAdminRole } from "@/lib/roles";

const ROLES = ROLE_LABELS;
const input = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm";
const button = "bg-teal-600 px-3 py-2 text-sm text-white disabled:opacity-50 rounded-full";
function RolePicker({ value, onChange, disabled }) {
  return <select aria-label="Vai trò" className={input} value={value} onChange={e => onChange(e.target.value)} disabled={disabled}>
    {Object.entries(ROLES).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
  </select>;
}
function RequestRow({ item, action, busy }) {
  const [role, setRole] = useState("analyst");
  return <div className="space-y-3 border-b border-slate-100 py-4 last:border-0">
    <div className="flex flex-wrap justify-between gap-2"><div><p className="font-medium">{item.display_name || item.email}</p>
      <p className="break-all text-sm text-slate-500">{item.email}</p></div>
      <span className="text-xs text-slate-500">{new Date(item.created_at).toLocaleString("vi-VN")}</span></div>
    {item.note && <p className="whitespace-pre-wrap break-words rounded-2xl bg-slate-50 p-3 text-sm">{item.note}</p>}
    {item.status === "pending" ? <div className="flex flex-wrap gap-2">
      <RolePicker value={role} onChange={setRole} disabled={busy} />
      <button className={button} disabled={busy} onClick={() => action(item.id, "approve", role)}>Phê duyệt</button>
      <button className="rounded-lg px-3 py-2 text-sm font-medium text-red-600 hover:bg-red-50" disabled={busy} onClick={() => action(item.id, "reject", role)}>Từ chối</button>
    </div> : <p className={item.status === "approved" ? "text-sm text-emerald-700" : "text-sm text-red-600"}>
      {item.status === "approved" ? "Đã phê duyệt" : "Đã từ chối"}</p>}
  </div>;
}
function UserRow({ item, ownId, save, busy }) {
  const [role, setRole] = useState(item.role);
  return <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 py-3 last:border-0">
    <div className="min-w-0"><p className="font-medium">{item.display_name || item.email} {item.id === ownId && "(bạn)"}</p>
      <p className="break-all text-sm text-slate-500">{item.email} · {item.linked ? "Đã liên kết Google" : "Chưa liên kết"}</p></div>
    <div className="flex flex-wrap gap-2"><RolePicker value={role} onChange={setRole} disabled={busy || item.id === ownId} />
      <button className={button} disabled={busy || item.id === ownId || role === item.role} onClick={() => save(item.id, role)}>Lưu quyền</button></div>
  </div>;
}

export default function UsersPage() {
  const client = useQueryClient();
  const profile = useQuery({ queryKey: ["current-user"], queryFn: me });
  const admin = isAdminRole(profile.data?.role);
  const requests = useQuery({ queryKey: ["admin-requests"], enabled: admin,
    queryFn: async () => (await apiClient.get("/api/admin/join-requests")).data.items, refetchInterval: 10000 });
  const users = useQuery({ queryKey: ["admin-users"], enabled: admin,
    queryFn: async () => (await apiClient.get("/api/admin/users")).data.items });
  const [email, setEmail] = useState(""), [role, setRole] = useState("analyst"), [invite, setInvite] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  async function run(fn) {
    setBusy(true); setError(""); setMessage("");
    try { await fn(); await Promise.all([client.invalidateQueries({ queryKey: ["admin-requests"] }), client.invalidateQueries({ queryKey: ["admin-users"] })]); }
    catch (e) { const d = e.response?.data?.detail; setError(typeof d === "string" ? d : d?.message ?? "Thao tác thất bại. Vui lòng thử lại."); }
    finally { setBusy(false); }
  }
  if (profile.isPending) return <p>Đang tải quyền truy cập…</p>;
  if (!admin) return <p className="rounded-2xl border border-red-200 bg-red-50 p-4 text-red-700">Bạn không có quyền quản lý người dùng.</p>;
  return <div className="mx-auto max-w-5xl space-y-6">
    <div><h2 className="font-display text-[28px] font-semibold leading-tight tracking-apple-tight text-slate-950">Quản lý người dùng</h2>
      <p className="mt-1 text-sm text-slate-500">{profile.data.tenant_name} · Mã tổ chức: <strong className="select-all text-slate-800">{profile.data.tenant_id}</strong></p>
      <p className="mt-2 text-sm text-slate-500">Gửi mã tổ chức cho đồng nghiệp. Họ đăng ký Google và gửi yêu cầu; bạn duyệt tại đây.</p>
      <div className="mt-3 grid gap-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-3.5 text-xs text-slate-600 sm:grid-cols-3">
        <div><strong className="text-slate-900">Chuyên viên SOC:</strong> Điều tra AI (phiên cá nhân) và xem dữ liệu, báo cáo, nhật ký.</div>
        <div><strong className="text-slate-900">Trưởng nhóm / Trưởng ca SOC:</strong> Thêm quyền nạp log/CSDL, duyệt mẫu YAML, vận hành Collectors, chấm điểm ML và xem phiên điều tra của thành viên.</div>
        <div><strong className="text-slate-900">Quản trị viên:</strong> Toàn bộ quyền Trưởng nhóm / Trưởng ca SOC cộng thêm quản lý thành viên tại trang này.</div>
      </div></div>
    {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
    {message && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-emerald-800">{message}</p>}
    <section className="rounded-2xl border border-slate-200 bg-white p-5"><h3 className="font-semibold">Yêu cầu tham gia</h3>
      {requests.isPending ? <p className="py-4 text-sm text-slate-500">Đang tải…</p> : requests.isError ? <p className="text-red-700">Không tải được yêu cầu.</p> : !requests.data?.length ? <p className="py-4 text-sm text-slate-500">Chưa có yêu cầu tham gia.</p> : requests.data.map(item =>
        <RequestRow key={item.id + item.status} item={item} busy={busy} action={(id, decision, selectedRole) => run(async () => {
          await apiClient.post(`/api/admin/join-requests/${id}/review`, { decision, role: selectedRole });
          setMessage(decision === "approve" ? "Đã phê duyệt. Người dùng đăng nhập lại Google để tiếp tục TOTP." : "Đã từ chối yêu cầu.");
        })} />)}
    </section>
    <section className="rounded-2xl border border-slate-200 bg-white p-5"><h3 className="font-semibold">Người dùng trong tổ chức</h3>
      {users.isPending ? <p className="py-4 text-sm text-slate-500">Đang tải…</p> : users.isError ? <p className="text-red-700">Không tải được người dùng.</p> : users.data?.map(item =>
        <UserRow key={item.id + item.role} item={item} ownId={profile.data.id} busy={busy} save={(id, selectedRole) => run(async () => {
          await apiClient.patch(`/api/admin/users/${id}/role`, { role: selectedRole }); setMessage("Đã cập nhật vai trò.");
        })} />)}
    </section>
    <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5"><h3 className="font-semibold">Mời trực tiếp bằng email</h3>
      <p className="text-sm text-slate-500">Tạo liên kết cho đúng email và vai trò để gửi cho người nhận. Hệ thống chưa gửi email tự động.</p>
      <form className="flex flex-wrap gap-2" onSubmit={e => { e.preventDefault(); run(async () => {
        setInvite(""); const { data } = await apiClient.post("/api/auth/invitations", { email, role }); setInvite(data.url);
      }); }}>
        <input type="email" aria-label="Email người nhận" required maxLength={200} value={email} onChange={e => setEmail(e.target.value)} placeholder="Email Google người nhận" className={input + " min-w-0 flex-1"} />
        <RolePicker value={role} onChange={setRole} disabled={busy} /><button className={button} disabled={busy}>Tạo lời mời</button>
      </form>
      {invite && <div className="space-y-2"><input aria-label="Liên kết lời mời" readOnly value={invite} onFocus={e => e.target.select()} className={input + " w-full"} />
        <button className="text-sm font-medium text-teal-700 underline" onClick={() => run(async () => {
          await navigator.clipboard.writeText(invite); setMessage("Đã sao chép liên kết lời mời.");
        })}>Sao chép liên kết</button><p className="text-xs text-slate-500">Liên kết dùng một lần, hết hạn sau 24 giờ.</p></div>}
    </section>
  </div>;
}
