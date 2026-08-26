# 🖥️ Hướng dẫn Setup Frontend — AI Event Search & Investigation Platform

Dựa trên kiến trúc trong README: **React / Next.js** → gọi **REST API Gateway** → hiển thị kết quả từ **Search Service** / **AI Service** (Dashboard, AI Search, DSL/KQL Search, Audit Log).

---

## I. Chuẩn bị môi trường

| Công cụ | Phiên bản gợi ý | Kiểm tra |
|---|---|---|
| Node.js | ≥ 20.x LTS | `node -v` |
| pnpm (khuyến nghị) hoặc npm | pnpm ≥ 9.x | `pnpm -v` |
| Git | mới nhất | `git --version` |
| Docker + Docker Compose | để chạy cùng backend | `docker --version` |

```bash
# Cài pnpm nếu chưa có
npm install -g pnpm
```

---

## II. Khởi tạo dự án Next.js

```bash
pnpm create next-app@latest ai-event-search-fe \
  --typescript \
  --tailwind \
  --eslint \
  --app \
  --src-dir \
  --import-alias "@/*"

cd ai-event-search-fe
```

Chọn **App Router** (không dùng Pages Router) vì dễ tổ chức theo module (search, dashboard, audit...).

---

## III. Cấu trúc thư mục đề xuất

```text
src/
├── app/
│   ├── (auth)/login/page.tsx
│   ├── (main)/
│   │   ├── search/page.tsx         # AI Search + DSL/KQL Search
│   │   ├── dashboard/page.tsx      # Top IP/User/Host, Severity, Timeline
│   │   ├── events/[id]/page.tsx    # Event Detail / Drill-down
│   │   ├── audit/page.tsx          # Audit Log
│   │   └── layout.tsx
│   ├── layout.tsx
│   └── globals.css
├── components/
│   ├── search/
│   │   ├── SearchBar.tsx
│   │   ├── ModeToggle.tsx          # AI / DSL / KQL switch
│   │   ├── DSLViewer.tsx           # hiển thị prompt gốc + DSL sinh ra
│   │   └── ResultsTable.tsx
│   ├── dashboard/
│   │   ├── TopEntitiesChart.tsx
│   │   ├── SeverityPieChart.tsx
│   │   └── EventTimelineChart.tsx
│   ├── audit/AuditTable.tsx
│   └── ui/                         # shadcn/ui components
├── lib/
│   ├── api/                        # client gọi REST API Gateway
│   │   ├── client.ts
│   │   ├── search.ts
│   │   ├── aiSearch.ts
│   │   └── audit.ts
│   ├── hooks/
│   └── utils.ts
├── stores/                         # zustand stores
│   └── searchStore.ts
└── types/
    └── event.ts                    # ECS event types
```

---

## IV. Cài đặt các thư viện chính

```bash
# UI kit (khuyến nghị cho dashboard SOC)
pnpm dlx shadcn@latest init

# Data fetching & state
pnpm add @tanstack/react-query axios zustand

# Biểu đồ cho Dashboard (Top IP/User/Host, Severity, Timeline)
pnpm add recharts

# Bảng dữ liệu (Results table, Audit log) với sort/filter/pagination
pnpm add @tanstack/react-table

# Hiển thị / highlight JSON DSL sinh ra từ AI
pnpm add react-json-view-lite

# Đa ngôn ngữ (README yêu cầu hỗ trợ tiếng Việt)
pnpm add next-intl

# Form & validate (login, ingest form nếu cần)
pnpm add react-hook-form zod @hookform/resolvers

# Date/time cho Time Range query & Timeline chart
pnpm add date-fns
```

---

## V. Cấu hình biến môi trường

Tạo `.env.local`:

```env
NEXT_PUBLIC_API_GATEWAY_URL=http://localhost:8080/api
NEXT_PUBLIC_ENABLE_AI_SEARCH=true
NEXT_PUBLIC_APP_NAME=AI Event Search Platform
```

`src/lib/api/client.ts`:

```ts
import axios from "axios";

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_GATEWAY_URL,
  timeout: 15000,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});
```

---

## VI. Xây dựng luồng "Graceful Fallback" ở FE

Đây là điểm khác biệt cốt lõi của hệ thống — FE phải chủ động xử lý khi AI Service lỗi mà **không gián đoạn nghiệp vụ**:

```ts
// src/lib/api/aiSearch.ts
export async function searchWithFallback(prompt: string) {
  try {
    const res = await apiClient.post("/ai-search", { prompt });
    return { mode: "AI", dsl: res.data.dsl, results: res.data.results };
  } catch (err) {
    // AI Service down → tự động chuyển sang chế độ DSL thủ công
    return { mode: "FALLBACK", dsl: null, results: null, error: err };
  }
}
```

Trong `ModeToggle.tsx` / `SearchBar.tsx`:
- Khi `mode === "FALLBACK"` → hiện banner cảnh báo nhẹ ("AI Search đang gián đoạn, chuyển sang DSL Search") và tự mở tab DSL/KQL với ô nhập cho phép sửa tay.
- Luôn hiển thị **prompt gốc** và **DSL sinh ra** cạnh nhau (transparency) khi ở mode AI.

---

## VII. Các trang & component theo từng module

| Module README | Trang/Component FE | Ghi chú |
|---|---|---|
| AI Search | `search/page.tsx` + `SearchBar`, `DSLViewer` | Toggle AI ⇄ DSL ⇄ KQL |
| Search (DSL/KQL) | `ResultsTable.tsx` | Pagination, export CSV |
| Summarization | Panel tóm tắt phía trên `ResultsTable` | Top User/IP/Host, cảnh báo anomaly |
| Dashboard | `dashboard/page.tsx` | 3 chart: Top Entities, Severity, Timeline |
| Event Detail | `events/[id]/page.tsx` | Drill-down, xem event liên quan theo timeline |
| Audit | `audit/page.tsx` + `AuditTable.tsx` | User, Prompt, DSL, Latency, Result Count |

Ví dụ nhanh `SeverityPieChart.tsx` (dùng recharts):

```tsx
import { PieChart, Pie, Cell, Tooltip } from "recharts";

const COLORS = ["#22c55e", "#eab308", "#f97316", "#dc2626"];

export function SeverityPieChart({ data }: { data: { name: string; value: number }[] }) {
  return (
    <PieChart width={280} height={280}>
      <Pie data={data} dataKey="value" nameKey="name" outerRadius={100}>
        {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
      </Pie>
      <Tooltip />
    </PieChart>
  );
}
```

---

## VIII. Export CSV (module Search)

```bash
pnpm add papaparse
```

```ts
import Papa from "papaparse";

export function exportToCSV(rows: Record<string, unknown>[], filename = "events.csv") {
  const csv = Papa.unparse(rows);
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
}
```

---

## IX. Theme / giao diện SOC

- Ưu tiên **dark mode** mặc định (chuẩn dashboard SOC), dùng `next-themes`.
- Bảng màu severity nên nhất quán: Info (xanh), Low (vàng), Medium (cam), High/Critical (đỏ).
- Dùng font monospace cho vùng hiển thị DSL/JSON để dễ đọc.

```bash
pnpm add next-themes
```

---

## X. Testing

```bash
pnpm add -D vitest @testing-library/react @testing-library/jest-dom jsdom
pnpm add -D playwright @playwright/test   # E2E cho luồng Search & Fallback
```

Ưu tiên viết test cho:
1. `searchWithFallback` (mock AI Service lỗi → đảm bảo fallback đúng)
2. `ResultsTable` render đúng với dữ liệu rỗng/lớn
3. E2E: nhập prompt → thấy DSL → thấy kết quả → export CSV

---

## XI. Dockerize FE (khớp với Docker Compose toàn hệ thống ở Tháng 6)

`Dockerfile`:

```dockerfile
FROM node:20-alpine AS base
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN corepack enable && pnpm install --frozen-lockfile

FROM base AS build
COPY . .
RUN pnpm build

FROM node:20-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/.next ./.next
COPY --from=build /app/public ./public
COPY --from=build /app/package.json ./package.json
COPY --from=build /app/node_modules ./node_modules
EXPOSE 3000
CMD ["node_modules/.bin/next", "start"]
```

Thêm vào `docker-compose.yml` gốc:

```yaml
services:
  frontend:
    build: ./ai-event-search-fe
    ports:
      - "3000:3000"
    environment:
      - NEXT_PUBLIC_API_GATEWAY_URL=http://api-gateway:8080/api
    depends_on:
      - api-gateway
```

---

## XII. Checklist theo Timeline README (map sang việc FE cần làm)

| Tháng | Việc FE tương ứng |
|---|---|
| 1–2 | Setup project, layout, trang Search cơ bản (DSL/KQL), ResultsTable, Export CSV |
| 3 | Trang AI Search, DSLViewer, xử lý Graceful Fallback |
| 4 | Không cần FE nhiều (tập trung fine-tune) — có thể làm trang Benchmark Report preview |
| 5 | Dashboard (3 chart), AI Summary panel, Query History, Audit Log |
| 6 | Dockerize, Swagger integration (hiển thị API docs link), Testing, polish UI cho Demo |

---

## XIII. Bắt đầu chạy dev

```bash
pnpm dev
# mở http://localhost:3000
```

Kết nối với backend: đảm bảo `REST API Gateway` đã chạy ở `NEXT_PUBLIC_API_GATEWAY_URL`, nếu chưa có backend có thể mock bằng [MSW](https://mswjs.io/) để phát triển FE độc lập trước.
