import "./globals.css";
import { Providers } from "@/components/providers";
import { AppShell } from "@/components/app-shell";

export const metadata = {
  title: "AI Event Search | Nền tảng điều tra SOC bằng tiếng Việt",
  description: "Tra cứu, duyệt truy vấn SQL ClickHouse và phân tích sự kiện an ninh mạng theo MITRE ATT&CK bằng tiếng Việt."
};

export default function RootLayout({ children }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <body className="bg-background text-foreground">
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
