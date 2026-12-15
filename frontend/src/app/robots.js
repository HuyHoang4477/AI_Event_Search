const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:5173";

export default function robots() {
  return {
    rules: [
      {
        userAgent: "*",
        allow: "/",
        disallow: ["/api/"]
      }
    ],
    sitemap: `${SITE_URL}/sitemap.xml`
  };
}
