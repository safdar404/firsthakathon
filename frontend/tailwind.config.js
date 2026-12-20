/** @type {import('tailwindcss').Config} */
// Palette: "lapis night" — the deep blue of Multani kashi tilework at dusk,
// kashi turquoise as the primary accent, saffron for review, pomegranate for objections.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        film: "#0B1530", // page
        sheet: "#111E44", // panels
        raised: "#182A5C",
        rule: "#26386F", // lines
        ink: { DEFAULT: "#EAF0FF", soft: "#A3B3DA", faint: "#6E80AC" },
        cyan: { DEFAULT: "#7D97FF", soft: "#1B2B68", line: "#9DB0FF" }, // lapis: links, LLM
        kashi: { DEFAULT: "#2EC4B6", deep: "#159A8E", soft: "#0E3940" },
        red: { DEFAULT: "#F2545B", soft: "#3A1830" }, // pomegranate
        ochre: { DEFAULT: "#F5A524", soft: "#3A2C12" }, // saffron
        stamp: { DEFAULT: "#2EC4B6", soft: "#0E3940" },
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
