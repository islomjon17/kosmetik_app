(function () {
  const dropZone = document.getElementById("drop-zone");
  const imageInput = document.getElementById("image-input");
  const preview = document.getElementById("preview");
  const queryText = document.getElementById("query-text");
  const submitBtn = document.getElementById("submit-btn");
  const formError = document.getElementById("form-error");
  const historyEl = document.getElementById("history");
  const t = function (key) { return window.RemagnitI18n.t(key); };
  let selectedFile = null;
  let lastErrorKey = "";

  function showError(message, key) {
    lastErrorKey = key || "";
    formError.textContent = message;
    formError.classList.remove("hidden");
  }

  function clearError() {
    lastErrorKey = "";
    formError.textContent = "";
    formError.classList.add("hidden");
  }

  function setFile(file) {
    selectedFile = file;
    if (!file) {
      preview.classList.add("hidden");
      preview.removeAttribute("src");
      return;
    }
    preview.src = URL.createObjectURL(file);
    preview.classList.remove("hidden");
  }

  function validate() {
    const text = (queryText.value || "").trim();
    if (!selectedFile && !text) {
      return { key: "needInput", message: t("needInput") };
    }
    if (text && (text.length < 2 || text.length > 300)) {
      return { key: "nameLength", message: t("nameLength") };
    }
    if (selectedFile) {
      const allowed = ["image/jpeg", "image/png", "image/webp"];
      if (!allowed.includes(selectedFile.type)) {
        return { key: "badType", message: t("badType") };
      }
      if (selectedFile.size > 8 * 1024 * 1024) {
        return { key: "tooBig", message: t("tooBig") };
      }
    }
    return null;
  }

  imageInput.addEventListener("change", function () {
    setFile(imageInput.files && imageInput.files[0] ? imageInput.files[0] : null);
  });

  ["dragenter", "dragover"].forEach(function (evt) {
    dropZone.addEventListener(evt, function (e) {
      e.preventDefault();
      dropZone.classList.add("border-brand");
    });
  });
  ["dragleave", "drop"].forEach(function (evt) {
    dropZone.addEventListener(evt, function (e) {
      e.preventDefault();
      dropZone.classList.remove("border-brand");
    });
  });
  dropZone.addEventListener("drop", function (e) {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) setFile(file);
  });

  submitBtn.addEventListener("click", async function () {
    clearError();
    const problem = validate();
    if (problem) {
      showError(problem.message, problem.key);
      return;
    }
    submitBtn.disabled = true;
    try {
      const fd = new FormData();
      if (selectedFile) fd.append("image", selectedFile);
      const text = (queryText.value || "").trim();
      if (text) fd.append("query_text", text);
      const data = await window.RemagnitAPI.createScan(fd);
      window.location.href = "/scans/" + data.id + "/";
    } catch (err) {
      showError(err.message || t("network"), err.message ? "" : "network");
      submitBtn.disabled = false;
    }
  });

  function statusBadge(status) {
    const map = {
      completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
      partial: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
      failed: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
      pending: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      identifying: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      fetching_data: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      analyzing: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
    };
    return map[status] || "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200";
  }

  async function loadHistory() {
    historyEl.textContent = "";
    try {
      const data = await window.RemagnitAPI.listScans();
      const results = data.results || [];
      if (!results.length) {
        const empty = document.createElement("p");
        empty.className = "text-sm text-stone-500 dark:text-stone-400";
        empty.textContent = t("emptyHistory");
        historyEl.appendChild(empty);
        return;
      }
      results.forEach(function (item) {
        const a = document.createElement("a");
        a.href = "/scans/" + item.id + "/";
        a.className = "flex items-center justify-between rounded-3xl border border-stone-200 bg-white/90 p-4 shadow-sm hover:border-brand dark:border-night-line dark:bg-night-card";
        const left = document.createElement("div");
        const title = document.createElement("div");
        title.className = "font-medium text-stone-900 dark:text-stone-100";
        title.textContent = item.product_title || item.query_text || t("imageScan");
        const meta = document.createElement("div");
        meta.className = "text-xs text-stone-500 dark:text-stone-400";
        meta.textContent = item.created_at || "";
        left.appendChild(title);
        left.appendChild(meta);
        const badge = document.createElement("span");
        badge.className = "inline-flex rounded-full px-2.5 py-1 text-xs font-medium " + statusBadge(item.status);
        badge.textContent = window.RemagnitI18n.statusLabel(item.status);
        a.appendChild(left);
        a.appendChild(badge);
        historyEl.appendChild(a);
      });
    } catch (err) {
      const p = document.createElement("p");
      p.className = "text-sm text-rose-700 dark:text-rose-300";
      p.textContent = t("historyFail");
      historyEl.appendChild(p);
    }
  }

  window.addEventListener("remagnit:lang", function () {
    if (lastErrorKey) showError(t(lastErrorKey), lastErrorKey);
    loadHistory();
  });

  loadHistory();
})();
