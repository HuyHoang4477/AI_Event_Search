"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { login, loginOptions } from "@/lib/api/chat";

/**
 * Chọn danh tính phiên làm việc.
 *
 * ĐÂY CHƯA PHẢI ĐĂNG NHẬP THẬT, và màn hình này nói thẳng điều đó.
 *
 * Bản cũ là một form email/mật khẩu **giả hoàn toàn**: bấm "Sign in" chỉ quay
 * một vòng 1,5 giây rồi không lưu gì. Hệ quả là mọi lời gọi API đều thiếu
 * header `Authorization` và trả 401 — giao diện trông như hỏng.
 *
 * Tệ hơn: một form mật khẩu không kiểm mật khẩu là thứ khiến người xem demo
 * tưởng hệ thống có xác thực thật. Thà hiện đúng cơ chế đang dùng
 * (`Bearer <khách hàng>:<mã người dùng>`, xem `app/api/deps.py`) còn hơn diễn
 * một lớp bảo mật không tồn tại.
 *
 * Đổi sang JWT thật chỉ phải sửa MỘT hàm ở backend và màn hình này.
 */

/* Danh sách tài khoản đọc TỪ API, không ghi cứng ở giao diện.
   Ghi cứng thì thêm một người dùng vào cơ sở dữ liệu là màn hình này sai
   ngay, mà không báo gì. */

export default function LoginPage() {
  const router = useRouter();
  const [dangDung, setDangDung] = useState(null);

  useEffect(() => {
    try {
      setDangDung(window.localStorage.getItem("token"));
    } catch {
      /* chế độ riêng tư chặn localStorage — vẫn cho chọn lại */
    }
  }, []);

  const dsNguoiDung = useQuery({
    queryKey: ["login-options"],
    queryFn: loginOptions,
    retry: 1
  });

  const dangNhap = useMutation({
    mutationFn: (email) => login(email),
    onSuccess: (data) => {
      // Token do MÁY CHỦ cấp, không phải giao diện tự ghép. Đổi sang JWT thật
      // thì màn hình này không phải sửa gì.
      window.localStorage.setItem("token", data.token);
      window.localStorage.setItem("user", JSON.stringify(data.user));
      router.push("/search");
    }
  });

  function dangXuat() {
    window.localStorage.removeItem("token");
    window.localStorage.removeItem("user");
    setDangDung(null);
  }

  return (
    <div className="flex min-h-[70vh] items-center justify-center animate-fade-in">
      <section className="w-full max-w-md">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-teal-200 bg-gradient-to-br from-teal-50 to-violet-50">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="hsl(173, 80%, 36%)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
            </svg>
          </div>
          <h2 className="gradient-text text-2xl font-bold">AI Event Search</h2>
          <p className="mt-2 text-[13px] text-slate-500">
            Chọn danh tính để bắt đầu phiên điều tra.
          </p>
        </div>

        <div className="glass-glow space-y-3 rounded-2xl p-6">
          {dangDung && (
            <div className="flex items-center justify-between rounded-xl bg-emerald-50 px-3 py-2 text-[12px]">
              <span className="text-emerald-700">
                Đang dùng: <code className="font-mono">{dangDung}</code>
              </span>
              <button
                type="button"
                onClick={dangXuat}
                className="text-slate-500 hover:text-slate-900"
              >
                Đổi
              </button>
            </div>
          )}

          {dsNguoiDung.isLoading && (
            <p className="px-1 py-2 text-[12px] text-slate-500">Đang tải…</p>
          )}
          {dsNguoiDung.isError && (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              Không kết nối được máy chủ. Kiểm tra backend đang chạy ở{" "}
              <code>127.0.0.1:8000</code>.
            </p>
          )}
          {dangNhap.isError && (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              Đăng nhập không thành công.
            </p>
          )}

          {(dsNguoiDung.data ?? []).map((u) => (
            <button
              key={u.id}
              type="button"
              disabled={dangNhap.isPending}
              onClick={() => dangNhap.mutate(u.email)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-left transition hover:border-teal-300 hover:bg-slate-100"
            >
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-medium text-slate-900">
                  {u.display_name}
                </span>
                <span
                  className={
                    "rounded px-2 py-0.5 font-mono text-[10px] " +
                    (u.tenant_id === "acme"
                      ? "bg-teal-50 text-teal-700"
                      : "bg-violet-50 text-violet-700")
                  }
                >
                  {u.tenant_id}
                </span>
              </div>
              <div className="mt-0.5 text-[11px] text-slate-500">
                {u.email} · {u.role}
              </div>
            </button>
          ))}

          {/* Chọn hai khách hàng khác nhau rồi hỏi cùng một câu là cách nhanh
              nhất để THẤY việc cách ly dữ liệu có thật — không phải đọc code. */}
          <p className="rounded-lg bg-slate-50 px-3 py-2 text-[11px] leading-relaxed text-slate-500">
            Thử chọn <strong>ACME</strong> rồi <strong>Globex</strong> và hỏi
            cùng một câu: mỗi bên chỉ thấy dữ liệu của mình. Đó là bốn lớp cách
            ly đang hoạt động, không phải giao diện lọc hộ.
          </p>
        </div>

        <p className="mt-6 text-center text-[11px] leading-relaxed text-slate-500">
          Xác thực <strong>tạm thời</strong> dạng{" "}
          <code className="font-mono">Bearer &lt;khách hàng&gt;:&lt;mã người dùng&gt;</code>.
          <br />
          Chưa có mật khẩu — đổi sang JWT chỉ phải sửa một hàm ở backend.
        </p>
      </section>
    </div>
  );
}
