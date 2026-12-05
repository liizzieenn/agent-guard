// კატეგორიები, ძებნა და პროდუქტების ბადე

const ALL_CATEGORIES = "ყველა";
let activeCategory = ALL_CATEGORIES;
let searchTerm = "";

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
      <div class="product-card-photo"></div>
      <div class="product-card-body">
        <h3><button type="button" class="link-button"></button></h3>
        <small class="muted"></small>
        <div class="row">
          <span class="price"></span>
          <button type="button" class="add-button">დამატება</button>
        </div>
      </div>`;
    card.querySelector(".product-card-photo").appendChild(createImage(product.images[0], product.name));
    card.querySelector(".link-button").textContent = product.name;
    card.querySelector("small").textContent = product.category;
    card.querySelector(".price").textContent = formatPrice(product.price);
    card.querySelector(".add-button").onclick = () => {
      addToCart(product.id);
      openCart();
    };
    card.querySelector(".product-card-photo").onclick = () => openProductModal(product);
    card.querySelector(".link-button").onclick = () => openProductModal(product);
    grid.appendChild(card);
  });
}
