"use client";

import { xoaDash } from "@/lib/dash-cache";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { getProvider, me } from "@/lib/api/chat";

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

  return (
    <div className="flex min-h-screen flex-col items-center justify-center p-4 sm:p-6">
      {/* Brand Header */}
      <div className="mb-6 flex flex-col items-center text-center">
        <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl border border-teal-200 bg-gradient-to-br from-teal-50 to-emerald-50 shadow-sm">
          <svg
            width="28"
            height="28"
            viewBox="0 0 24 24"
            fill="none"
            stroke="hsl(173, 80%, 36%)"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
          </svg>
        </div>
        <div className="text-[11px] font-bold uppercase tracking-[0.25em] text-teal-700">
          Nền tảng SOC
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
          AI Event Search
        </h1>
        <p className="mt-1 text-xs text-slate-500 sm:text-sm">
          Hỏi log bằng tiếng Việt · Sinh SQL ClickHouse · Ánh xạ MITRE ATT&amp;CK
        </p>
      </div>

      {/* Main Auth Card */}
      <div className="w-full max-w-lg rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xl sm:p-8">
        {/* Status Header */}
        <div className="mb-5 flex items-center justify-between border-b border-slate-100 pb-4">
          <h2 className="text-lg font-bold text-slate-800">
            {status?.authenticated
              ? "Thông tin tài khoản"
              : status?.registration
                ? "Yêu cầu tham gia tổ chức"
                : status
                  ? "Xác thực bảo mật 2 lớp"
                  : "Đăng nhập hệ thống"}
          </h2>

          {/* AI Status Badge */}
          <div className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-600">
            <span className="relative flex h-2 w-2">
              {aiOnline && (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-500 opacity-60" />
              )}
              <span
                className={
                  "relative inline-flex h-2 w-2 rounded-full " +
                  (aiOnline ? "bg-emerald-500" : "bg-slate-400")
                }
              />
            </span>
            <span className="font-medium">{aiOnline ? "AI sẵn sàng" : "AI đang kết nối"}</span>
          </div>
        </div>

        {/* Error Alert */}
        {error && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700 animate-fade-in"
          >
            <svg
              className="mt-0.5 h-4 w-4 shrink-0 text-red-500"
              viewBox="0 0 20 20"
              fill="currentColor"
            >
              <path
                fillRule="evenodd"
                d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.28 7.22a.75.75 0 00-1.06 1.06L8.94 10l-1.72 1.72a.75.75 0 101.06 1.06L10 11.06l1.72 1.72a.75.75 0 101.06-1.06L11.06 10l1.72-1.72a.75.75 0 00-1.06-1.06L10 8.94 8.28 7.22z"
                clipRule="evenodd"
              />
            </svg>
            <div className="flex-1 text-xs sm:text-sm">{error}</div>
          </div>
        )}

        {/* STATE 1: Not Logged In */}
        {!status ? (
          <div className="space-y-5">
            <p className="text-sm leading-relaxed text-slate-600">
              Hệ thống yêu cầu xác thực qua tài khoản Google và mã OTP từ ứng dụng Google Authenticator. Người dùng mới có thể đăng nhập Google để gửi yêu cầu tham gia tổ chức.
            </p>

            <button
              onClick={google}
              className="flex w-full items-center justify-center gap-3 rounded-xl border border-slate-300 bg-white px-5 py-3.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-600"
            >
              {/* Google G logo SVG */}
              <svg width="20" height="20" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                />
                <path
                  fill="#34A853"
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                />
                <path
                  fill="#EA4335"
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                />
              </svg>
              <span>Đăng nhập / Đăng ký bằng Google</span>
            </button>

            <div className="rounded-xl bg-slate-50 p-3.5 text-center text-xs text-slate-500">
              🔒 Phiên đăng nhập được bảo vệ bởi tiêu chuẩn OIDC PKCE và xác thực TOTP hai lớp.
            </div>
          </div>
        ) : status.registration ? (
          /* STATE 2: Registration / Pending Approval */
          <div className="space-y-5">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-600">
              Tài khoản Google: <strong className="font-semibold text-slate-800">{status.email}</strong>
            </div>

            {status.request_status === "approved" ? (
              <div className="space-y-4">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs leading-relaxed text-emerald-800">
                  🎉 Yêu cầu tham gia tổ chức đã được quản trị viên phê duyệt. Vui lòng nhấn nút bên dưới để thiết lập xác thực 2 lớp (Google Authenticator).
                </div>
                <button
                  onClick={google}
                  className="w-full rounded-xl bg-teal-700 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-800"
                >
                  Đăng nhập để tiếp tục
                </button>
              </div>
            ) : status.request_status === "pending" ? (
              <div className="space-y-4 text-center">
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs leading-relaxed text-amber-800">
                  ⏳ Đang chờ quản trị viên tổ chức <strong>{status.tenant_id}</strong> duyệt yêu cầu. Trang này tự động kiểm tra mỗi 10 giây.
                </div>
                <button
                  disabled={busy}
                  onClick={() => act(refresh)}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-700 underline underline-offset-4 hover:text-teal-800"
                >
                  {busy ? "Đang kiểm tra…" : "Kiểm tra trạng thái ngay"}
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
                  <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
                    Yêu cầu trước đó đã bị từ chối. Bạn có thể gửi lại thông tin mới bên dưới.
                  </div>
                )}
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    Mã tổ chức (Tenant ID) <span className="text-red-500">*</span>
                  </label>
                  <input
                    required
                    maxLength={100}
                    value={tenantId}
                    onChange={(e) => setTenantId(e.target.value)}
                    placeholder="Ví dụ: acme hoặc globex"
                    className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm shadow-sm transition focus:border-teal-500 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    Lời nhắn gửi quản trị viên
                  </label>
                  <textarea
                    maxLength={500}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={3}
                    placeholder="Giới thiệu vị trí hoặc mục đích sử dụng…"
                    className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm shadow-sm transition focus:border-teal-500 focus:outline-none focus:ring-1 focus:ring-teal-500"
                  />
                </div>
                <button
                  disabled={busy}
                  className="w-full rounded-xl bg-teal-700 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-800 disabled:opacity-50"
                >
                  {busy ? "Đang gửi…" : "Gửi yêu cầu tham gia"}
                </button>
              </form>
            )}

            <div className="border-t border-slate-100 pt-3 text-center">
              <button
                disabled={busy}
                className="text-xs font-semibold text-red-600 transition hover:text-red-700"
                onClick={() =>
                  act(async () => {
                    await apiClient.post("/api/auth/logout");
                    xoaDash();
                    setStatus(null);
                    queryClient.setQueryData(["current-user"], null);
                  })
                }
              >
                Đăng xuất / Đổi tài khoản khác
              </button>
            </div>
          </div>
        ) : status.authenticated ? (
          /* STATE 3: Authenticated (Profile View + Recovery Codes) */
          <div className="space-y-5">
            <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
              <span className="h-2 w-2 rounded-full bg-emerald-500" />
              Đã xác thực Google và Google Authenticator (TOTP)
            </div>

            {profile.isError ? (
              <p role="alert" className="text-xs text-red-700">
                Không tải được thông tin cá nhân.
                <button onClick={() => profile.refetch()} className="ml-2 underline">
                  Thử lại
                </button>
              </p>
            ) : profile.isPending ? (
              <p className="text-xs text-slate-500">Đang tải thông tin…</p>
            ) : (
              <dl className="divide-y divide-slate-100 rounded-xl border border-slate-200/80 bg-slate-50/50 p-4 text-xs">
                {[
                  ["Họ và tên", profile.data?.display_name || "Chưa cập nhật"],
                  ["Email", profile.data?.email || status.email],
                  ["Vai trò", ROLE_LABELS[profile.data?.role] ?? profile.data?.role ?? "—"],
                  ["Tổ chức", profile.data?.tenant_name || profile.data?.tenant_id || "—"]
                ].map(([label, value]) => (
                  <div key={label} className="grid grid-cols-[100px_1fr] gap-2 py-2.5">
                    <dt className="text-slate-500">{label}</dt>
                    <dd className="break-words font-semibold text-slate-800">{value}</dd>
                  </div>
                ))}
              </dl>
            )}

            {/* RECOVERY CODES BOX + DOWNLOAD BUTTON */}
            {codes.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 space-y-3">
                <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
                  <svg className="h-4 w-4 text-amber-600" viewBox="0 0 20 20" fill="currentColor">
                    <path
                      fillRule="evenodd"
                      d="M8.485 2.495c.673-1.167 2.357-1.167 3.03 0l6.28 10.875c.673 1.167-.17 2.625-1.516 2.625H3.72c-1.347 0-2.189-1.458-1.515-2.625L8.485 2.495zM10 5a.75.75 0 01.75.75v3.5a.75.75 0 01-1.5 0v-3.5A.75.75 0 0110 5zm0 9a1 1 0 100-2 1 1 0 000 2z"
                      clipRule="evenodd"
                    />
                  </svg>
                  <span>MÃ KHÔI PHỤC TÀI KHOẢN (LƯU LẠI NGAY)</span>
                </div>
                <p className="text-[11px] leading-relaxed text-amber-800">
                  Mỗi mã chỉ dùng được <strong>1 lần duy nhất</strong> khi bạn mất điện thoại hoặc không mở được ứng dụng Google Authenticator.
                </p>

                {/* Codes Grid */}
                <div className="grid grid-cols-2 gap-2 rounded-lg border border-amber-200 bg-white p-3 font-mono text-xs font-semibold text-slate-800 select-all">
                  {codes.map((c, idx) => (
                    <div key={idx} className="flex items-center gap-1.5">
                      <span className="text-[10px] text-slate-400">{idx + 1}.</span>
                      <span>{c}</span>
                    </div>
                  ))}
                </div>

                {/* Action Buttons: Download + Copy */}
                <div className="flex items-center gap-2 pt-1">
                  <button
                    onClick={downloadRecoveryCodes}
                    className="flex flex-1 items-center justify-center gap-2 rounded-lg bg-amber-600 px-3 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-amber-700"
                  >
                    <svg
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                      <polyline points="7 10 12 15 17 10" />
                      <line x1="12" y1="15" x2="12" y2="3" />
                    </svg>
                    <span>Tải file mã (.txt)</span>
                  </button>

                  <button
                    onClick={copyRecoveryCodes}
                    className="flex items-center justify-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 py-2 text-xs font-semibold text-amber-900 transition hover:bg-amber-100"
                  >
                    {copiedCodes ? (
                      <span className="text-emerald-700 font-bold">Đã sao chép!</span>
                    ) : (
                      <>
                        <svg
                          width="14"
                          height="14"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                        </svg>
                        <span>Sao chép</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            )}

            {/* Navigation buttons */}
            <div className="flex items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <Link
                href="/dashboard"
                className="flex items-center gap-2 rounded-xl bg-teal-700 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition hover:bg-teal-800"
              >
                <span>Vào bảng điều khiển</span>
                <span>→</span>
              </Link>

              <button
                disabled={busy}
                className="rounded-xl px-4 py-2.5 text-xs font-semibold text-red-600 transition hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                onClick={() =>
                  act(async () => {
                    await apiClient.post("/api/auth/logout");
                    xoaDash();
                    setStatus(null);
                    setCodes([]);
                    setSetup(null);
                    queryClient.setQueryData(["current-user"], null);
                  })
                }
              >
                {busy ? "Đang đăng xuất…" : "Đăng xuất"}
              </button>
            </div>
          </div>
        ) : (
          /* STATE 4: TOTP Verification / Initial Setup */
          <div className="space-y-5">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
              Xác thực cho tài khoản:{" "}
              <strong className="font-semibold text-slate-900">{status.email}</strong>
            </div>

            {status.needs_setup ? (
              <div className="space-y-4">
                <p className="text-xs text-slate-600 leading-relaxed">
                  Tài khoản của bạn cần kích hoạt xác thực 2 lớp (MFA). Mở ứng dụng{" "}
                  <strong>Google Authenticator</strong> trên điện thoại để quét mã QR:
                </p>

                {!setup ? (
                  <button
                    type="button"
                    disabled={busy}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-teal-700 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-800 disabled:opacity-50"
                    onClick={() =>
                      act(async () => {
                        setSetup((await apiClient.post("/api/auth/mfa/setup")).data);
                      })
                    }
                  >
                    {busy ? "Đang tạo mã QR…" : "Tạo mã QR Google Authenticator"}
                  </button>
                ) : (
                  <div className="flex flex-col items-center space-y-3 rounded-xl border border-slate-200 bg-slate-50/50 p-4">
                    <div className="rounded-lg bg-white p-2 shadow-sm border border-slate-200">
                      <img
                        src={setup.qr_data_url}
                        width="200"
                        height="200"
                        alt="QR thiết lập TOTP"
                        className="mx-auto"
                      />
                    </div>
                    <div className="w-full text-center">
                      <div className="text-[11px] text-slate-500 mb-1">
                        Hoặc nhập khóa thủ công nếu không quét được QR:
                      </div>
                      <div className="flex items-center justify-center gap-2">
                        <code className="rounded bg-slate-200/80 px-2 py-1 font-mono text-xs font-bold text-slate-800 select-all">
                          {setup.secret}
                        </code>
                        <button
                          type="button"
                          onClick={copySecret}
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          {copiedSecret ? "Đã chép!" : "Sao chép"}
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-600">
                  {recovery ? "Nhập mã khôi phục 10 ký tự:" : "Mở Google Authenticator và nhập mã 6 số:"}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setRecovery(!recovery);
                    setCode("");
                  }}
                  className="text-xs font-semibold text-teal-700 hover:underline"
                >
                  {recovery ? "Dùng Google Authenticator" : "Dùng mã khôi phục"}
                </button>
              </div>
            )}

            {/* OTP Form */}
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
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  {recovery ? "Mã phục hồi dự phòng" : "Mã bảo mật 6 số"}
                </label>
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value.trim())}
                  autoComplete="one-time-code"
                  autoFocus
                  placeholder={recovery ? "Nhập mã phục hồi..." : "000000"}
                  inputMode={recovery ? "text" : "numeric"}
                  maxLength={recovery ? 32 : 8}
                  required
                  className="mt-1 w-full rounded-xl border border-slate-300 px-4 py-3 text-center font-mono text-lg font-bold tracking-widest text-slate-900 shadow-sm transition focus:border-teal-500 focus:outline-none focus:ring-1 focus:ring-teal-500"
                />
              </div>

              <button
                disabled={busy || (status.needs_setup && !setup)}
                className="w-full rounded-xl bg-teal-700 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-teal-800 disabled:opacity-50"
              >
                {busy
                  ? "Đang xác minh…"
                  : status.needs_setup
                    ? "Xác nhận & Hoàn tất thiết lập"
                    : "Xác minh đăng nhập"}
              </button>
            </form>

            <div className="border-t border-slate-100 pt-3 text-center">
              <button
                disabled={busy}
                className="text-xs font-semibold text-slate-500 hover:text-slate-800"
                onClick={() =>
                  act(async () => {
                    await apiClient.post("/api/auth/logout");
                    xoaDash();
                    setStatus(null);
                    setSetup(null);
                    setCodes([]);
                    queryClient.setQueryData(["current-user"], null);
                  })
                }
              >
                Đăng xuất / Đổi tài khoản khác
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Footer Info */}
      <div className="mt-8 text-center text-xs text-slate-400">
        AI Event Search · SOC Investigation Copilot
      </div>
    </div>
  );
}
