// ადმინი: შეკვეთები (სია + რუკა), თანხის დაბრუნების მოთხოვნები და მომხმარებლები

const STATUS_COLORS = {
  awaiting_payment: "#94a3b8",
  new: "#2563eb",
  confirmed: "#7c3aed",
  delivering: "#f59e0b",
  delivered: "#16a34a",
  cancelled: "#9ca3af",
};
const ADMIN_STATUS_CHOICES = ["new", "confirmed", "delivering", "delivered", "cancelled"];

let adminOrders = [];
let statusFilter = "all";
let orderSearchTerm = "";
let selectedOrderId = null;

let ordersMap = null;
let markerLayer = null;
let lastMapBoundsKey = "";
const markersByOrderId = new Map();

async function loadAdminOrders() {
  try {
    adminOrders = (await api("/api/admin/orders")).orders;
  } catch (error) {
    $("orderList").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
    return;
  }
  renderOrdersTab();
}

// ---------- ფილტრი და სტატისტიკა ----------

function matchesOrderSearch(order) {
  if (!orderSearchTerm) return true;
  const account = order.account || {};
  const text = [order.number, order.customer.name, order.customer.phone, account.email, account.phone,
    formatAddressLine(order.address), order.address.details].join(" ").toLowerCase();
  return text.includes(orderSearchTerm);
}

function renderStats() {
  const count = (status) => adminOrders.filter((order) => order.status === status).length;
  const revenue = adminOrders
    .filter((order) => ["paid", "partially_refunded"].includes(order.payment_status))
    .reduce((sum, order) => sum + order.total_minor - order.refunded_minor, 0);
  const stats = [
    ["სულ შეკვეთა", adminOrders.length],
    ["ახალი", count("new")],
    ["გზაშია", count("delivering")],
    ["შემოსავალი (გადახდილი)", formatPrice(revenue)],
  ];
  $("stats").innerHTML = stats.map(([label, value]) => `<div class="stat"><span>${label}</span><b>${value}</b></div>`).join("");
  $("ordersTabCount").textContent = count("new") || "";
}

function renderStatusFilters() {
  const filters = [["all", "ყველა", adminOrders.length]].concat(
    Object.entries(ORDER_STATUS_LABELS).map(([status, label]) => [
      status, label, adminOrders.filter((order) => order.status === status).length,
    ])
  );
  const nav = $("statusFilters");
  nav.innerHTML = "";
  filters.forEach(([status, label, total]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${label} (${total})`;
    button.setAttribute("aria-pressed", status === statusFilter);
    button.onclick = () => {
      statusFilter = status;
      renderOrdersTab();
    };
    nav.appendChild(button);
  });
}

// ---------- შეკვეთის ბარათი ----------

function adminOrderCardHtml(order) {
  const address = order.address;
  const account = order.account || {};
  const statusControl = order.status === "cancelled"
    ? statusBadgeHtml(order.status)
    : order.status === "awaiting_payment"
      ? `${statusBadgeHtml(order.status)} <button type="button" class="small-button danger" data-action="cancel">გაუქმება</button>`
      : `<select class="status-select" aria-label="სტატუსი">${ADMIN_STATUS_CHOICES
          .map((s) => `<option value="${s}" ${s === order.status ? "selected" : ""}>${ORDER_STATUS_LABELS[s]}</option>`)
          .join("")}</select>`;
  const items = order.items.map((item) => `
    <li><span>${item.quantity} × ${escapeHtml(item.name)}
      ${item.promotion_title ? `<small class="discount">🎁 ${escapeHtml(item.promotion_title)}</small>` : ""}
      ${item.refunded_quantity ? `<small class="muted">(${item.refunded_quantity} დაბრუნდა)</small>` : ""}</span>
      <span>${formatPrice(item.total_minor)}</span></li>`).join("");
  const openRefunds = order.refund_requests.filter((r) => r.status === "requested").length;

  return `
    <article class="order-card status-${order.status} ${order.id === selectedOrderId ? "selected" : ""}" data-id="${order.id}">
      <header class="order-card-header">
        <div>
          <strong>#${order.number}</strong>
          <time class="muted">${formatDateTime(order.created_at)}</time>
        </div>
        <div class="status-control">${statusControl}</div>
      </header>

      <div class="order-customer">
        <b>👤 ${escapeHtml(order.customer.name)}</b>
        <a href="tel:${escapeHtml(order.customer.phone)}">📞 ${escapeHtml(formatPhone(order.customer.phone))}</a>
        <span class="muted small">ანგარიში #${account.id || "?"}: ${escapeHtml(account.email || formatPhone(account.phone) || "")}</span>
      </div>

      <div class="order-address">
        <div>📍 <b>${escapeHtml(formatAddressLine(address))}</b></div>
        ${address.details ? `<div>📝 ${escapeHtml(address.details)}</div>` : ""}
        ${address.door_code ? `<div>🔑 კარის კოდი: <b>${escapeHtml(address.door_code)}</b></div>` : ""}
        ${hasCoordinates(address) ? "" : '<div class="muted small">რუკაზე წერტილი არ არის მითითებული.</div>'}
      </div>

      <div class="payment-line">
        <span>${PAYMENT_METHOD_LABELS[order.payment_method]}</span>
        <span class="pay-status pay-${order.payment_status}">${PAYMENT_STATUS_LABELS[order.payment_status] || order.payment_status}</span>
        ${openRefunds ? `<span class="pay-status pay-failed">დაბრუნების მოთხოვნა: ${openRefunds}</span>` : ""}
      </div>

      <ul class="order-items">${items}</ul>
      <p class="form-error" data-role="error"></p>

      <footer class="order-card-footer">
        <div>
          ${order.member_order ? '<span class="promo-badge member static" title="შეკვეთისას გამომწერი იყო">⭐</span> ' : ""}
          ${order.discount_minor ? `<small class="discount">−${formatPrice(order.discount_minor)}</small> ` : ""}
          <small class="muted">მიტანა ${order.delivery_fee_minor ? formatPrice(order.delivery_fee_minor) : "უფასო"}</small>
          ${order.refunded_minor ? `<small class="muted">დაბრუნდა ${formatPrice(order.refunded_minor)}</small> ` : ""}
          <b>${formatPrice(order.total_minor)}</b>
        </div>
        <div class="order-actions">
          <a class="small-button" href="${googleMapsLink(address)}" target="_blank" rel="noopener">Google Maps</a>
          <a class="small-button" href="/api/orders/${order.id}/invoice" target="_blank" rel="noopener">🧾 ინვოისი</a>
        </div>
      </footer>
    </article>`;
}

function renderOrdersTab() {
  renderStats();
  renderStatusFilters();
  const visible = adminOrders.filter((o) => (statusFilter === "all" || o.status === statusFilter) && matchesOrderSearch(o));
  $("orderList").innerHTML = visible.length
    ? visible.map(adminOrderCardHtml).join("")
    : `<div class="empty">${adminOrders.length ? "ამ ფილტრით შეკვეთა ვერ მოიძებნა." : "შეკვეთები ჯერ არ არის."}</div>`;
  renderMapMarkers(visible);
}

async function changeOrderStatus(card, status) {
  const order = adminOrders.find((o) => String(o.id) === card.dataset.id);
  const error = card.querySelector('[data-role="error"]');
  error.textContent = "";
  if (status === "cancelled") {
    const money = ["paid", "partially_refunded"].includes(order.payment_status)
      ? order.payment_method === "card"
        ? "\nბარათით გადახდილი თანხა ავტომატურად დაუბრუნდება მომხმარებელს."
        : "\nნაღდით გადახდილი თანხა ხელით უნდა დაუბრუნო."
      : "";
    if (!confirm(`გავაუქმო შეკვეთა #${order.number}?${money}`)) {
      renderOrdersTab();
      return;
    }
  }
  try {
    const updated = (await api(`/api/admin/orders/${order.id}`, { method: "PATCH", body: { status } })).order;
    adminOrders = adminOrders.map((o) => (o.id === updated.id ? updated : o));
    renderOrdersTab();
  } catch (err) {
    error.textContent = err.message;
  }
}

// ---------- რუკა ----------

function ensureOrdersMap() {
  if (ordersMap || typeof L === "undefined") return Boolean(ordersMap);
  ordersMap = L.map("ordersMap").setView([TBILISI_CENTER.lat, TBILISI_CENTER.lng], 12);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(ordersMap);
  markerLayer = L.layerGroup().addTo(ordersMap);
  return true;
}

function renderMapMarkers(visibleOrders) {
  if (!ensureOrdersMap()) {
    $("ordersMap").innerHTML = '<div class="empty">რუკა ვერ ჩაიტვირთა.</div>';
    return;
  }
  markerLayer.clearLayers();
  markersByOrderId.clear();
  const located = visibleOrders.filter((order) => hasCoordinates(order.address));
  located.forEach((order) => {
    const marker = L.circleMarker([order.address.lat, order.address.lng], {
      radius: 10, color: "#fff", weight: 2, fillOpacity: 0.95,
      fillColor: STATUS_COLORS[order.status] || STATUS_COLORS.new,
    });
    marker.bindPopup(`<b>#${order.number}</b> · ${escapeHtml(ORDER_STATUS_LABELS[order.status] || "")}<br>
      ${escapeHtml(order.customer.name)}<br>${escapeHtml(formatAddressLine(order.address))}`);
    marker.on("click", () => selectOrder(order.id, { scrollToCard: true }));
    marker.addTo(markerLayer);
    markersByOrderId.set(order.id, marker);
  });

  const boundsKey = located.map((order) => order.id).join(",");
  if (boundsKey === lastMapBoundsKey) return;
  lastMapBoundsKey = boundsKey;
  if (located.length === 1) ordersMap.setView([located[0].address.lat, located[0].address.lng], 15);
  else if (located.length > 1) ordersMap.fitBounds(located.map((o) => [o.address.lat, o.address.lng]), { padding: [30, 30] });
}

function selectOrder(orderId, { scrollToCard = false } = {}) {
  selectedOrderId = orderId;
  document.querySelectorAll("#orderList .order-card").forEach((card) => {
    card.classList.toggle("selected", card.dataset.id === String(orderId));
  });
  const card = document.querySelector(`#orderList .order-card[data-id="${orderId}"]`);
  if (card && scrollToCard) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  const marker = markersByOrderId.get(orderId);
  if (marker) {
    ordersMap.setView(marker.getLatLng(), Math.max(ordersMap.getZoom(), 15));
    marker.openPopup();
  }
}

$("orderSearch").addEventListener("input", (event) => {
  orderSearchTerm = event.target.value.trim().toLowerCase();
  renderOrdersTab();
});
$("orderList").addEventListener("change", (event) => {
  if (event.target.classList.contains("status-select")) {
    changeOrderStatus(event.target.closest(".order-card"), event.target.value);
  }
});
$("orderList").addEventListener("click", (event) => {
  const card = event.target.closest(".order-card");
  if (!card) return;
  if (event.target.closest('[data-action="cancel"]')) return void changeOrderStatus(card, "cancelled");
  if (event.target.closest("a, select, button")) return;
  selectOrder(Number(card.dataset.id));
});

// ---------- თანხის დაბრუნება ----------

let adminRefunds = [];

async function loadAdminRefunds() {
  try {
    adminRefunds = (await api("/api/admin/refunds")).refunds;
  } catch (error) {
    $("refundList").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
    return;
  }
  const open = adminRefunds.filter((r) => r.status === "requested").length;
  $("refundsTabCount").textContent = open || "";
  $("refundList").innerHTML = adminRefunds.length
    ? adminRefunds.map(refundCardHtml).join("")
    : '<div class="empty">თანხის დაბრუნების მოთხოვნები არ არის.</div>';
}

function refundCardHtml(refund) {
  const items = refund.items.map((i) => `<li><span>${i.quantity} × ${escapeHtml(i.name)}</span><span>${formatPrice(i.amount_minor)}</span></li>`).join("");
  const isOpen = refund.status === "requested";
  const approveLabel = refund.payment_method === "card" ? "დადასტურება და ბარათზე დაბრუნება" : "დადასტურება (ნაღდი დავაბრუნე)";
  return `
    <article class="order-card refund-card refund-${refund.status}" data-id="${refund.id}">
      <header class="order-card-header">
        <div><strong>შეკვეთა #${refund.order_number}</strong> <time class="muted">${formatDateTime(refund.created_at)}</time></div>
        <span class="status-badge refund-status-${refund.status}">${REFUND_STATUS_LABELS[refund.status] || refund.status}</span>
      </header>
      <div class="order-customer">
        <b>👤 ${escapeHtml(refund.customer_name)}</b>
        <a href="tel:${escapeHtml(refund.phone)}">📞 ${escapeHtml(formatPhone(refund.phone))}</a>
        <span>${PAYMENT_METHOD_LABELS[refund.payment_method]}</span>
      </div>
      <p>„${escapeHtml(refund.reason)}“</p>
      <ul class="order-items">${items}</ul>
      <div class="order-card-footer"><span>დასაბრუნებელი</span><b>${formatPrice(refund.amount_minor)}</b></div>
      ${refund.error ? `<p class="form-error">ბოლო ცდა: ${escapeHtml(refund.error)}</p>` : ""}
      ${refund.admin_note ? `<p class="muted small">შენიშვნა: ${escapeHtml(refund.admin_note)}</p>` : ""}
      <p class="form-error" data-role="error"></p>
      ${isOpen ? `
        <div class="field"><input data-role="note" maxlength="300" placeholder="შენიშვნა მომხმარებლისთვის (უარზე სავალდებულოა)"></div>
        <div class="order-actions">
          <button type="button" class="primary-button inline" data-action="approve">${approveLabel}</button>
          <button type="button" class="small-button danger" data-action="reject">უარყოფა</button>
        </div>` : ""}
    </article>`;
}

$("refundList").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const card = button.closest(".refund-card");
  const refund = adminRefunds.find((r) => String(r.id) === card.dataset.id);
  const note = card.querySelector('[data-role="note"]').value.trim();
  const error = card.querySelector('[data-role="error"]');
  error.textContent = "";
  if (button.dataset.action === "approve" &&
      !confirm(`დავაბრუნო ${formatPrice(refund.amount_minor)} შეკვეთაზე #${refund.order_number}?`)) return;
  button.disabled = true;
  try {
    await api(`/api/admin/refunds/${refund.id}/${button.dataset.action}`, { method: "POST", body: { note } });
    await Promise.all([loadAdminRefunds(), loadAdminOrders()]);
  } catch (err) {
    error.textContent = err.message;
    button.disabled = false;
  }
});

// ---------- მომხმარებლები ----------

async function loadCustomers() {
  const table = $("customerTable");
  try {
    const { customers } = await api("/api/admin/customers");
    table.innerHTML = `
      <thead><tr><th>#</th><th>სახელი</th><th>ელფოსტა</th><th>ტელეფონი</th><th>გამოწერა</th><th>შეკვეთები</th><th>დახარჯა</th><th>რეგისტრაცია</th></tr></thead>
      <tbody>${customers.map((c) => `
        <tr>
          <td>${c.id}</td>
          <td>${escapeHtml(c.name)} ${c.role === "admin" ? '<span class="promo-badge static">ადმინი</span>' : ""}</td>
          <td>${escapeHtml(c.email || "—")}</td>
          <td>${escapeHtml(formatPhone(c.phone) || "—")}</td>
          <td>${c.is_member ? `⭐ ${formatDate(c.subscription_until)}-მდე` : (c.subscription_status && c.subscription_status !== "pending" ? `<span class="muted">${SUBSCRIPTION_STATUS_LABELS[c.subscription_status]}</span>` : "—")}</td>
          <td>${c.orders_count}</td>
          <td>${formatPrice(c.spent_minor)}</td>
          <td>${formatDate(c.created_at)}</td>
        </tr>`).join("")}</tbody>`;
  } catch (error) {
    table.innerHTML = `<tr><td class="empty">${escapeHtml(error.message)}</td></tr>`;
  }
}
