/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ["class"],
  content: ["./src/**/*.{js,jsx}", "./components/**/*.{js,jsx}", "./app/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["'Inter'", "ui-sans-serif", "system-ui", "-apple-system", "sans-serif"],
        mono: ["'JetBrains Mono'", "'IBM Plex Mono'", "ui-monospace", "monospace"],
      },
      colors: {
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
          "0%, 100%": { boxShadow: "0 0 8px hsla(174, 96%, 45%, 0.2)" },
          "50%":      { boxShadow: "0 0 20px hsla(174, 96%, 45%, 0.35)" },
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
