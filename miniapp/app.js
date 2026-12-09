(function () {
  "use strict";
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const homeView = document.getElementById("home-view");
  const productsView = document.getElementById("products-view");
  const productList = document.getElementById("product-list");
  const categoryChips = document.getElementById("category-chips");
  const toast = document.getElementById("toast");
  let catalog = [];
  let selectedCategory = "";
  let toastTimer;
  let backHandlerBound = false;

  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#061711"); tg.setBackgroundColor("#061711"); } catch (_) {}
    if (tg.initDataUnsafe && tg.initDataUnsafe.user) {
      const firstName = tg.initDataUnsafe.user.first_name;
      if (firstName) document.title = "سوق ID · " + firstName;
    }
  }

  function notify(message) {
    toast.textContent = message;
    toast.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove("is-visible"); }, 2700);
  }

  function setNavigation(active) {
    document.querySelectorAll(".nav-item").forEach(function (item) {
      item.classList.toggle("is-active", item.dataset.nav === active);
    });
  }

  function showHome() {
    homeView.hidden = false;
    productsView.hidden = true;
    setNavigation("home");
    if (tg && tg.BackButton) tg.BackButton.hide();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function showProducts(category) {
    selectedCategory = category || "";
    homeView.hidden = true;
    productsView.hidden = false;
    setNavigation("products");
    renderProducts();
    if (tg && tg.BackButton) {
      tg.BackButton.show();
      if (!backHandlerBound) {
        tg.BackButton.onClick(showHome);
        backHandlerBound = true;
      }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (!catalog.length) loadCatalog();
  }

  async function loadCatalog() {
    productList.innerHTML = '<div class="empty-state">جارٍ تحميل المنتجات…</div>';
    try {
      const response = await fetch("/api/catalog", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok || !Array.isArray(data.categories)) throw new Error("catalog");
      catalog = data.categories;
      renderProducts();
    } catch (_) {
      productList.innerHTML = '<div class="empty-state">تعذر تحميل المنتجات الآن. حدّث الصفحة بعد قليل.</div>';
    }
  }

  function renderProducts() {
    const visibleCategories = catalog;
    const current = visibleCategories.find(function (item) { return item.id === selectedCategory; });
    const categoriesForChips = visibleCategories.filter(function (item) { return item.items.length > 0 || item.id === selectedCategory; });
    categoryChips.replaceChildren();
    const allChip = document.createElement("button");
    allChip.className = "category-chip" + (selectedCategory === "" ? " is-selected" : "");
    allChip.type = "button";
    allChip.textContent = "الكل";
    allChip.addEventListener("click", function () { selectedCategory = ""; renderProducts(); });
    categoryChips.appendChild(allChip);
    categoriesForChips.forEach(function (item) {
      const chip = document.createElement("button");
      chip.className = "category-chip" + (selectedCategory === item.id ? " is-selected" : "");
      chip.type = "button";
      chip.textContent = item.name;
      chip.addEventListener("click", function () { selectedCategory = item.id; renderProducts(); });
      categoryChips.appendChild(chip);
    });

    const groups = selectedCategory ? (current ? [current] : []) : visibleCategories;
    const products = groups.reduce(function (all, group) { return all.concat(group.items || []); }, []);
    productList.replaceChildren();
    if (!products.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = catalog.length ? "لا توجد منتجات في هذا القسم حاليًا." : "جارٍ تحميل المنتجات…";
      productList.appendChild(empty);
      return;
    }
    products.forEach(function (item) {
      const row = document.createElement("article");
      row.className = "product-card" + (item.available ? "" : " is-unavailable");
      const icon = document.createElement("span");
      icon.className = "product-symbol";
      icon.textContent = selectedCategory === "api_keys" ? "🔑" : "✨";
      const info = document.createElement("div");
      info.className = "product-info";
      const name = document.createElement("strong");
      name.textContent = item.name || "منتج رقمي";
      const stock = document.createElement("small");
      stock.textContent = item.available ? ("متوفر · المخزون " + item.stock) : "غير متوفر حاليًا";
      info.append(name, stock);
      const price = document.createElement("span");
      price.className = "product-price";
      price.textContent = item.price_sar ? (item.price_sar + " ر.س") : "السعر عند الطلب";
      const open = document.createElement("button");
      open.className = "product-open";
      open.type = "button";
      open.textContent = "التفاصيل";
      open.addEventListener("click", function () { sendAction("item:" + item.id); });
      row.append(icon, info, price, open);
      productList.appendChild(row);
    });
  }

  async function sendAction(action) {
    if (!tg || !tg.initData) {
      notify("افتح الواجهة من زر المتجر داخل بوت تيليجرام.");
      return;
    }
    try {
      const response = await fetch("/api/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ init_data: tg.initData, action: action })
      });
      const data = await response.json();
      if (!response.ok) {
        if (data.error === "access_required") {
          notify("أكمل متطلبات الدخول التي يرسلها لك البوت.");
          setTimeout(function () { if (tg) tg.close(); }, 1100);
          return;
        }
        throw new Error("action");
      }
      if (tg.HapticFeedback) tg.HapticFeedback.impactOccurred("light");
      setTimeout(function () { tg.close(); }, 180);
    } catch (_) {
      notify("تعذر تنفيذ الطلب. حاول مرة أخرى.");
    }
  }

  async function loadProfile() {
    if (!tg || !tg.initData) {
      document.getElementById("wallet-balance").textContent = "من البوت";
      document.getElementById("orders-count").textContent = "افتح تيليجرام";
      return;
    }
    try {
      const response = await fetch("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ init_data: tg.initData })
      });
      const data = await response.json();
      if (!response.ok || !data.approved) {
        document.getElementById("wallet-balance").textContent = "— ر.س";
        document.getElementById("orders-count").textContent = "أهلًا بك";
        return;
      }
      document.getElementById("wallet-balance").textContent = data.balance_sar + " ر.س";
      document.getElementById("orders-count").textContent = data.paid_orders + " طلب";
    } catch (_) {
      document.getElementById("wallet-balance").textContent = "— ر.س";
    }
  }

  document.querySelectorAll('[data-view="products"]').forEach(function (button) {
    button.addEventListener("click", function () { showProducts(button.dataset.category || ""); });
  });
  document.querySelectorAll("[data-action]").forEach(function (button) {
    button.addEventListener("click", function () { sendAction(button.dataset.action); });
  });
  document.querySelectorAll("[data-nav]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (button.dataset.nav === "home") showHome();
      else showProducts("");
    });
  });
  document.getElementById("shop-now").addEventListener("click", function () { showProducts(""); });
  document.getElementById("back-home").addEventListener("click", showHome);
  document.getElementById("refresh-catalog").addEventListener("click", loadCatalog);
  loadProfile();
  loadCatalog();
}());
