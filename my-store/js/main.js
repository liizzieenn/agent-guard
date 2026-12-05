// გვერდის გაშვება და საერთო ღილაკები

$("openCartButton").onclick = openCart;
$("closeCartButton").onclick = closeCart;
$("shade").onclick = closeCart;
$("closeProductButton").onclick = closeProductModal;
$("productModal").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) closeProductModal();
});
$("searchInput").addEventListener("input", (event) => {
  searchTerm = event.target.value.trim().toLowerCase();
  renderProducts();
});

// Escape ხურავს ზედა ფანჯარას: ჯერ რუკას, მერე პროდუქტს, მერე კალათას
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!MapPicker.isClosed()) MapPicker.close();
  else if (!$("productModal").hidden) closeProductModal();
  else closeCart();
});

restoreCustomer();
renderCategories();
renderProducts();
renderCart();
