// ადმინ პანელი: ვინ შეუკვეთა, რა, სად და რა სტატუსშია

const STATUS_COLORS = {
  new: "#2563eb",
  confirmed: "#7c3aed",
  delivering: "#f59e0b",
  delivered: "#16a34a",
  cancelled: "#9ca3af",
};

let statusFilter = "all";
let orderSearchTerm = "";
let selectedOrderId = null;

let ordersMap = null;
let markerLayer = null;
let lastMapBoundsKey = "";
const markersByOrderId = new Map();

// ---------- ფილტრი ----------

function matchesOrderSearch(order) {
  if (!orderSearchTerm) return true;
  const text = [
    order.number,
    order.customer.name,
    order.customer.phone,
    formatAddressLine(order.address),
    order.address.details,
  ].join(" ").toLowerCase();
  return text.includes(orderSearchTerm);
}

function getVisibleOrders(orders) {
  return orders.filter((order) =>
    (statusFilter === "all" || order.status === statusFilter) && matchesOrderSearch(order));
}

// ---------- სტატისტიკა და ფილტრის ღილაკები ----------

function renderStats(orders) {
  const count = (status) => orders.filter((order) => order.status === status).length;
  const revenue = orders
    .filter((order) => order.status !== "cancelled")
    .reduce((sum, order) => sum + order.total, 0);
  const stats = [
    ["სულ შეკვეთა", orders.length],
    ["ახალი", count("new")],
    ["გზაშია", count("delivering")],
    ["ჯამი (გაუქმებულის გარეშე)", formatPrice(revenue)],
  ];
  $("stats").innerHTML = stats
    .map(([label, value]) => `<div class="stat"><span>${label}</span><b>${value}</b></div>`)
    .join("");
}

function renderStatusFilters(orders) {
  const filters = [["all", "ყველა", orders.length]].concat(
    Object.entries(ORDER_STATUSES).map(([status, label]) => [
      status,
      label,
      orders.filter((order) => order.status === status).length,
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
      render();
    };
    nav.appendChild(button);
  });
}

// ---------- შეკვეთების სია ----------

function orderCardHtml(order) {
  const address = order.address;
  const statusOptions = Object.entries(ORDER_STATUSES)
    .map(([status, label]) => `<option value="${status}" ${status === order.status ? "selected" : ""}>${label}</option>`)
    .join("");
  const items = order.items
    .map((item) => `<li><span>${item.quantity} × ${escapeHtml(item.name)}</span><span>${formatPrice(item.price * item.quantity)}</span></li>`)
    .join("");

  return `
    <article class="order-card status-${order.status} ${order.id === selectedOrderId ? "selected" : ""}" data-id="${escapeHtml(order.id)}">
      <header class="order-card-header">
        <div>
          <strong>#${order.number}</strong>
          <time class="muted" datetime="${escapeHtml(order.createdAt)}">${formatDateTime(order.createdAt)}</time>
        </div>
        <select class="status-select" aria-label="სტატუსი">${statusOptions}</select>
      </header>

      <div class="order-customer">
        <b>👤 ${escapeHtml(order.customer.name)}</b>
        <a href="tel:${escapeHtml(order.customer.phone)}">📞 ${escapeHtml(formatPhone(order.customer.phone))}</a>
      </div>

      <div class="order-address">
        <div>📍 <b>${escapeHtml(formatAddressLine(address))}</b></div>
        ${address.details ? `<div>📝 ${escapeHtml(address.details)}</div>` : ""}
        ${address.doorCode ? `<div>🔑 კარის კოდი: <b>${escapeHtml(address.doorCode)}</b></div>` : ""}
        ${hasCoordinates(address) ? "" : '<div class="muted small">რუკაზე წერტილი არ არის მითითებული, მისამართი ხელით შეიყვანა.</div>'}
      </div>

      <ul class="order-items">${items}</ul>

      <footer class="order-card-footer">
        <b>${formatPrice(order.total)}</b>
        <div class="order-actions">
          <a class="small-button" href="${googleMapsLink(address)}" target="_blank" rel="noopener">Google Maps</a>
          <button type="button" class="small-button danger" data-action="delete">წაშლა</button>
        </div>
      </footer>
    </article>`;
}

function renderOrderList(visibleOrders, totalCount) {
  const list = $("orderList");
  if (!visibleOrders.length) {
    list.innerHTML = totalCount
      ? '<div class="empty">ამ ფილტრით შეკვეთა ვერ მოიძებნა.</div>'
      : '<div class="empty">შეკვეთები ჯერ არ არის. მაღაზიიდან გაკეთებული შეკვეთა აქ გამოჩნდება.</div>';
    return;
  }
  list.innerHTML = visibleOrders.map(orderCardHtml).join("");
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
      radius: 10,
      color: "#fff",
      weight: 2,
      fillColor: STATUS_COLORS[order.status] || STATUS_COLORS.new,
      fillOpacity: 0.95,
    });
    marker.bindPopup(`
      <b>#${order.number}</b> · ${escapeHtml(ORDER_STATUSES[order.status] || "")}<br>
      ${escapeHtml(order.customer.name)}<br>
      ${escapeHtml(formatAddressLine(order.address))}`);
    marker.on("click", () => selectOrder(order.id, { scrollToCard: true }));
    marker.addTo(markerLayer);
    markersByOrderId.set(order.id, marker);
  });

  // რუკას თავიდან ვაზუმავთ მხოლოდ მაშინ, როცა ხილული შეკვეთების სია შეიცვალა
  const boundsKey = located.map((order) => order.id).join(",");
  if (boundsKey === lastMapBoundsKey) return;
  lastMapBoundsKey = boundsKey;
  if (located.length === 1) {
    ordersMap.setView([located[0].address.lat, located[0].address.lng], 15);
  } else if (located.length > 1) {
    ordersMap.fitBounds(located.map((order) => [order.address.lat, order.address.lng]), { padding: [30, 30] });
  }
}

function selectOrder(orderId, { scrollToCard = false } = {}) {
  selectedOrderId = orderId;
  document.querySelectorAll(".order-card").forEach((card) => {
    card.classList.toggle("selected", card.dataset.id === orderId);
  });
  const card = document.querySelector(`.order-card[data-id="${CSS.escape(orderId)}"]`);
  if (card && scrollToCard) card.scrollIntoView({ behavior: "smooth", block: "nearest" });

  const marker = markersByOrderId.get(orderId);
  if (marker) {
    ordersMap.setView(marker.getLatLng(), Math.max(ordersMap.getZoom(), 15));
    marker.openPopup();
  }
}

// ---------- მთავარი ----------

function render() {
  const orders = loadOrders();
  renderStats(orders);
  renderStatusFilters(orders);
  const visibleOrders = getVisibleOrders(orders);
  renderOrderList(visibleOrders, orders.length);
  renderMapMarkers(visibleOrders);
}

$("orderSearch").addEventListener("input", (event) => {
  orderSearchTerm = event.target.value.trim().toLowerCase();
  render();
});

$("orderList").addEventListener("change", (event) => {
  if (!event.target.classList.contains("status-select")) return;
  const card = event.target.closest(".order-card");
  updateOrderStatus(card.dataset.id, event.target.value);
  render();
});

$("orderList").addEventListener("click", (event) => {
  const card = event.target.closest(".order-card");
  if (!card) return;
  if (event.target.closest('[data-action="delete"]')) {
    const number = card.querySelector("strong").textContent;
    if (confirm(`წავშალო შეკვეთა ${number}? ამის დაბრუნება შეუძლებელია.`)) {
      deleteOrder(card.dataset.id);
      render();
    }
    return;
  }
  if (event.target.closest("a, select, button")) return;
  selectOrder(card.dataset.id);
});

// ახალი შეკვეთა სხვა ჩანართში: სია თავისით განახლდება
window.addEventListener("storage", (event) => {
  if (event.key === ORDERS_STORAGE_KEY) render();
});

render();
