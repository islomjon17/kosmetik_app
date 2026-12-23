(function (window) {
  const API = (window.REMAGNIT_API_BASE || "") + "/api/v1";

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

  window.RemagnitAPI = {
    base: API,
    getHealth: function () {
      return fetch(API + "/health/").then(parse);
    },
    listScans: function () {
      return fetch(API + "/scans/").then(parse);
    },
    createScan: function (formData) {
      return fetch(API + "/scans/", { method: "POST", body: formData }).then(parse);
    },
    getScan: function (id) {
      return fetch(API + "/scans/" + id + "/").then(parse);
    },
    getStatus: function (id) {
      return fetch(API + "/scans/" + id + "/status/").then(parse);
    },
    retryScan: function (id) {
      return fetch(API + "/scans/" + id + "/retry/", { method: "POST" }).then(parse);
    },
  };
})(window);
