"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { me } from "@/lib/api/chat";

const base = "/api/platform/companies";
const field = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm";
const button = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium hover:border-teal-500 disabled:opacity-50";
const primary = "rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50";

export default function CompaniesPage() {
  const cache = useQueryClient();
  const profile = useQuery({ queryKey: ["current-user"], queryFn: me });
  const allowed = profile.data?.is_platform_admin === true;
  const key = ["platform-companies", profile.data?.id];
  const companies = useQuery({ queryKey: key, enabled: allowed,
    queryFn: async () => (await apiClient.get(base)).data.items });
  const [recipient, setRecipient] = useState(null);
  const [invite, setInvite] = useState(null);
  const [notice, setNotice] = useState("");
  const action = useMutation({
    mutationFn: async ({ method, path, body }) =>
      (await apiClient.request({ method, url: base + path, data: body, timeout: 120000 })).data,
    onMutate: () => { setInvite(null); setNotice(""); },
    onSuccess: (data, args) => {
      if (data.url) setInvite({ url: data.url, tenant: args.tenant, email: args.body.email });
      setRecipient(null);
      setNotice(args.message);
    },
    onSettled: () => {
      cache.invalidateQueries({ queryKey: key });
      cache.invalidateQueries({ queryKey: ["current-user"] });
    }
  });
  const busy = action.isPending;
  const detail = action.error?.response?.data?.detail;
  function changeStatus(company) {
    const suspend = company.status === "active";
    if (suspend && !window.confirm(`Tạm khóa ${company.name}? Thành viên và collector sẽ bị dừng truy cập.`)) return;
    action.mutate({ method: "patch", path: `/${encodeURIComponent(company.id)}/status`,
      body: { status: suspend ? "suspended" : "active" },
      message: `${suspend ? "Đã tạm khóa" : "Đã kích hoạt"} ${company.name}.` });
  }
  if (profile.isPending) return <p>Đang kiểm tra quyền…</p>;
  if (!allowed) return <p role="alert">Trang này dành cho quản trị viên hệ thống.</p>;
  return <div className="mx-auto max-w-5xl space-y-5">
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="text-lg font-semibold">Tạo công ty</h2>
      <form className="mt-3 grid items-end gap-3 md:grid-cols-2" onSubmit={e => {
        e.preventDefault();
        const body = Object.fromEntries(new FormData(e.currentTarget));
        action.mutate({ method: "post", path: "", body, tenant: body.id,
          message: `Đã tạo công ty ${body.name}.` });
      }}>
        <label className="text-sm">Mã công ty<input className={field} name="id" required
          pattern="[a-z][a-z0-9_\-]{0,99}" title="Bắt đầu bằng chữ thường, dùng a–z, 0–9, dấu gạch dưới hoặc gạch ngang"
          placeholder="northwind" /></label>
        <label className="text-sm">Tên công ty<input className={field} name="name" required maxLength={200} /></label>
        <label className="text-sm">Email Google của admin công ty<input className={field} name="email"
          type="email" required maxLength={200} /></label>
        <div><button disabled={busy} className={primary}>Tạo công ty và lời mời</button></div>
      </form>
    </section>

    {busy && <p role="status">Đang xử lý…</p>}
    {action.isError && <p role="alert" className="rounded-lg bg-red-50 p-3 text-red-800">
      {typeof detail === "string" ? detail : "Thao tác thất bại. Kiểm tra thông tin và thử lại."}
    </p>}
    {notice && <p role="status" className="text-sm text-teal-800">{notice}</p>}
    {invite && <label className="block rounded-xl border border-teal-200 bg-teal-50 p-4 text-sm">
      Gửi liên kết mời của {invite.tenant} cho <strong>{invite.email}</strong> trong 24 giờ.
      <input aria-label="Liên kết mời admin" readOnly value={invite.url} onFocus={e => e.target.select()} className={field} />
    </label>}

    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="text-lg font-semibold">Danh sách công ty</h2>
      {companies.isPending && <p>Đang tải danh sách…</p>}
      {companies.isError && <p role="alert">Không tải được danh sách công ty.</p>}
      {companies.data?.length === 0 && <p>Chưa có công ty nào.</p>}
      {companies.data?.map(c => <div key={c.id} className="space-y-3 border-b border-slate-100 py-4 last:border-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><h3 className="font-medium">{c.name}</h3><p className="text-sm text-slate-600">
            <code>{c.id}</code> · {c.pending ? "Chưa cấp phát xong" : c.status === "active" ? "Đang hoạt động" : "Đã tạm khóa"}
          </p></div>
          <div className="flex gap-2">
            {c.status === "active" && !c.pending && <button disabled={busy} className={button}
              onClick={() => { setRecipient(c.id); setInvite(null); }}>Mời admin</button>}
            {!c.pending && <button disabled={busy} className={button} onClick={() => changeStatus(c)}>
              {c.status === "active" ? "Tạm khóa" : "Kích hoạt lại"}
            </button>}
          </div>
        </div>
        {c.pending && <p className="text-sm text-slate-600">Gửi lại biểu mẫu tạo công ty với thông tin ban đầu để tiếp tục.</p>}
        {recipient === c.id && c.status === "active" && <form className="flex flex-wrap items-end gap-2" onSubmit={e => {
          e.preventDefault();
          const email = new FormData(e.currentTarget).get("email");
          action.mutate({ method: "post", path: `/${encodeURIComponent(c.id)}/admin-invitations`,
            body: { email }, tenant: c.id, message: `Đã tạo lời mời quản trị ${c.name}.` });
        }}>
          <label className="text-sm">Email Google người nhận<input className={field} type="email" name="email" required maxLength={200} /></label>
          <button disabled={busy} className={primary}>Tạo liên kết mời</button>
          <button type="button" disabled={busy} className={button} onClick={() => setRecipient(null)}>Hủy</button>
        </form>}
      </div>)}
    </section>
  </div>;
}
