"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { useState } from "react";

export function Providers({ children }) {
  // Giữ dữ liệu 30 giây: quay lại một module vừa xem thì hiện ngay, không gọi
  // lại mọi API. Từng truy vấn cần dữ liệu tươi hơn (lượt điều tra đang chạy,
  // phiên đăng nhập) vẫn tự đặt staleTime/refetchInterval riêng.
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: 1 }
        }
      })
  );

  return (
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false}>
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </ThemeProvider>
  );
}
