import axios from "axios";

import { xoaDash } from "@/lib/dash-cache";

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_GATEWAY_URL,
  timeout: 15000,
  withCredentials: true
});

apiClient.interceptors.request.use(async (config) => {
  if (typeof window === "undefined") {
    return config;
  }

  if (!["get", "head", "options"].includes(config.method ?? "get")) {
    const { data } = await apiClient.get("/api/auth/status");
    config.headers["X-CSRF-Token"] = data.csrf_token;
  }

  return config;
});

/**
 * Chua chon danh tinh -> moi loi goi tra 401 va giao dien trong nhu hong.
 * Dua thang ve trang chon danh tinh thay vi de nguoi dung doan.
 *
 * Bo qua chinh trang /login de khong tao vong lap chuyen huong.
 */
apiClient.interceptors.response.use(
  (res) => res,
  (error) => {
    if (
      error?.response?.status === 401 &&
      typeof window !== "undefined" &&
      !window.location.pathname.startsWith("/login")
    ) {
      window.localStorage.removeItem("token");
      xoaDash();
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);
