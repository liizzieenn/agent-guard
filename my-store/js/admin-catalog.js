// ადმინი: პროდუქტები (დამატება, რედაქტირება, ფოტოები) და აქციები (%, ₾, N+M)

let adminProducts = [];
let adminPromotions = [];

// ---------- პროდუქტების სია ----------

async function loadAdminProducts() {
  try {
    adminProducts = (await api("/api/admin/products")).products;
  } catch (error) {
    $("productList").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
    return;
  }
  const categories = [...new Set(adminProducts.map((p) => p.category))];
  $("categoryOptions").innerHTML = categories.map((c) => `<option value="${escapeHtml(c)}">`).join("");
  $("productList").innerHTML = adminProducts.length
    ? adminProducts.map(adminProductCardHtml).join("")
    : '<div class="empty">პროდუქტები ჯერ არ არის. დაამატე პირველი.</div>';
}

function adminProductCardHtml(product) {
  return `
    <article class="product-card admin-product ${product.is_active ? "" : "inactive"}" data-id="${product.id}">
      <div class="product-card-photo">
        ${promotionBadgeHtml(product)}
        ${product.images[0] ? `<img src="${escapeHtml(product.images[0])}" alt="" loading="lazy">` : ""}
      </div>
      <div class="product-card-body">
        <h3>${escapeHtml(product.name)}</h3>
        <small class="muted">${escapeHtml(product.category)} · ${product.images.length} ფოტო</small>
        <div class="price-group">${productPriceHtml(product)}</div>
        ${product.stock === null || product.stock === undefined ? '<small class="muted">მარაგი: ∞</small>' : stockHtml(product)}
        ${product.is_active ? "" : '<span class="status-badge status-cancelled">დამალულია</span>'}
        <div class="order-actions">
          <button type="button" class="small-button" data-action="edit">რედაქტირება</button>
          <button type="button" class="small-button danger" data-action="delete">წაშლა</button>
        </div>
      </div>
    </article>`;
}

$("productList").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const product = adminProducts.find((p) => String(p.id) === button.closest(".admin-product").dataset.id);
  if (button.dataset.action === "edit") return openProductForm(product);
  if (!confirm(`წავშალო „${product.name}“? ძველ შეკვეთებში სახელი და ფასი შენარჩუნდება.\nთუ მხოლოდ დამალვა გინდა, რედაქტირებაში მოხსენი „იყიდება“.`)) return;
  try {
    await api(`/api/admin/products/${product.id}`, { method: "DELETE" });
    await loadAdminProducts();
  } catch (error) {
    alert(error.message);
  }
});

// ---------- პროდუქტის ფორმა ----------

let editingProduct = null;
let keptImages = [];   // უკვე ატვირთული ფოტოები, რომლებიც რჩება
let newImageFiles = []; // ახლად არჩეული ფაილები

function openProductForm(product = null) {
  editingProduct = product;
  keptImages = product ? [...product.images] : [];
  newImageFiles = [];
  $("productFormTitle").textContent = product ? `რედაქტირება: ${product.name}` : "ახალი პროდუქტი";
  $("pfName").value = product ? product.name : "";
  $("pfCategory").value = product ? product.category : "";
  $("pfPrice").value = product ? String(product.price_minor / 100) : "";
  $("pfDescription").value = product ? product.description : "";
  $("pfActive").checked = product ? product.is_active : true;
  $("pfStock").value = product && product.stock !== null && product.stock !== undefined ? String(product.stock) : "";
  $("pfFiles").value = "";
  $("productFormError").textContent = "";
  renderImageEditor();
  $("productFormModal").hidden = false;
  $("pfName").focus();
}

function renderImageEditor() {
  const editor = $("pfImages");
  editor.innerHTML = "";
  keptImages.forEach((path) => editor.appendChild(imageTile(path, () => {
    keptImages = keptImages.filter((p) => p !== path);
    renderImageEditor();
  })));
  newImageFiles.forEach((file) => {
    const url = URL.createObjectURL(file);
    editor.appendChild(imageTile(url, () => {
      newImageFiles = newImageFiles.filter((f) => f !== file);
      renderImageEditor();
    }, "ახალი"));
  });
  if (!keptImages.length && !newImageFiles.length) {
    editor.innerHTML = '<p class="muted small">ფოტო ჯერ არ არის. პირველი ფოტო იქნება მთავარი.</p>';
  }
}

function imageTile(src, onRemove, tag = "") {
  const tile = document.createElement("div");
  tile.className = "image-tile";
  tile.innerHTML = `<img alt="">${tag ? `<span class="tile-tag">${tag}</span>` : ""}<button type="button" aria-label="ფოტოს წაშლა">×</button>`;
  tile.querySelector("img").src = src;
  tile.querySelector("button").onclick = onRemove;
  return tile;
}

$("pfFiles").addEventListener("change", (event) => {
  const files = [...event.target.files];
  const tooBig = files.find((f) => f.size > 5 * 1024 * 1024);
  if (tooBig) $("productFormError").textContent = `„${tooBig.name}“ 5 მბ-ზე დიდია.`;
  newImageFiles = newImageFiles.concat(files.filter((f) => f.size <= 5 * 1024 * 1024));
  event.target.value = "";
  renderImageEditor();
});

$("productForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = $("productFormError");
  error.textContent = "";
  if ($("pfName").value.trim().length < 2) return void (error.textContent = "შეიყვანე დასახელება.");
  if ($("pfCategory").value.trim().length < 2) return void (error.textContent = "შეიყვანე კატეგორია.");
  if (!(Number($("pfPrice").value.replace(",", ".")) > 0)) return void (error.textContent = "ფასი უნდა იყოს 0-ზე მეტი, მაგ. 29.90.");
  if (!keptImages.length && !newImageFiles.length) return void (error.textContent = "დაამატე მინიმუმ ერთი ფოტო.");
  if (keptImages.length + newImageFiles.length > 8) return void (error.textContent = "მაქსიმუმ 8 ფოტო.");

  const form = new FormData();
  form.append("name", $("pfName").value.trim());
  form.append("category", $("pfCategory").value.trim());
  form.append("price", $("pfPrice").value.trim());
  form.append("description", $("pfDescription").value.trim());
  form.append("is_active", $("pfActive").checked ? "true" : "false");
  form.append("stock", $("pfStock").value.trim());
  newImageFiles.forEach((file) => form.append("images", file));
  if (editingProduct) {
    form.append("remove_images", editingProduct.images.filter((p) => !keptImages.includes(p)).join("\n"));
  }

  const button = $("productSaveButton");
  button.disabled = true;
  try {
    await api(editingProduct ? `/api/admin/products/${editingProduct.id}` : "/api/admin/products",
      { method: editingProduct ? "PATCH" : "POST", form });
    $("productFormModal").hidden = true;
    await loadAdminProducts();
  } catch (err) {
    error.textContent = err.message;
  } finally {
    button.disabled = false;
  }
});

$("newProductButton").onclick = () => openProductForm();

// ---------- აქციები ----------

async function loadAdminPromotions() {
  try {
    adminPromotions = (await api("/api/admin/promotions")).promotions;
    if (!adminProducts.length) adminProducts = (await api("/api/admin/products")).products;
  } catch (error) {
    $("promotionList").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
    return;
  }
  $("promotionList").innerHTML = adminPromotions.length
    ? adminPromotions.map(promotionCardHtml).join("")
    : '<div class="empty">აქციები ჯერ არ არის. მაგალითად: „2+1 ჰუდებზე“ ან „-20% საკანცელარიოზე“.</div>';
}

function promotionScopeText(promotion) {
  if (promotion.product_id) {
    const product = adminProducts.find((p) => p.id === promotion.product_id);
    return `პროდუქტი: ${product ? product.name : "#" + promotion.product_id}`;
  }
  if (promotion.category) return `კატეგორია: ${promotion.category}`;
  return "მთელი მაღაზია";
}

function promotionState(promotion) {
  const now = new Date().toISOString();
  if (!promotion.is_active) return ["გამორთულია", "cancelled"];
  if (promotion.starts_at && promotion.starts_at > now) return ["დაიწყება " + formatDateTime(promotion.starts_at), "confirmed"];
  if (promotion.ends_at && promotion.ends_at <= now) return ["დასრულდა", "cancelled"];
  return ["მოქმედებს", "delivered"];
}

function promotionCardHtml(promotion) {
  const [stateText, stateClass] = promotionState(promotion);
  const period = [
    promotion.starts_at ? `${formatDateTime(promotion.starts_at)}-დან` : "",
    promotion.ends_at ? `${formatDateTime(promotion.ends_at)}-მდე` : "უვადო",
  ].filter(Boolean).join(" ");
  return `
    <article class="order-card promotion-card" data-id="${promotion.id}">
      <header class="order-card-header">
        <div><span class="promo-badge static ${promotion.members_only ? "member" : ""}">${promotion.members_only ? "გამომწერებს: " : ""}${escapeHtml(promotion.label)}</span> <strong>${escapeHtml(promotion.title)}</strong>
          ${promotion.members_only ? '<small class="muted">მხოლოდ გამომწერებს</small>' : ""}</div>
        <span class="status-badge status-${stateClass}">${stateText}</span>
      </header>
      <div class="muted small">${escapeHtml(promotionScopeText(promotion))} · ${period}</div>
      <div class="order-actions">
        <button type="button" class="small-button" data-action="toggle">${promotion.is_active ? "გამორთვა" : "ჩართვა"}</button>
        <button type="button" class="small-button" data-action="edit">რედაქტირება</button>
        <button type="button" class="small-button danger" data-action="delete">წაშლა</button>
      </div>
    </article>`;
}

function promotionPayload(promotion) {
  return {
    title: promotion.title, kind: promotion.kind, percent: promotion.percent,
    amount: promotion.amount_minor != null ? promotion.amount_minor / 100 : null,
    buy_quantity: promotion.buy_quantity, free_quantity: promotion.free_quantity,
    product_id: promotion.product_id, category: promotion.category,
    starts_at: promotion.starts_at, ends_at: promotion.ends_at, is_active: promotion.is_active,
    members_only: promotion.members_only,
  };
}

$("promotionList").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const promotion = adminPromotions.find((p) => String(p.id) === button.closest(".promotion-card").dataset.id);
  try {
    if (button.dataset.action === "edit") return openPromotionForm(promotion);
    if (button.dataset.action === "toggle") {
      await api(`/api/admin/promotions/${promotion.id}`, {
        method: "PUT", body: { ...promotionPayload(promotion), is_active: !promotion.is_active },
      });
    }
    if (button.dataset.action === "delete") {
      if (!confirm(`წავშალო აქცია „${promotion.title}“?`)) return;
      await api(`/api/admin/promotions/${promotion.id}`, { method: "DELETE" });
    }
    await loadAdminPromotions();
  } catch (error) {
    alert(error.message);
  }
});

// ---------- აქციის ფორმა ----------

let editingPromotion = null;

// ISO (UTC) <-> datetime-local (ადგილობრივი დრო)
function isoToLocalInput(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function localInputToIso(value) {
  return value ? new Date(value).toISOString() : null;
}

function selectedPromotionKind() {
  return document.querySelector('input[name="prKind"]:checked').value;
}

function showKindFields() {
  const kind = selectedPromotionKind();
  document.querySelectorAll("#promotionForm [data-kind]").forEach((el) => { el.hidden = el.dataset.kind !== kind; });
}

function fillScopeOptions(selected) {
  const categories = [...new Set(adminProducts.map((p) => p.category))];
  $("prScope").innerHTML = `
    <option value="all">მთელი მაღაზია</option>
    <optgroup label="კატეგორია">${categories.map((c) => `<option value="category:${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("")}</optgroup>
    <optgroup label="პროდუქტი">${adminProducts.map((p) => `<option value="product:${p.id}">${escapeHtml(p.name)}</option>`).join("")}</optgroup>`;
  $("prScope").value = selected;
}

function openPromotionForm(promotion = null) {
  editingPromotion = promotion;
  $("promotionFormTitle").textContent = promotion ? "აქციის რედაქტირება" : "ახალი აქცია";
  $("prTitle").value = promotion ? promotion.title : "";
  const kind = promotion ? promotion.kind : "percent";
  document.querySelector(`input[name="prKind"][value="${kind}"]`).checked = true;
  $("prPercent").value = promotion && promotion.percent ? promotion.percent : "";
  $("prAmount").value = promotion && promotion.amount_minor ? promotion.amount_minor / 100 : "";
  $("prBuy").value = promotion && promotion.buy_quantity ? promotion.buy_quantity : 2;
  $("prFree").value = promotion && promotion.free_quantity ? promotion.free_quantity : 1;
  const scope = !promotion ? "all" : promotion.product_id ? `product:${promotion.product_id}` : promotion.category ? `category:${promotion.category}` : "all";
  fillScopeOptions(scope);
  $("prStarts").value = isoToLocalInput(promotion && promotion.starts_at);
  $("prEnds").value = isoToLocalInput(promotion && promotion.ends_at);
  $("prActive").checked = promotion ? promotion.is_active : true;
  $("prMembersOnly").checked = promotion ? promotion.members_only : false;
  $("promotionFormError").textContent = "";
  showKindFields();
  $("promotionFormModal").hidden = false;
  $("prTitle").focus();
}

$("promotionForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const kind = selectedPromotionKind();
  const scope = $("prScope").value;
  const body = {
    title: $("prTitle").value.trim(),
    kind,
    percent: kind === "percent" ? Number($("prPercent").value) || null : null,
    amount: kind === "fixed" ? Number($("prAmount").value.replace(",", ".")) || null : null,
    buy_quantity: kind === "bundle" ? Number($("prBuy").value) || null : null,
    free_quantity: kind === "bundle" ? Number($("prFree").value) || null : null,
    product_id: scope.startsWith("product:") ? Number(scope.slice(8)) : null,
    category: scope.startsWith("category:") ? scope.slice(9) : null,
    starts_at: localInputToIso($("prStarts").value),
    ends_at: localInputToIso($("prEnds").value),
    is_active: $("prActive").checked,
    members_only: $("prMembersOnly").checked,
  };
  try {
    await api(editingPromotion ? `/api/admin/promotions/${editingPromotion.id}` : "/api/admin/promotions",
      { method: editingPromotion ? "PUT" : "POST", body });
    $("promotionFormModal").hidden = true;
    await loadAdminPromotions();
  } catch (error) {
    $("promotionFormError").textContent = error.message;
  }
});

document.querySelectorAll('input[name="prKind"]').forEach((radio) => radio.addEventListener("change", showKindFields));
$("newPromotionButton").onclick = async () => {
  if (!adminProducts.length) await loadAdminProducts();
  openPromotionForm();
};
