/**
 * Phong cách Apple — xem docs/apple.DESIGN.md.
 *
 * Đổi ở TẦNG TOKEN thay vì sửa từng component: hai dải `teal` và `slate` mà
 * ~20 file đang dùng được ánh xạ lại sang xanh Apple và dải trung tính của
 * Apple. Bố cục giữ nguyên, chỉ "da" đổi. Tên lớp `teal-*` nay nghĩa là "màu
 * nhấn", `slate-*` nghĩa là "trung tính".
 */
const APPLE_BLUE = {
  50:  "#F0F7FF",
  100: "#E3F0FF",
  200: "#BBDCFF",
  300: "#7FBDFF",
  400: "#2997FF",   // accent
  500: "#0A7CF0",
  600: "#0071E3",   // primary
  700: "#0066CC",   // accent-1 — chữ/link trên nền trắng
  800: "#00529F",
  900: "#003E78",
  950: "#00284F",
};

const APPLE_NEUTRAL = {
  50:  "#FAFAFC",
  100: "#F5F5F7",   // surface
  200: "#E8E8ED",
  300: "#D2D2D7",   // hairline
  400: "#86868B",   // faint
  500: "#6E6E73",   // muted
  600: "#515154",
  700: "#333336",   // neutral-1
  800: "#1D1D1F",   // body
  900: "#1D1D1F",
  950: "#000000",   // ink
};

/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ["class"],
  content: ["./src/**/*.{js,jsx}", "./components/**/*.{js,jsx}", "./app/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        // SF Pro không được phép nhúng qua web; máy Apple dùng sẵn qua
        // -apple-system, máy khác rơi về Inter (đã tải) — gần SF nhất.
        sans: ["-apple-system", "BlinkMacSystemFont", "'SF Pro Text'", "'Inter'",
               "'Helvetica Neue'", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["-apple-system", "BlinkMacSystemFont", "'SF Pro Display'", "'Inter'",
                  "'Helvetica Neue'", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["'SF Mono'", "ui-monospace", "'JetBrains Mono'", "Menlo", "monospace"],
      },
      letterSpacing: {
        // Chữ to: kéo sát (-0.28px ở 56px); chữ thân 17px: -0.37px.
        "apple-tight": "-0.015em",
        "apple-body": "-0.022em",
      },
      colors: {
        teal: APPLE_BLUE,
        slate: APPLE_NEUTRAL,
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        card:       "hsl(var(--card))",
        muted:      "hsl(var(--muted))",
        border:     "hsl(var(--border))",
        primary:    "hsl(var(--primary))",
        secondary:  "hsl(var(--secondary))",
        accent:     "hsl(var(--accent))",
        sev: {
          critical: "hsl(var(--severity-critical))",
          high:     "hsl(var(--severity-high))",
          medium:   "hsl(var(--severity-medium))",
          low:      "hsl(var(--severity-low))",
          info:     "hsl(var(--severity-info))",
          unknown:  "hsl(var(--severity-unknown))",
        },
      },
      animation: {
        "fade-in":    "fade-in 0.4s ease-out both",
        "slide-up":   "slide-up 0.5s ease-out both",
        "pulse-glow": "pulse-glow 3s ease-in-out infinite",
        "pulse-dot":  "pulse-dot 2s ease-in-out infinite",
        "nav-progress": "nav-progress 1s ease-in-out infinite",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to:   { opacity: "1", transform: "translateY(0)" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(16px)" },
          to:   { opacity: "1", transform: "translateY(0)" },
        },
        "pulse-glow": {
          "0%, 100%": { boxShadow: "0 0 8px rgba(0, 113, 227, 0.2)" },
          "50%":      { boxShadow: "0 0 20px rgba(0, 113, 227, 0.35)" },
        },
        "nav-progress": {
          from: { transform: "translateX(-100%)" },
          to:   { transform: "translateX(300%)" },
        },
        "pulse-dot": {
          "0%, 100%": { opacity: "1" },
          "50%":      { opacity: "0.4" },
        },
      },
    },
  },
  plugins: [],
};
