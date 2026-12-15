"use client";

import { xoaDash } from "@/lib/dash-cache";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { getProvider, me } from "@/lib/api/chat";
import { BrandMark } from "@/components/brand";

const ROLE_LABELS = {
  admin: "Quản trị viên",
  senior_analyst: "Chuyên viên cấp cao",
  analyst: "Chuyên viên SOC"
};

export default function LoginPage() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState(null);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [codes, setCodes] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copiedCodes, setCopiedCodes] = useState(false);
  const [copiedSecret, setCopiedSecret] = useState(false);
  const [tenantId, setTenantId] = useState("");
  const [note, setNote] = useState("");

  const refresh = () => apiClient.get("/api/auth/status").then((r) => setStatus(r.data));

  const profile = useQuery({
    queryKey: ["current-user"],
    queryFn: me,
    enabled: Boolean(status?.authenticated),
    retry: false,
    staleTime: 0,
    gcTime: 0
  });

  const { data: aiData, isError: aiError } = useQuery({
    queryKey: ["provider"],
    queryFn: getProvider,
    staleTime: 60000,
    retry: 1
  });
  const aiOnline = Boolean(aiData?.available) && !aiError;

  useEffect(() => {
    localStorage.removeItem("token");
    refresh().catch(() => setStatus(null));
  }, []);

  useEffect(() => {
    if (!status?.registration) return;
    const timer = setInterval(() => refresh().catch(() => setStatus(null)), 10000);
    return () => clearInterval(timer);
  }, [status?.registration]);

  async function act(fn) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      const detail = e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : detail?.message ?? "Không kết nối được máy chủ");
    } finally {
      setBusy(false);
    }
  }

  function google() {
    const invitation = new URLSearchParams(window.location.search).get("invitation");
    const apiBase =
      typeof window !== "undefined"
        ? `${window.location.protocol}//${window.location.hostname}:8000`
        : process.env.NEXT_PUBLIC_API_GATEWAY_URL ?? "http://127.0.0.1:8000";
    const returnTo = typeof window !== "undefined" ? window.location.origin : "";
    const params = new URLSearchParams();
    if (invitation) params.set("invitation", invitation);
    if (returnTo) params.set("return_to", returnTo);
    window.location.replace(`${apiBase}/api/auth/google/start?${params.toString()}`);
  }

  function downloadRecoveryCodes() {
    if (!codes || codes.length === 0) return;
    const accountEmail = profile.data?.email || status?.email || "account";
    const tenantName = profile.data?.tenant_name || profile.data?.tenant_id || "N/A";
    const dateStr = new Date().toLocaleString("vi-VN");

    const fileContent = [
      "===========================================================",
      "AI EVENT SEARCH - MÃ PHỤC HỒI TÀI KHOẢN (RECOVERY CODES)",
      "===========================================================",
      `Tài khoản: ${accountEmail}`,
      `Tổ chức:   ${tenantName}`,
      `Thời gian: ${dateStr}`,
      "",
      "LƯU Ý QUAN TRỌNG:",
      "- Mỗi mã khôi phục chỉ sử dụng được ĐÚNG MỘT LẦN duy nhất.",
      "- Sử dụng mã này khi bạn mất quyền truy cập Google Authenticator.",
      "- Vui lòng lưu trữ file này ở nơi an toàn và bảo mật tuyệt đối.",
      "",
      "DANH SÁCH MÃ KHÔI PHỤC:",
      ...codes.map((c, i) => `  ${i + 1}. ${c}`),
      "==========================================================="
    ].join("\r\n");

    const blob = new Blob([fileContent], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `ai-event-search-recovery-codes-${accountEmail.replace(/[^a-zA-Z0-9]/g, "_")}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  function copyRecoveryCodes() {
    if (!codes || codes.length === 0) return;
    navigator.clipboard.writeText(codes.join("\n")).then(() => {
      setCopiedCodes(true);
      setTimeout(() => setCopiedCodes(false), 2000);
    });
  }

  function copySecret() {
    if (!setup?.secret) return;
    navigator.clipboard.writeText(setup.secret).then(() => {
      setCopiedSecret(true);
      setTimeout(() => setCopiedSecret(false), 2000);
    });
  }

  async function logout() {
    await apiClient.post("/api/auth/logout");
    xoaDash();
    setStatus(null);
    setSetup(null);
    setCodes([]);
    queryClient.setQueryData(["current-user"], null);
  }

  // Tiêu đề + dòng phụ đổi theo từng bước — người dùng luôn biết mình đang ở đâu.
  const [title, subtitle] = !status
    ? ["Đăng nhập", "Điều tra log bằng tiếng Việt, an toàn và có kiểm soát."]
    : status.registration
      ? ["Tham gia tổ chức", status.email]
      : status.authenticated
        ? [`Xin chào${profile.data?.display_name ? `, ${profile.data.display_name}` : ""}`,
           profile.data?.email || status.email]
        : status.needs_setup
          ? ["Bật xác thực hai lớp", status.email]
          : ["Nhập mã xác thực", status.email];

  // Phong cách Apple (docs/apple.DESIGN.md): một cột hẹp giữa trang, không thẻ,
  // không bóng đổ; nút viên thuốc; thứ bậc bằng cỡ chữ, không bằng hộp màu.
  const btnPrimary =
    "flex h-12 w-full items-center justify-center gap-1.5 rounded-full bg-teal-600 px-6 text-[17px] text-white transition hover:bg-teal-500 disabled:opacity-40";
  const btnSecondary =
    "flex h-12 w-full items-center justify-center gap-3 rounded-full border border-slate-300 bg-white px-6 text-[17px] text-slate-900 transition hover:bg-slate-100 disabled:opacity-40";
  const field =
    "w-full rounded-xl border border-slate-300 bg-white px-4 py-3.5 text-[17px] text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-teal-600 focus:ring-4 focus:ring-teal-600/15";
  const link = "text-[15px] text-teal-700 transition hover:underline disabled:opacity-40";

  return (
    <section className="flex min-h-screen flex-col items-center bg-white px-6">
      <div className="flex w-full max-w-[400px] flex-1 flex-col justify-center py-16">
        <header className="flex flex-col items-center text-center">
          <BrandMark size={64} />
          <h1 className="mt-7 font-display text-[32px] font-semibold leading-[1.13] tracking-apple-tight text-slate-950">
            {title}
          </h1>
          {subtitle && (
            <p className="mt-2 break-words text-[17px] leading-[1.47] text-slate-500">{subtitle}</p>
          )}
        </header>

        {error && (
          <p role="alert" className="mt-8 text-center text-[15px] leading-[1.47] text-[#D70015] animate-fade-in">
            {error}
          </p>
        )}

        <div className="mt-10">
          {/* BƯỚC 1: chưa đăng nhập */}
          {!status ? (
            <div className="space-y-6">
              <button onClick={google} className={btnSecondary}>
                <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                  <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z" />
                </svg>
                Tiếp tục với Google
              </button>
              <p className="text-center text-xs leading-[1.5] text-slate-500">
                Đăng nhập bằng Google, rồi xác nhận bằng mã từ Google Authenticator.
                Người dùng mới sẽ gửi yêu cầu tham gia tổ chức sau khi đăng nhập.
              </p>
            </div>
          ) : status.registration ? (
            /* BƯỚC 2: đăng ký / chờ duyệt */
            <div className="space-y-6">
              {status.request_status === "approved" ? (
                <>
                  <p className="text-center text-[17px] leading-[1.47] text-slate-700">
                    Yêu cầu của bạn đã được duyệt. Đăng nhập lại để bật xác thực hai lớp.
                  </p>
                  <button onClick={google} className={btnPrimary}>
                    Tiếp tục <span aria-hidden="true">›</span>
                  </button>
                </>
              ) : status.request_status === "pending" ? (
                <div className="space-y-5 text-center">
                  <p className="text-[17px] leading-[1.47] text-slate-700">
                    Đang chờ quản trị viên tổ chức{" "}
                    <span className="font-semibold text-slate-950">{status.tenant_id}</span>{" "}
                    duyệt yêu cầu.
                  </p>
                  <p className="flex items-center justify-center gap-2 text-xs text-slate-500">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#B64400]" />
                    Tự kiểm tra lại mỗi 10 giây
                  </p>
                  <button disabled={busy} onClick={() => act(refresh)} className={link}>
                    {busy ? "Đang kiểm tra…" : "Kiểm tra ngay"}
                  </button>
                </div>
              ) : (
                <form
                  className="space-y-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    act(async () => {
                      await apiClient.post("/api/auth/join-request", {
                        tenant_id: tenantId.trim(),
                        note
                      });
                      await refresh();
                    });
                  }}
                >
                  {status.request_status === "rejected" && (
                    <p className="text-center text-[15px] text-[#D70015]">
                      Yêu cầu trước đó đã bị từ chối. Bạn có thể gửi lại.
                    </p>
                  )}
                  <label className="block">
                    <span className="sr-only">Mã tổ chức</span>
                    <input
                      required
                      maxLength={100}
                      value={tenantId}
                      onChange={(e) => setTenantId(e.target.value)}
                      placeholder="Mã tổ chức (vd. acme)"
                      className={field}
                    />
                  </label>
                  <label className="block">
                    <span className="sr-only">Lời nhắn gửi quản trị viên</span>
                    <textarea
                      maxLength={500}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      rows={3}
                      placeholder="Lời nhắn cho quản trị viên (không bắt buộc)"
                      className={field + " resize-none"}
                    />
                  </label>
                  <button disabled={busy} className={btnPrimary}>
                    {busy ? "Đang gửi…" : "Gửi yêu cầu"}
                  </button>
                </form>
              )}

              <div className="text-center">
                <button disabled={busy} className={link} onClick={() => act(logout)}>
                  Dùng tài khoản khác
                </button>
              </div>
            </div>
          ) : status.authenticated ? (
            /* BƯỚC 3: đã đăng nhập */
            <div className="space-y-8">
              <p className="flex items-center justify-center gap-1.5 text-[15px] text-slate-500">
                <span aria-hidden="true" className="text-[#248A3D]">✓</span>
                Đã xác thực Google và mã hai lớp
              </p>

              {profile.isError ? (
                <p role="alert" className="text-center text-[15px] text-[#D70015]">
                  Không tải được thông tin tài khoản.{" "}
                  <button onClick={() => profile.refetch()} className="text-teal-700 hover:underline">
                    Thử lại
                  </button>
                </p>
              ) : profile.isPending ? (
                <p className="text-center text-[15px] text-slate-500">Đang tải thông tin…</p>
              ) : (
                <dl className="divide-y divide-slate-200 rounded-2xl bg-slate-100 px-4">
                  {[
                    ["Vai trò", profile.data?.is_platform_admin ? "Quản trị viên hệ thống" : ROLE_LABELS[profile.data?.role] ?? profile.data?.role ?? "—"],
                    ["Tổ chức", profile.data?.tenant_name || profile.data?.tenant_id || "—"]
                  ].map(([label, value]) => (
                    <div key={label} className="flex items-center justify-between gap-4 py-3.5 text-[17px]">
                      <dt className="text-slate-950">{label}</dt>
                      <dd className="truncate text-slate-500">{value}</dd>
                    </div>
                  ))}
                </dl>
              )}

              {codes.length > 0 && (
                <section className="space-y-4">
                  <div>
                    <h2 className="font-display text-[19px] font-semibold tracking-apple-tight text-slate-950">
                      Mã khôi phục
                    </h2>
                    <p className="mt-1 text-[15px] leading-[1.47] text-slate-500">
                      <span className="text-[#B64400]">Lưu lại ngay.</span> Mỗi mã dùng được một lần,
                      khi bạn không mở được Google Authenticator.
                    </p>
                  </div>
                  <div className="grid select-all grid-cols-2 gap-x-6 gap-y-2 rounded-2xl bg-slate-100 px-5 py-4 font-mono text-[15px] text-slate-950">
                    {codes.map((c, idx) => (
                      <div key={idx} className="flex items-baseline gap-2">
                        <span className="w-4 text-right text-xs text-slate-400">{idx + 1}</span>
                        <span>{c}</span>
                      </div>
                    ))}
                  </div>
                  <div className="flex gap-3">
                    <button onClick={downloadRecoveryCodes} className={btnPrimary + " flex-1"}>
                      Tải về (.txt)
                    </button>
                    <button onClick={copyRecoveryCodes} className={btnSecondary + " flex-1"}>
                      {copiedCodes ? "Đã sao chép" : "Sao chép"}
                    </button>
                  </div>
                </section>
              )}

              <div className="space-y-4 text-center">
                <Link href={profile.data?.is_platform_admin ? "/companies" : "/dashboard"} className={btnPrimary}>
                  {profile.data?.is_platform_admin ? "Quản lý công ty" : "Vào bảng điều khiển"} <span aria-hidden="true">›</span>
                </Link>
                <button disabled={busy} className={link} onClick={() => act(logout)}>
                  {busy ? "Đang đăng xuất…" : "Đăng xuất"}
                </button>
              </div>
            </div>
          ) : (
            /* BƯỚC 4: nhập mã / thiết lập TOTP */
            <div className="space-y-6">
              {status.needs_setup && (
                <div className="space-y-5">
                  <p className="text-center text-[17px] leading-[1.47] text-slate-700">
                    Mở <span className="font-semibold text-slate-950">Google Authenticator</span> trên
                    điện thoại và quét mã QR.
                  </p>
                  {!setup ? (
                    <button
                      type="button"
                      disabled={busy}
                      className={btnPrimary}
                      onClick={() =>
                        act(async () => {
                          setSetup((await apiClient.post("/api/auth/mfa/setup")).data);
                        })
                      }
                    >
                      {busy ? "Đang tạo mã QR…" : "Tạo mã QR"}
                    </button>
                  ) : (
                    <div className="flex flex-col items-center gap-4 rounded-2xl bg-slate-100 px-5 py-6">
                      <img
                        src={setup.qr_data_url}
                        width="184"
                        height="184"
                        alt="Mã QR thiết lập Google Authenticator"
                        className="rounded-xl bg-white p-2"
                      />
                      <div className="text-center">
                        <p className="text-xs text-slate-500">Không quét được? Nhập khoá này:</p>
                        <div className="mt-1.5 flex items-center justify-center gap-3">
                          <code className="select-all font-mono text-[15px] text-slate-950">
                            {setup.secret}
                          </code>
                          <button type="button" onClick={copySecret} className="text-[15px] text-teal-700 hover:underline">
                            {copiedSecret ? "Đã chép" : "Sao chép"}
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              <form
                className="space-y-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  act(async () => {
                    const endpoint = status.needs_setup
                      ? "confirm"
                      : recovery
                        ? "recovery"
                        : "verify";
                    const { data } = await apiClient.post("/api/auth/mfa/" + endpoint, { code });
                    setCodes(data.recovery_codes ?? []);
                    setCode("");
                    setSetup(null);
                    await refresh();
                  });
                }}
              >
                <label className="block">
                  <span className="sr-only">
                    {recovery ? "Mã khôi phục" : "Mã xác thực 6 số"}
                  </span>
                  <input
                    value={code}
                    onChange={(e) => setCode(e.target.value.trim())}
                    autoComplete="one-time-code"
                    autoFocus
                    placeholder={recovery ? "Mã khôi phục" : "Mã 6 số"}
                    inputMode={recovery ? "text" : "numeric"}
                    maxLength={recovery ? 32 : 8}
                    required
                    className={field + " text-center font-mono text-[22px] tracking-[0.3em] placeholder:font-sans placeholder:text-[17px] placeholder:tracking-normal"}
                  />
                </label>
                <button disabled={busy || (status.needs_setup && !setup)} className={btnPrimary}>
                  {busy
                    ? "Đang xác minh…"
                    : status.needs_setup
                      ? "Hoàn tất thiết lập"
                      : "Tiếp tục"}
                </button>
              </form>

              <div className="flex flex-col items-center gap-3">
                {!status.needs_setup && (
                  <button
                    type="button"
                    onClick={() => {
                      setRecovery(!recovery);
                      setCode("");
                    }}
                    className={link}
                  >
                    {recovery ? "Dùng Google Authenticator" : "Dùng mã khôi phục"}
                  </button>
                )}
                <button disabled={busy} className={link} onClick={() => act(logout)}>
                  Dùng tài khoản khác
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      <footer className="flex flex-col items-center gap-1.5 pb-8 text-xs text-slate-400">
        <span className="flex items-center gap-1.5">
          <span
            className={"h-1.5 w-1.5 rounded-full " + (aiOnline ? "bg-[#248A3D]" : "bg-slate-300")}
          />
          {aiOnline ? "AI sẵn sàng" : "AI đang kết nối"}
        </span>
        <Link href="/gioi-thieu" className="text-sm text-teal-700 hover:underline">Giới thiệu và hướng dẫn sử dụng</Link>
      </footer>
    </section>
  );
}
