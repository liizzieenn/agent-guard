// კალათა: რა დევს შიგნით, რამდენი ცალი და ჯამი

const CART_STORAGE_KEY = "store.cart";

// { productId: quantity }. "cart2" არის ძველი ვერსიის გასაღები, რომ კალათა არ დაიკარგოს.
let cart = readJson(CART_STORAGE_KEY, null) || readJson("cart2", {});

function saveCart() {
  writeJson(CART_STORAGE_KEY, cart);
}

function findProduct(productId) {
  return PRODUCTS.find((product) => String(product.id) === String(productId));
}

function getCartLines() {
  return Object.entries(cart)
    .map(([productId, quantity]) => ({ product: findProduct(productId), quantity }))
    .filter((line) => line.product && line.quantity > 0);
}

function getCartTotal() {
  return getCartLines().reduce((sum, line) => sum + line.product.price * line.quantity, 0);
}

function getCartCount() {
  return getCartLines().reduce((sum, line) => sum + line.quantity, 0);
}

function addToCart(productId) {
  cart[productId] = (cart[productId] || 0) + 1;
  saveCart();
  renderCart();
}

function changeQuantity(productId, delta) {
  cart[productId] = (cart[productId] || 0) + delta;
  if (cart[productId] <= 0) delete cart[productId];
  saveCart();
  renderCart();
}

function clearCart() {
  cart = {};
  saveCart();
  renderCart();
}

function renderCart() {
  const lines = getCartLines();
  const list = $("cartItems");
  list.innerHTML = "";

  lines.forEach(({ product, quantity }) => {
    const row = document.createElement("div");
    row.className = "cart-item";
    row.innerHTML = `
      <div class="cart-item-photo"></div>
      <div class="cart-item-info">
        <div class="cart-item-name"></div>
        <div class="muted"></div>
      </div>
      <div class="quantity">
        <button type="button" aria-label="ნაკლები">−</button>
        <span></span>
        <button type="button" aria-label="მეტი">+</button>
      </div>`;
    row.querySelector(".cart-item-photo").appendChild(createImage(product.images[0], product.name));
    row.querySelector(".cart-item-name").textContent = product.name;
    row.querySelector(".cart-item-info .muted").textContent = formatPrice(product.price);
    row.querySelector(".quantity span").textContent = quantity;
    const [decreaseButton, increaseButton] = row.querySelectorAll(".quantity button");
    decreaseButton.onclick = () => changeQuantity(product.id, -1);
    increaseButton.onclick = () => changeQuantity(product.id, 1);
    list.appendChild(row);
  });

  if (!lines.length) {
    list.innerHTML = '<div class="empty">კალათა ცარიელია. დაამატე პროდუქტი სიიდან.</div>';
  }

  $("cartCount").textContent = getCartCount();
  $("cartTotal").textContent = formatPrice(getCartTotal());
  $("cartFooter").hidden = !lines.length;

  // თუ შეკვეთის ფორმაზე ვართ და კალათა დაცარიელდა, უკან ვბრუნდებით
  if (currentPanelView === "checkout") {
    if (lines.length) renderOrderSummary();
    else showPanelView("cart");
  }
}

function openCart() {
  if (currentPanelView === "success") showPanelView("cart");
  $("cartPanel").classList.add("open");
  $("shade").classList.add("on");
  document.body.classList.add("no-scroll");
}

function closeCart() {
  $("cartPanel").classList.remove("open");
  $("shade").classList.remove("on");
  document.body.classList.remove("no-scroll");
}
