module.exports = {
  darkMode: "class",
  content: ["./*.html", "./js/**/*.js"],
  theme: {
    extend: {
      colors: {
        brand: { DEFAULT: "#9f1239", dark: "#881337", light: "#ffe4e6" },
        night: { DEFAULT: "#140e14", card: "#211820", line: "#3a2c36" },
        paper: "#f7f1ea",
      },
      fontFamily: {
        display: ["Georgia", "Times New Roman", "serif"],
      },
    },
  },
  plugins: [],
};
