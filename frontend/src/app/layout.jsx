import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { Providers } from "@/components/providers";
import { AppShell } from "@/components/app-shell";

const inter = Inter({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  variable: "--font-inter"
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500"],
  display: "swap",
  variable: "--font-jetbrains-mono"
});

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:5173";

export const metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "AI Event Search — Nền tảng điều tra log an ninh SOC bằng AI",
    template: "%s | AI Event Search"
  },
  description:
    "Nền tảng SOC hỗ trợ điều tra sự kiện an ninh mạng bằng tiếng Việt, tự động sinh truy vấn SQL ClickHouse an toàn, ánh xạ MITRE ATT&CK và kiểm toán đầy đủ.",
  applicationName: "AI Event Search",
  keywords: [
    "AI Event Search",
    "SOC",
    "SIEM",
    "ClickHouse",
    "MITRE ATT&CK",
    "An ninh mạng",
    "Điều tra log",
    "Threat Hunting"
  ],
  authors: [{ name: "AI Event Search Team" }],
  alternates: {
    canonical: "./"
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true
    }
  },
  openGraph: {
    type: "website",
    locale: "vi_VN",
    url: SITE_URL,
    siteName: "AI Event Search",
    title: "AI Event Search — Nền tảng điều tra log an ninh SOC bằng AI",
    description:
      "Hỏi log an ninh bằng tiếng Việt, sinh SQL ClickHouse có kiểm duyệt và đối chiếu MITRE ATT&CK."
  },
  twitter: {
    card: "summary_large_image",
    title: "AI Event Search — Nền tảng điều tra log an ninh SOC bằng AI",
    description:
      "Hỏi log an ninh bằng tiếng Việt, sinh SQL ClickHouse có kiểm duyệt và đối chiếu MITRE ATT&CK."
  }
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0d9488"
};

const JSON_LD = {
  "@context": "https://schema.org",
  "@type": "WebApplication",
  name: "AI Event Search",
  applicationCategory: "SecurityApplication",
  operatingSystem: "Web",
  inLanguage: "vi",
  description:
    "Nền tảng SOC hỗ trợ điều tra sự kiện an ninh mạng bằng tiếng Việt, sinh SQL ClickHouse và ánh xạ MITRE ATT&CK.",
  url: SITE_URL
};

export default function RootLayout({ children }) {
  return (
    <html
      lang="vi"
      className={`${inter.variable} ${jetbrainsMono.variable}`}
      suppressHydrationWarning
    >
      <body className="bg-background text-foreground">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD) }}
        />
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
