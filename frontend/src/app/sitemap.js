const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:5173";

export default function sitemap() {
  const now = new Date();
  const routes = [
    { path: "/", priority: 1.0, changeFrequency: "weekly" },
    { path: "/search", priority: 0.9, changeFrequency: "daily" },
    { path: "/dashboard", priority: 0.8, changeFrequency: "daily" },
    { path: "/ingest", priority: 0.8, changeFrequency: "weekly" },
    { path: "/collectors", priority: 0.7, changeFrequency: "weekly" },
    { path: "/audit", priority: 0.7, changeFrequency: "daily" },
    { path: "/login", priority: 0.5, changeFrequency: "monthly" }
  ];

  return routes.map((route) => ({
    url: `${SITE_URL}${route.path}`,
    lastModified: now,
    changeFrequency: route.changeFrequency,
    priority: route.priority
  }));
}
