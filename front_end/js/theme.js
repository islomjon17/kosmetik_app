(function (window) {
  function current() {
    return document.documentElement.classList.contains("dark") ? "dark" : "light";
  }

  function apply(theme) {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("remagnit-theme", theme);
    const button = document.getElementById("theme-toggle");
    if (!button || !window.RemagnitI18n) return;
    button.textContent = theme === "dark" ? window.RemagnitI18n.t("light") : window.RemagnitI18n.t("dark");
    button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
  }

  function init() {
    const saved = localStorage.getItem("remagnit-theme");
    const theme = saved === "dark" || saved === "light"
      ? saved
      : (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    apply(theme);
    const button = document.getElementById("theme-toggle");
    if (button) {
      button.addEventListener("click", function () {
        apply(current() === "dark" ? "light" : "dark");
      });
    }
    window.addEventListener("remagnit:lang", function () {
      apply(current());
    });
  }

  window.RemagnitTheme = { apply: apply, current: current };
  document.addEventListener("DOMContentLoaded", init);
})(window);
