// პროდუქტები სერვერიდან, კატეგორიები, ძებნა და ბადე

const ALL_CATEGORIES = "ყველა";
let PRODUCTS = [];
let activeCategory = ALL_CATEGORIES;
let searchTerm = "";

async function loadCatalog() {
  try {
    const [{ products, member, payment_methods: methods = [] }, { promotions }, { subscription }] = await Promise.all([
      api("/api/products"), api("/api/promotions"), api("/api/subscription").catch(() => ({ subscription: {} })),
    ]);
    PRODUCTS = products;
    $("solanaChoice").hidden = !methods.includes("solana");
    const memberLink = $("memberLink");
    memberLink.hidden = !(member || subscription.enabled);
    memberLink.textContent = member ? "⭐ გამომწერი" : "⭐ გამოწერა";
    renderPromotionStrip(promotions);
  } catch (error) {
    $("productGrid").innerHTML = `<div class="empty">პროდუქტები ვერ ჩაიტვირთა: ${escapeHtml(error.message)}</div>`;
    return;
  }
  renderCategories();
  renderProducts();
}

function renderPromotionStrip(promotions) {
  const strip = $("promoStrip");
  strip.hidden = !promotions.length;
  strip.innerHTML = promotions
    .map((p) => p.members_only
      ? `<a class="promo-chip member" href="account.html#subscription"><b>⭐ ${escapeHtml(p.label)}</b> ${escapeHtml(p.title)}${p.title.includes("გამომწერ") ? "" : " <small>გამომწერებს</small>"}</a>`
      : `<span class="promo-chip"><b>${escapeHtml(p.label)}</b> ${escapeHtml(p.title)}</span>`)
    .join("");
}

function renderCategories() {
  const categories = [ALL_CATEGORIES, ...new Set(PRODUCTS.map((product) => product.category))];
  const nav = $("categoryList");
  nav.innerHTML = "";
  categories.forEach((category) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = category;
    button.setAttribute("aria-pressed", category === activeCategory);
    button.onclick = () => {
      activeCategory = category;
      renderCategories();
      renderProducts();
    };
    nav.appendChild(button);
  });
}

function matchesFilters(product) {
  const inCategory = activeCategory === ALL_CATEGORIES || product.category === activeCategory;
  const text = (product.name + " " + product.category).toLowerCase();
  return inCategory && text.includes(searchTerm);
}

function renderProducts() {
  const grid = $("productGrid");
  const products = PRODUCTS.filter(matchesFilters);
  grid.innerHTML = "";

  if (!products.length) {
    grid.innerHTML = '<div class="empty">ვერაფერი მოიძებნა. სცადე სხვა სიტყვა ან კატეგორია.</div>';
    return;
  }

  products.forEach((product) => {
    const card = document.createElement("article");
    card.className = "product-card";
    card.innerHTML = `
      <div class="product-card-photo">${promotionBadgeHtml(product)}</div>
      <div class="product-card-body">
        <h3><button type="button" class="link-button"></button></h3>
        <small class="muted"></small>
        ${stockHtml(product)}
        <div class="row">
          <span class="price-group">${productPriceHtml(product)}</span>
          <button type="button" class="add-button" ${product.stock === 0 ? "disabled" : ""}>${product.stock === 0 ? "ამოიწურა" : "დამატება"}</button>
        </div>
      </div>`;
    if (product.images[0]) card.querySelector(".product-card-photo").appendChild(createImage(product.images[0], product.name));
    card.querySelector(".link-button").textContent = product.name;
    card.querySelector("small").textContent = product.category;
    card.querySelector(".add-button").onclick = () => {
      if (product.stock === 0) return;
      addToCart(product.id);
      openCart();
    };
    card.querySelector(".product-card-photo").onclick = () => openProductModal(product);
    card.querySelector(".link-button").onclick = () => openProductModal(product);
    grid.appendChild(card);
  });
}
