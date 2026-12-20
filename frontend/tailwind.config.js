/** @type {import('tailwindcss').Config} */
// Palette: "Pakistan green" — deep flag green surfaces, bright emerald as the primary accent
// (token name kashi kept for compatibility), sky blue for AI/links, saffron for review, pomegranate for objections.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        film: "#06160F", // page
        sheet: "#0B2418", // panels
        raised: "#113222",
        rule: "#1D4A33", // lines
        ink: { DEFAULT: "#E8F5EE", soft: "#A6C9B6", faint: "#6F9682" },
        cyan: { DEFAULT: "#8EC5FF", soft: "#12324A", line: "#B5D8FF" }, // lapis: links, LLM
        kashi: { DEFAULT: "#2FD08A", deep: "#1FA56B", soft: "#0E3A26" },
        red: { DEFAULT: "#F2545B", soft: "#3A1830" }, // pomegranate
        ochre: { DEFAULT: "#F5A524", soft: "#3A2C12" }, // saffron
        stamp: { DEFAULT: "#2FD08A", soft: "#0E3A26" },
        paper: { DEFAULT: "#F5F6F1", ink: "#1B2A3A" },
      },
      fontFamily: {
        sans: ['"Archivo Variable"', "system-ui", "sans-serif"],
        display: ['"Unbounded"', '"Archivo Variable"', "sans-serif"],
        urdu: ['"Noto Nastaliq Urdu"', "serif"],
      },
      fontSize: {
        xs: ["0.75rem", "1.1rem"],
        sm: ["0.8125rem", "1.25rem"],
        base: ["0.9375rem", "1.5rem"],
      },
    },
  },
  plugins: [],
};
