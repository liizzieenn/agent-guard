// პროდუქტის დეტალური ფანჯარა: ფოტოები, აღწერა, ფასი

let focusBeforeProductModal = null;

function openProductModal(product) {
  focusBeforeProductModal = document.activeElement;

  function showPhoto(index) {
    const photo = $("productPhoto");
    photo.innerHTML = "";
    photo.appendChild(createImage(product.images[index], product.name));
    document.querySelectorAll("#productThumbnails .thumbnail").forEach((button, i) => {
      button.setAttribute("aria-pressed", i === index);
    });
  }

  $("productTitle").textContent = product.name;
  $("productCategory").textContent = product.category;
  $("productDescription").textContent = product.description;
  $("productPrice").textContent = formatPrice(product.price);

  const thumbnails = $("productThumbnails");
  thumbnails.innerHTML = "";
  if (product.images.length > 1) {
    product.images.forEach((src, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "thumbnail";
      button.setAttribute("aria-label", "ფოტო " + (index + 1));
      button.appendChild(createImage(src));
      button.onclick = () => showPhoto(index);
      thumbnails.appendChild(button);
    });
  }

  $("productAddButton").onclick = () => {
    addToCart(product.id);
    closeProductModal();
    openCart();
  };

  showPhoto(0);
  $("productModal").hidden = false;
  $("closeProductButton").focus();
}

function closeProductModal() {
  if ($("productModal").hidden) return;
  $("productModal").hidden = true;
  if (focusBeforeProductModal) focusBeforeProductModal.focus();
}
