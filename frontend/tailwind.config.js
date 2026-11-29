// Design tokens from the UI mock-ups (design/*.dc.html): dark ink header, indigo primary,
// orange for warnings, blue for verified/reviewed. No red/green pass-fail colours for scores.
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "#101828", 800: "#1D2939", 700: "#344054", 600: "#475467", 500: "#667085", 400: "#98A2B3" },
        line: { DEFAULT: "#E4E7EC", strong: "#D0D5DD", soft: "#EAECF0", faint: "#F2F4F7" },
        canvas: "#F5F6F8",
        brand: { DEFAULT: "#3538CD", dark: "#2D31A6", ring: "#6172F3", light: "#A4ACF4", 50: "#EEF0FF", 25: "#F7F8FF" },
        warn: { DEFAULT: "#B93815", bg: "#FEECE3", line: "#F9DBCB", soft: "#FFF8F4" },
        info: { DEFAULT: "#1849A9", bg: "#DBE8FE" },
        teal: { DEFAULT: "#0B5F55", bg: "#DDF5F1" },
        mark: "#FDE68A",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        display: ["'Space Grotesk'", "Inter", "sans-serif"],
      },
    },
  },
  plugins: [],
};
