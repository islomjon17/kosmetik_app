(function () {
  const root = document.getElementById("scan-root");
  const pathMatch = window.location.pathname.match(/\/scans\/([0-9a-fA-F-]{36})/);
  const queryId = new URLSearchParams(window.location.search).get("id");
  const scanId = root.getAttribute("data-scan-id") || (pathMatch && pathMatch[1]) || queryId;
  const progressEl = document.getElementById("progress");
  const identEl = document.getElementById("identification");
  const ingredientsEl = document.getElementById("ingredients");
  const reviewsEl = document.getElementById("reviews");
  const pricingEl = document.getElementById("pricing");
  const errorEl = document.getElementById("scan-error");
  const t = function (key) { return window.RemagnitI18n.t(key); };
  const started = Date.now();
  let timer = null;
  let lastScan = null;
  let lastStatus = null;
  let lastError = "";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function safeUrl(url) {
    return typeof url === "string" && (url.startsWith("http://") || url.startsWith("https://") || url.startsWith("/"));
  }

  function link(url, label) {
    if (!safeUrl(url) || url.startsWith("/")) {
      if (url && url.startsWith("/media/")) {
        const a = document.createElement("a");
        a.href = url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.className = "text-brand underline-offset-2 hover:underline";
        a.textContent = label || url;
        return a;
      }
      return el("span", "", label || "");
    }
    const a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "text-brand underline-offset-2 hover:underline";
    a.textContent = label || url;
    return a;
  }

  function badge(status) {
    const map = {
      found: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
      identified: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
      completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
      partial: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
      ambiguous: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
      not_found: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      skipped: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      pending: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      running: "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200",
      failed: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
      not_identified: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
      out_of_scope: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
    };
    return el(
      "span",
      "inline-flex rounded-full px-2.5 py-1 text-xs font-medium " + (map[status] || "bg-stone-200 text-stone-700 dark:bg-stone-800 dark:text-stone-200"),
      window.RemagnitI18n.statusLabel(status)
    );
  }

  function card() {
    return el("div", "rounded-[1.75rem] border border-stone-200 bg-white/90 p-5 shadow-sm dark:border-night-line dark:bg-night-card");
  }

  function emptyCard(message) {
    return el("div", "rounded-2xl border border-dashed border-stone-300 bg-paper p-4 text-stone-600 dark:border-night-line dark:bg-night dark:text-stone-300", message || t("notFound"));
  }

  function progressWidth(progress) {
    if (progress >= 100) return "w-full";
    if (progress >= 75) return "w-3/4";
    if (progress >= 50) return "w-2/4";
    if (progress >= 25) return "w-1/4";
    return "w-0";
  }

  function renderProgress(status) {
    lastStatus = status;
    progressEl.textContent = "";
    const box = card();
    box.appendChild(el("p", "mb-3 text-sm font-medium text-stone-700 dark:text-stone-200", status.message || t("working")));
    const track = el("div", "h-2 w-full overflow-hidden rounded-full bg-stone-200 dark:bg-stone-800");
    const bar = el("div", "h-2 rounded-full bg-brand " + progressWidth(status.progress || 0));
    track.appendChild(bar);
    box.appendChild(track);
    const mods = el("div", "mt-3 flex flex-wrap gap-2 text-xs text-stone-600 dark:text-stone-300");
    const modules = status.modules || {};
    const labels = { ingredients: t("ingredients"), reviews: t("reviews"), pricing: t("prices") };
    ["ingredients", "reviews", "pricing"].forEach(function (key) {
      mods.appendChild(el("span", "rounded-full bg-paper px-3 py-1 dark:bg-night", labels[key] + ": " + window.RemagnitI18n.statusLabel(modules[key] || "pending")));
    });
    box.appendChild(mods);
    progressEl.appendChild(box);

    ingredientsEl.textContent = "";
    reviewsEl.textContent = "";
    pricingEl.textContent = "";
    [ingredientsEl, reviewsEl, pricingEl].forEach(function (target) {
      const sk = card();
      sk.appendChild(el("div", "animate-pulse rounded bg-stone-200 h-4 w-1/3 mb-3 dark:bg-stone-700"));
      sk.appendChild(el("div", "animate-pulse rounded bg-stone-200 h-16 w-full dark:bg-stone-700"));
      target.appendChild(sk);
    });
  }

  function renderIdentification(scan) {
    identEl.textContent = "";
    const box = card();
    const ident = scan.identification || {};
    const head = el("div", "mb-3 flex items-center justify-between gap-2");
    head.appendChild(el("h2", "font-display text-2xl text-stone-900 dark:text-stone-50", t("product")));
    head.appendChild(badge(ident.status));
    box.appendChild(head);
    if (scan.cached) {
      box.appendChild(el("p", "mb-2 text-xs text-stone-500 dark:text-stone-400", t("cached")));
    }
    if (scan.image_url) {
      const img = document.createElement("img");
      img.src = scan.image_url.startsWith("/")
        ? ((window.RemagnitAPI && window.RemagnitAPI.apiBase && window.RemagnitAPI.apiBase()) || window.API_BASE_URL || window.REMAGNIT_API_BASE || "") + scan.image_url
        : scan.image_url;
      img.alt = t("uploaded");
      img.className = "mb-3 max-h-48 rounded-2xl border border-stone-200 dark:border-night-line";
      box.appendChild(img);
    }
    if (ident.status === "identified") {
      box.appendChild(el("p", "font-display text-2xl", [ident.brand, ident.name, ident.variant].filter(Boolean).join(" ")));
      box.appendChild(el("p", "mt-1 text-sm text-stone-600 dark:text-stone-300", t("category") + ": " + (ident.category || "unknown")));
    } else {
      box.appendChild(el("p", "text-stone-700 dark:text-stone-200", ident.message || t("notIdentified")));
    }
    if (ident.status === "ambiguous" && (ident.candidates || []).length) {
      const list = el("div", "mt-3 flex flex-col gap-2");
      ident.candidates.forEach(function (c) {
        const btn = el("button", "rounded-2xl border border-stone-300 bg-white px-4 py-2 text-left text-stone-700 hover:bg-paper dark:border-night-line dark:bg-night dark:text-stone-100 dark:hover:bg-night-card");
        btn.type = "button";
        btn.textContent = [c.brand, c.name, c.variant].filter(Boolean).join(" ");
        btn.addEventListener("click", async function () {
          const fd = new FormData();
          fd.append("query_text", [c.brand, c.name, c.variant].filter(Boolean).join(" "));
          try {
            const created = await window.RemagnitAPI.createScan(fd);
            window.location.href = "/scans/" + created.id + "/";
          } catch (err) {
            showError(err.message);
          }
        });
        list.appendChild(btn);
      });
      box.appendChild(list);
    }
    if (ident.status === "not_identified" || ident.status === "out_of_scope" || ident.status === "failed") {
      const back = document.createElement("a");
      back.href = "/";
      back.className = "mt-3 inline-flex items-center rounded-full bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark";
      back.textContent = t("another");
      box.appendChild(back);
    }
    identEl.appendChild(box);
  }

  function renderSources(sources) {
    const wrap = el("div", "mt-4");
    wrap.appendChild(el("h3", "mb-1 text-sm font-semibold text-stone-800 dark:text-stone-100", t("sources")));
    if (!sources || !sources.length) {
      wrap.appendChild(el("p", "text-sm text-stone-500 dark:text-stone-400", t("noSource")));
      return wrap;
    }
    const ul = el("ul", "space-y-1 text-sm");
    sources.forEach(function (src) {
      const li = document.createElement("li");
      li.appendChild(link(src.url, src.title || src.domain || src.url));
      ul.appendChild(li);
    });
    wrap.appendChild(ul);
    return wrap;
  }

  function renderIngredients(data) {
    ingredientsEl.textContent = "";
    const box = card();
    const head = el("div", "mb-3 flex items-center justify-between gap-2");
    head.appendChild(el("h2", "font-display text-2xl text-stone-900 dark:text-stone-50", t("ingredientsTitle")));
    head.appendChild(badge(data.status));
    box.appendChild(head);
    if (data.status === "not_found" || data.status === "skipped") {
      box.appendChild(emptyCard(data.message || t("ingredientsMissing")));
      ingredientsEl.appendChild(box);
      return;
    }
    if (data.status === "failed") {
      box.appendChild(el("div", "rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100", data.message || t("couldNotCheck")));
      box.appendChild(retryButton());
      ingredientsEl.appendChild(box);
      return;
    }
    if (data.message) {
      box.appendChild(el("p", "mb-3 rounded-2xl bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-100", data.message));
    }
    if (data.summary) box.appendChild(el("p", "mb-3 text-stone-700 dark:text-stone-200", data.summary));

    const tableWrap = el("div", "hidden md:block overflow-x-auto");
    const table = el("table", "min-w-full text-left text-sm");
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    [t("ingredient"), t("function"), t("benefits"), t("negative")].forEach(function (h) {
      hr.appendChild(el("th", "border-b border-stone-200 px-2 py-2 font-semibold dark:border-night-line", h));
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    const tbody = document.createElement("tbody");
    (data.items || []).forEach(function (item) {
      const tr = document.createElement("tr");
      [item.inci_name, item.function, item.benefits, item.possible_negative_effects].forEach(function (val) {
        tr.appendChild(el("td", "border-b border-stone-100 px-2 py-2 align-top dark:border-night-line", val || t("noInfo")));
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    tableWrap.appendChild(table);
    box.appendChild(tableWrap);

    const mobile = el("div", "space-y-3 md:hidden");
    (data.items || []).forEach(function (item) {
      const c = el("div", "rounded-2xl border border-stone-200 p-3 dark:border-night-line");
      c.appendChild(el("p", "font-semibold", item.inci_name));
      c.appendChild(el("p", "text-sm text-stone-700 dark:text-stone-300", t("function") + ": " + (item.function || t("noInfo"))));
      c.appendChild(el("p", "text-sm text-stone-700 dark:text-stone-300", t("benefits") + ": " + (item.benefits || t("noInfo"))));
      c.appendChild(el("p", "text-sm text-stone-700 dark:text-stone-300", t("negative") + ": " + (item.possible_negative_effects || t("noInfo"))));
      mobile.appendChild(c);
    });
    box.appendChild(mobile);
    box.appendChild(renderSources(data.sources));
    ingredientsEl.appendChild(box);
  }

  function reviewCard(item, positive) {
    const c = el("div", "rounded-2xl border border-stone-200 p-3 dark:border-night-line " + (positive ? "border-l-4 border-emerald-400" : "border-l-4 border-rose-400"));
    c.appendChild(el("p", "text-stone-800 dark:text-stone-100", "“" + item.text + "”"));
    c.appendChild(el("p", "mt-1 text-sm text-stone-600 dark:text-stone-300", "— " + (item.author_display || t("noAuthor"))));
    if (item.text_uz) {
      c.appendChild(el("p", "mt-1 text-sm text-stone-500 dark:text-stone-400", t("translation") + ": " + item.text_uz));
    }
    c.appendChild(link(item.source_url, item.source_name || t("source")));
    return c;
  }

  function renderReviews(data) {
    reviewsEl.textContent = "";
    const box = card();
    const head = el("div", "mb-3 flex items-center justify-between gap-2");
    head.appendChild(el("h2", "font-display text-2xl text-stone-900 dark:text-stone-50", t("reviewsTitle")));
    head.appendChild(badge(data.status));
    box.appendChild(head);
    if (data.status === "not_found" || data.status === "skipped") {
      box.appendChild(emptyCard(data.message || t("reviewsMissing")));
      reviewsEl.appendChild(box);
      return;
    }
    if (data.status === "failed") {
      box.appendChild(el("div", "rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100", data.message || t("couldNotCheck")));
      box.appendChild(retryButton());
      reviewsEl.appendChild(box);
      return;
    }
    const grid = el("div", "grid grid-cols-1 gap-4 md:grid-cols-2");
    const pos = el("div");
    pos.appendChild(el("h3", "mb-2 font-semibold", t("positive")));
    (data.positive || []).forEach(function (item) { pos.appendChild(reviewCard(item, true)); });
    if (!(data.positive || []).length) pos.appendChild(emptyCard(t("noPositive")));
    const neg = el("div");
    neg.appendChild(el("h3", "mb-2 font-semibold", t("negativeReviews")));
    (data.negative || []).forEach(function (item) { neg.appendChild(reviewCard(item, false)); });
    if (!(data.negative || []).length) neg.appendChild(emptyCard(t("noNegative")));
    grid.appendChild(pos);
    grid.appendChild(neg);
    box.appendChild(grid);
    if (data.message) box.appendChild(el("p", "mt-3 text-sm text-amber-800 dark:text-amber-200", data.message));
    if (data.summary) {
      const sum = el("div", "mt-3 rounded-2xl bg-paper p-3 dark:bg-night");
      sum.appendChild(el("h3", "mb-1 font-semibold", t("summary")));
      sum.appendChild(el("p", "text-stone-700 dark:text-stone-200", data.summary));
      box.appendChild(sum);
    }
    box.appendChild(renderSources(data.sources));
    reviewsEl.appendChild(box);
  }

  function formatPrice(value) {
    try {
      const locale = window.RemagnitI18n.lang === "ru" ? "ru-RU" : window.RemagnitI18n.lang === "en" ? "en-US" : "uz-UZ";
      return new Intl.NumberFormat(locale).format(value) + " " + t("currency");
    } catch (err) {
      return String(value) + " " + t("currency");
    }
  }

  function renderPricing(data, best) {
    pricingEl.textContent = "";
    const box = card();
    const head = el("div", "mb-3 flex items-center justify-between gap-2");
    head.appendChild(el("h2", "font-display text-2xl text-stone-900 dark:text-stone-50", t("pricingTitle")));
    head.appendChild(badge(data.status));
    box.appendChild(head);
    if (data.message) box.appendChild(el("p", "mb-3 text-sm text-stone-600 dark:text-stone-300", data.message));
    const grid = el("div", "grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4");
    (data.channels || []).forEach(function (ch) {
      if (ch.status === "found" && ch.offer) {
        const c = card();
        c.appendChild(el("p", "text-sm font-semibold text-stone-800 dark:text-stone-100", ch.channel_label));
        c.appendChild(el("p", "mt-2 text-xl font-semibold text-brand", formatPrice(ch.offer.price)));
        c.appendChild(el("p", "text-sm text-stone-600 dark:text-stone-300", ch.offer.seller_name));
        if (best && best.channel === ch.channel) {
          c.appendChild(el("span", "mt-2 inline-flex rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200", t("best")));
        }
        const a = link(ch.offer.url, t("openOffer"));
        a.className = "mt-2 inline-block text-brand underline-offset-2 hover:underline";
        c.appendChild(a);
        grid.appendChild(c);
      } else if (ch.status === "failed") {
        const c = el("div", "rounded-[1.75rem] border border-rose-200 bg-rose-50 p-4 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100");
        c.appendChild(el("p", "font-semibold", ch.channel_label));
        c.appendChild(el("p", "mt-1 text-sm", t("couldNotCheck")));
        c.appendChild(el("p", "mt-1 text-sm", ch.message || ""));
        grid.appendChild(c);
      } else {
        const c = emptyCard("");
        c.textContent = "";
        c.appendChild(el("p", "font-semibold", ch.channel_label));
        c.appendChild(el("p", "mt-1", t("notFound")));
        c.appendChild(el("p", "mt-1 text-sm", ch.message || ""));
        grid.appendChild(c);
      }
    });
    box.appendChild(grid);
    if (data.status === "failed") box.appendChild(retryButton());
    pricingEl.appendChild(box);
  }

  function retryButton() {
    const btn = el("button", "mt-3 inline-flex items-center rounded-full bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark", t("retry"));
    btn.type = "button";
    btn.addEventListener("click", async function () {
      try {
        await window.RemagnitAPI.retryScan(scanId);
        window.location.reload();
      } catch (err) {
        showError(err.message);
      }
    });
    return btn;
  }

  function showError(message) {
    lastError = message;
    errorEl.classList.remove("hidden");
    errorEl.textContent = "";
    errorEl.appendChild(el("div", "rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100", message));
  }

  function renderResult(scan) {
    lastScan = scan;
    lastStatus = null;
    progressEl.textContent = "";
    renderIdentification(scan);
    renderIngredients(scan.ingredients || {});
    renderReviews(scan.reviews || {});
    renderPricing(scan.pricing || {}, (scan.pricing || {}).best_overall);
    if (scan.status === "failed" || scan.status === "partial") {
      const actions = card();
      actions.appendChild(retryButton());
      progressEl.appendChild(actions);
    }
    if (scan.error && scan.error.message) {
      showError(scan.error.message);
    }
  }

  async function poll() {
    if (!scanId) {
      showError(t("noScanId"));
      return;
    }
    if (Date.now() - started > 180000) {
      progressEl.textContent = "";
      const box = card();
      box.appendChild(el("p", "text-stone-700 dark:text-stone-200", t("tooLong")));
      const btn = el("button", "mt-3 rounded-full border border-stone-300 bg-white px-4 py-2 text-stone-700 hover:bg-paper dark:border-night-line dark:bg-night dark:text-stone-100", t("recheck"));
      btn.type = "button";
      btn.addEventListener("click", function () { window.location.reload(); });
      box.appendChild(btn);
      progressEl.appendChild(box);
      return;
    }
    try {
      const status = await window.RemagnitAPI.getStatus(scanId);
      if (!status.is_terminal) {
        renderProgress(status);
        timer = setTimeout(poll, 2000);
        return;
      }
      const scan = await window.RemagnitAPI.getScan(scanId);
      renderResult(scan);
    } catch (err) {
      showError(err.message || t("network"));
    }
  }

  window.addEventListener("remagnit:lang", function () {
    if (lastScan) {
      errorEl.classList.add("hidden");
      renderResult(lastScan);
      return;
    }
    if (lastStatus) {
      renderProgress(lastStatus);
      return;
    }
    if (lastError) showError(lastError);
  });

  poll();
})();
