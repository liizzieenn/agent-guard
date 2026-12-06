// კალათა: რა დევს შიგნით და რამდენი. ფასს და ფასდაკლებას სერვერი ითვლის (/api/cart/quote).

const CART_STORAGE_KEY = "store.cart";

let cart = readJson(CART_STORAGE_KEY, {}); // { productId: quantity }
let cartQuote = null; // სერვერის პასუხი: ხაზები, ფასდაკლება, ჯამი
let quoteTimer = null;
let quoteRequestId = 0;

function saveCart() {
  writeJson(CART_STORAGE_KEY, cart);
}

function findProduct(productId) {
  return PRODUCTS.find((product) => String(product.id) === String(productId));
}

// პროდუქტი, რომელიც აღარ იყიდება, კალათიდან ქრება
function getCartLines() {
  return Object.entries(cart)
    .map(([productId, quantity]) => ({ product: findProduct(productId), quantity }))
    .filter((line) => line.product && line.quantity > 0);
}

function getCartItemsPayload() {
  return getCartLines().map(({ product, quantity }) => ({ product_id: product.id, quantity }));
}

function getCartCount() {
  return getCartLines().reduce((sum, line) => sum + line.quantity, 0);
}

function addToCart(productId) {
  cart[productId] = Math.min((cart[productId] || 0) + 1, 99);
  saveCart();
  renderCart();
}

function changeQuantity(productId, delta) {
  cart[productId] = Math.min((cart[productId] || 0) + delta, 99);
  if (cart[productId] <= 0) delete cart[productId];
  saveCart();
  renderCart();
}

function clearCart() {
  cart = {};
  cartQuote = null;
  saveCart();
  renderCart();
}

// ფასის მოთხოვნა სერვერზე პატარა დაყოვნებით, რომ +/- სწრაფ დაჭერაზე ბევრი მოთხოვნა არ წავიდეს
function requestQuote() {
  clearTimeout(quoteTimer);
  const items = getCartItemsPayload();
  if (!items.length) {
    cartQuote = null;
    renderTotals();
    return;
  }
  quoteTimer = setTimeout(async () => {
    const requestId = ++quoteRequestId;
    try {
      const quote = await api("/api/cart/quote", { method: "POST", body: { items } });
      if (requestId !== quoteRequestId) return;
      cartQuote = quote;
    } catch (error) {
      if (requestId !== quoteRequestId) return;
      cartQuote = { error: error.message };
    }
    renderTotals();
  }, 150);
}

function quoteLineFor(productId) {
  return cartQuote && cartQuote.lines ? cartQuote.lines.find((line) => line.product_id === productId) : null;
}

function renderCart() {
  const lines = getCartLines();
  const list = $("cartItems");
  list.innerHTML = "";

  lines.forEach(({ product, quantity }) => {
    const row = document.createElement("div");
    row.className = "cart-item";
    row.dataset.productId = product.id;
    row.innerHTML = `
      <div class="cart-item-photo"></div>
      <div class="cart-item-info">
        <div class="cart-item-name"></div>
        <div class="muted cart-item-price">${formatPrice(product.price_minor)}</div>
        <div class="cart-item-promo"></div>
      </div>
      <div class="quantity">
        <button type="button" aria-label="ნაკლები">−</button>
        <span>${quantity}</span>
        <button type="button" aria-label="მეტი">+</button>
      </div>`;
    if (product.images[0]) row.querySelector(".cart-item-photo").appendChild(createImage(product.images[0], product.name));
    row.querySelector(".cart-item-name").textContent = product.name;
    const [decreaseButton, increaseButton] = row.querySelectorAll(".quantity button");
    decreaseButton.onclick = () => changeQuantity(product.id, -1);
    increaseButton.onclick = () => changeQuantity(product.id, 1);
    list.appendChild(row);
  });

  if (!lines.length) {
    list.innerHTML = '<div class="empty">კალათა ცარიელია. დაამატე პროდუქტი სიიდან.</div>';
  }

  $("cartCount").textContent = getCartCount();
  $("cartFooter").hidden = !lines.length;
  renderTotals();
  requestQuote();

  if (currentPanelView === "checkout" && !lines.length) showPanelView("cart");
}

// ჯამი, ფასდაკლება და აქციის სახელები ხაზებთან
function renderTotals() {
  document.querySelectorAll(".cart-item").forEach((row) => {
    const line = quoteLineFor(Number(row.dataset.productId));
    const promo = row.querySelector(".cart-item-promo");
    promo.textContent = line && line.discount_minor
      ? `🎁 ${line.promotion_title}: −${formatPrice(line.discount_minor)}`
      : "";
  });

  const html = totalsHtml(cartQuote);
  $("cartTotals").innerHTML = html;
  const checkoutTotals = $("checkoutTotals");
  if (checkoutTotals) checkoutTotals.innerHTML = html;
  if (currentPanelView === "checkout") renderOrderSummary();
}

function totalsHtml(quote) {
  if (!quote) return '<div class="total"><span>ჯამი</span><span>…</span></div>';
  if (quote.error) return `<p class="form-error">${escapeHtml(quote.error)}</p>`;
  const itemsTotal = quote.subtotal_minor - quote.discount_minor;
  const discountRow = quote.discount_minor
    ? `<div class="subtotal"><span>ფასდაკლება</span><span class="discount">−${formatPrice(quote.discount_minor)}</span></div>`
    : "";
  const deliveryText = quote.delivery_fee_minor
    ? formatPrice(quote.delivery_fee_minor)
    : `<span class="discount">უფასო${quote.member ? " ⭐" : ""}</span>`;
  // "კიდევ 12 ₾ და მიტანა უფასოა"
  const missing = quote.free_delivery_from_minor - itemsTotal;
  const thresholdHint = quote.delivery_fee_minor && quote.free_delivery_from_minor > 0 && missing > 0
    ? `<p class="muted small">დაამატე კიდევ ${formatPrice(missing)} და მიტანა უფასოა.</p>`
    : "";
  return `
    <div class="subtotal"><span>პროდუქტები</span><span>${formatPrice(quote.subtotal_minor)}</span></div>
    ${discountRow}
    <div class="subtotal"><span>მიტანა${quote.delivery_days ? ` <small class="muted">(${deliveryDaysText(quote.delivery_days)})</small>` : ""}</span><span>${deliveryText}</span></div>
    ${thresholdHint}
    <div class="total"><span>ჯამი</span><span>${formatPrice(quote.total_minor)}</span></div>
    ${memberUpsellHtml(quote)}`;
}

function deliveryDaysText(days) {
  return days === 1 ? "ხვალ" : `${days} დღეში`;
}

// არაგამომწერს: რამდენს დაზოგავდა ამ შეკვეთაზე
function memberUpsellHtml(quote) {
  if (quote.member || !quote.member_savings_minor) return "";
  return `
    <a class="member-upsell" href="account.html#subscription">
      <span>⭐</span>
      <span>გამოწერით ამ შეკვეთაზე დაზოგავდი <b>${formatPrice(quote.member_savings_minor)}</b>
        <small>უფასო მიტანა და სპეც. ფასდაკლებები · ${formatPrice(quote.subscription_price_minor)}/თვე</small></span>
    </a>`;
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
