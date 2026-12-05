// შეკვეთების შენახვა და წაკითხვა.
// ჯერჯერობით შეკვეთები ინახება ბრაუზერში (localStorage), ამიტომ ადმინ პანელი
// მხოლოდ იმავე ბრაუზერში ჩანს. სერვერის დამატებისას მხოლოდ ეს ფაილი შეიცვლება.

const ORDERS_STORAGE_KEY = "store.orders";

const ORDER_STATUSES = {
  new: "ახალი",
  confirmed: "დადასტურებული",
  delivering: "გზაშია",
  delivered: "მიტანილია",
  cancelled: "გაუქმებული",
};

function loadOrders() {
  const orders = readJson(ORDERS_STORAGE_KEY, []);
  return Array.isArray(orders) ? orders : [];
}

function saveOrders(orders) {
  return writeJson(ORDERS_STORAGE_KEY, orders);
}

function createOrder(details) {
  const orders = loadOrders();
  const lastNumber = orders.reduce((max, order) => Math.max(max, order.number || 0), 1000);
  const order = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    number: lastNumber + 1,
    createdAt: new Date().toISOString(),
    status: "new",
    ...details,
  };
  orders.unshift(order);
  if (!saveOrders(orders)) throw new Error("შეკვეთა ვერ შეინახა");
  return order;
}

function updateOrderStatus(orderId, status) {
  const orders = loadOrders();
  const order = orders.find((item) => item.id === orderId);
  if (!order) return;
  order.status = status;
  order.updatedAt = new Date().toISOString();
  saveOrders(orders);
}

function deleteOrder(orderId) {
  saveOrders(loadOrders().filter((order) => order.id !== orderId));
}

// "ჭავჭავაძის გამზ. 12, თბილისი"
function formatAddressLine(address) {
  const streetLine = [address.street, address.houseNumber].filter(Boolean).join(" ");
  return [streetLine, address.city].filter(Boolean).join(", ");
}

function hasCoordinates(address) {
  return typeof address.lat === "number" && typeof address.lng === "number";
}

function googleMapsLink(address) {
  const query = hasCoordinates(address) ? `${address.lat},${address.lng}` : formatAddressLine(address);
  return "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(query);
}
