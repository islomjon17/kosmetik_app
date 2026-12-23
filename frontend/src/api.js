(function (window) {
  function apiBase() {
    const raw = window.API_BASE_URL || window.REMAGNIT_API_BASE || "http://127.0.0.1:8000";
    return String(raw).replace(/\/+$/, "");
  }

  const API = apiBase() + "/api/v1";
  let pending = 0;
  let slowTimer = null;

  function setSlow(on) {
    window.dispatchEvent(new CustomEvent("remagnit:slow", { detail: Boolean(on) }));
  }

  function beginRequest() {
    pending += 1;
    if (!slowTimer) {
      slowTimer = setTimeout(function () {
        if (pending > 0) setSlow(true);
      }, 8000);
    }
  }

  function endRequest() {
    pending = Math.max(0, pending - 1);
    if (pending === 0) {
      if (slowTimer) {
        clearTimeout(slowTimer);
        slowTimer = null;
      }
      setSlow(false);
    }
  }

  async function parse(res) {
    let data = null;
    try {
      data = await res.json();
    } catch (err) {
      data = null;
    }
    if (!res.ok) {
      const fallback = window.RemagnitI18n ? window.RemagnitI18n.t("genericError") : "Xatolik yuz berdi.";
      const message = (data && data.error && data.error.message) || fallback;
      const error = new Error(message);
      error.status = res.status;
      error.payload = data;
      throw error;
    }
    return data;
  }

  async function request(url, options) {
    beginRequest();
    try {
      const res = await fetch(url, options);
      return await parse(res);
    } finally {
      endRequest();
    }
  }

  window.RemagnitAPI = {
    base: API,
    apiBase: apiBase,
    getHealth: function () {
      return request(API + "/health/");
    },
    listScans: function () {
      return request(API + "/scans/");
    },
    createScan: function (formData) {
      return request(API + "/scans/", { method: "POST", body: formData });
    },
    getScan: function (id) {
      return request(API + "/scans/" + id + "/");
    },
    getStatus: function (id) {
      return request(API + "/scans/" + id + "/status/");
    },
    retryScan: function (id) {
      return request(API + "/scans/" + id + "/retry/", { method: "POST" });
    },
  };

  document.addEventListener("DOMContentLoaded", function () {
    const banner = document.getElementById("slow-status");
    if (!banner) return;
    window.addEventListener("remagnit:slow", function (event) {
      if (event.detail) {
        banner.textContent = window.RemagnitI18n
          ? window.RemagnitI18n.t("coldStart")
          : "Server uyg‘onmoqda. Birinchi so‘rov 30–60 soniya davom etishi mumkin.";
        banner.classList.remove("hidden");
      } else {
        banner.classList.add("hidden");
      }
    });
    window.addEventListener("remagnit:lang", function () {
      if (!banner.classList.contains("hidden") && window.RemagnitI18n) {
        banner.textContent = window.RemagnitI18n.t("coldStart");
      }
    });
  });
})(window);
