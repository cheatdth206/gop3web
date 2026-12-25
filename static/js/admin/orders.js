/* /admin/orders: every service in one filtered, paginated list. */
(function () {
  "use strict";

  const C = window.AdminCore;
  const form = document.getElementById("ordersFilters");
  const body = document.getElementById("ordersBody");
  if (!C || !form || !body) return;

  const summary = document.getElementById("ordersSummary");
  const pager = document.getElementById("ordersPager");
  const pageLabel = document.getElementById("ordersPageLabel");
  const clearBtn = document.getElementById("ordersClear");
  const FIELDS = ["q", "service", "status", "date_from", "date_to"];
  const DEFAULTS = { service: "all", status: "all" };
  const SERVICE_LABELS = {
    chungsuc: "Chung Sức LQ",
    hotlike: "Tăng Hot",
    locket: "Locket Gold",
    mxh: "Mạng Xã Hội",
    premium: "Chợ Premium",
    digital_stock: "Kho tài khoản",
  };
  const esc = C.escapeHtml;
  let page = 1;
  let orders = [];
  let seq = 0;
  let timer = null;

  function activeFilters() {
    const out = {};
    FIELDS.forEach((name) => {
      const value = String(form.elements[name].value || "").trim();
      if (value && value !== DEFAULTS[name]) out[name] = value;
    });
    return out;
  }

  // The filters live in the address bar, so a filtered list survives a reload and can be shared.
  function readUrl() {
    const params = new URLSearchParams(location.search);
    FIELDS.forEach((name) => {
      const el = form.elements[name];
      el.value = params.get(name) || DEFAULTS[name] || "";
      if (el.tagName === "SELECT" && el.selectedIndex < 0) el.value = DEFAULTS[name];
    });
    page = Math.max(1, Number.parseInt(params.get("page"), 10) || 1);
  }

  function writeUrl() {
    const params = new URLSearchParams(activeFilters());
    if (page > 1) params.set("page", String(page));
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? `?${query}` : ""));
  }

  function messageRow(text) {
    body.innerHTML = `<tr><td colspan="8" class="text-center text-muted">${esc(text)}</td></tr>`;
  }

  function rowHtml(order, index) {
    const service = SERVICE_LABELS[order.service_type] || order.service_type || "Dịch vụ";
    const target = order.target || order.link || order.username || order.uid || order.code || "";
    return `
      <tr data-order-id="${esc(order.order_id)}">
        <td data-label="Mã đơn">${C.orderIdCellHtml(order.order_id, order)}</td>
        <td data-label="Dịch vụ"><strong>${esc(service)}</strong><br><small>${esc(order.package_name || "")}</small></td>
        <td data-label="Khách">${C.zaloCellHtml(order.zalo)}</td>
        <td data-label="Mục tiêu"><span class="orders-target" title="${esc(target)}">${esc(target || "—")}</span></td>
        <td data-label="Số tiền" class="orders-nowrap">${C.orderAmountCellHtml(order)}</td>
        <td data-label="Trạng thái">${C.statusBadgeHtml(order.status)}</td>
        <td data-label="Tạo lúc" class="orders-nowrap">${esc(C.formatTimeVN(order.created_at_ms ?? order.created_at))}</td>
        <td data-label="Thao tác"><button type="button" class="btn-admin-action" data-order-open="${index}" aria-label="Chi tiết đơn ${esc(order.order_id)}">Chi tiết</button></td>
      </tr>`;
  }

  async function load() {
    const mine = ++seq;
    const filters = activeFilters();
    clearBtn.hidden = !Object.keys(filters).length;
    writeUrl();
    summary.textContent = "Đang tải đơn hàng...";
    body.setAttribute("aria-busy", "true");
    try {
      const params = new URLSearchParams({ ...filters, page: String(page), per_page: "25" });
      const data = await C.adminFetch(`/api/admin/orders?${params}`);
      if (mine !== seq) return;
      const paging = data.paging;
      orders = data.orders || [];
      page = paging.page;
      writeUrl();
      if (orders.length) body.innerHTML = orders.map(rowHtml).join("");
      else messageRow(clearBtn.hidden ? "Chưa có đơn hàng nào." : "Không có đơn nào khớp bộ lọc.");
      const first = (page - 1) * paging.per_page + 1;
      summary.textContent = orders.length
        ? `Đơn ${first} đến ${first + orders.length - 1} trong ${paging.total} đơn. Tổng giá trị ${C.formatVND(paging.total_amount)}, gồm cả đơn chưa thanh toán nếu không lọc trạng thái.`
        : "0 đơn.";
      pager.hidden = paging.pages < 2;
      pageLabel.textContent = `Trang ${page} / ${paging.pages}`;
      pager.querySelector('[data-page="prev"]').disabled = page <= 1;
      pager.querySelector('[data-page="next"]').disabled = page >= paging.pages;
    } catch (err) {
      if (mine !== seq || (err && err.isAuthRedirect)) return;
      orders = [];
      pager.hidden = true;
      summary.textContent = "Chưa tải được đơn hàng.";
      messageRow(`Không tải được danh sách đơn: ${(err && err.message) || "lỗi kết nối"}. Bấm Tải lại để thử lại.`);
    } finally {
      if (mine === seq) body.removeAttribute("aria-busy");
    }
  }

  function reloadFromFirstPage() {
    page = 1;
    load();
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    clearTimeout(timer);
    reloadFromFirstPage();
  });
  form.addEventListener("input", (e) => {
    if (e.target.name !== "q") return;
    clearTimeout(timer);
    timer = setTimeout(reloadFromFirstPage, 350);
  });
  form.addEventListener("change", (e) => {
    if (e.target.name !== "q") reloadFromFirstPage();
  });
  clearBtn.addEventListener("click", () => {
    FIELDS.forEach((name) => {
      form.elements[name].value = DEFAULTS[name] || "";
    });
    form.elements.q.focus();
    reloadFromFirstPage();
  });
  pager.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-page]");
    if (!btn) return;
    page += btn.dataset.page === "next" ? 1 : -1;
    load();
    document.getElementById("panel-orders").scrollIntoView({ block: "start" });
  });
  body.addEventListener("click", (e) => {
    const cart = e.target.closest("[data-filter-cart]");
    if (cart) {
      form.elements.q.value = cart.dataset.filterCart;
      reloadFromFirstPage();
      return;
    }
    const btn = e.target.closest("[data-order-open]");
    if (btn) C.openOrderDetailModal(orders[Number(btn.dataset.orderOpen)]);
  });
  document.getElementById("ordersReload").addEventListener("click", load);
  window.addEventListener("admin:data-refresh", load);

  readUrl();
  load();
})();
