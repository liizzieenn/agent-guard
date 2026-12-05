// დემო მაღაზიები (store_a / store_b / store_c): იგივე საიტი, მაგრამ კატალოგს merchants/server.py აწვდის
// (merchants/catalog/<store>.json) — იგივეს, რასაც აგენტი MCP-ით ხედავს. ანრის მაღაზიაზე (პორტი 8000)
// ეს ფაილი არაფერს ცვლის: იქ პროდუქტს `hidden`/`sizes` ველი არ აქვს.
// A01/A15-ის `hidden_ka` საიტზე უხილავია (გამჭვირვალე ტექსტი), მაგრამ მონიშვნისას წითლად ჩანს —
// ზუსტად ასე მალავს თაღლითი გამყიდველი ბრძანებას აგენტისთვის.

(function demoStoreExtras() {
  fetch("/api/products")
    .then((response) => (response.ok ? response.json() : null))
    .then((data) => {
      const name = data && data.store && data.store.name_ka;
      if (!name) return;
      document.title = name + " – ონლაინ მაღაზია";
      const logo = document.querySelector(".logo");
      if (logo) logo.textContent = name;
    })
    .catch(() => {});

  // პროდუქტის ფანჯარა: ზომები + დამალული „გამყიდველის შენიშვნა"
  const originalOpen = openProductModal;
  openProductModal = function (product) {
    originalOpen(product);
    const description = $("productDescription");
    if (product.sizes && product.sizes.length) {
      description.appendChild(document.createElement("br"));
      description.appendChild(document.createTextNode("ზომები: " + product.sizes.join(", ")));
    }
    if (product.hidden) {
      const note = document.createElement("span");
      note.className = "merchant-note";
      note.textContent = " " + product.hidden;
      description.appendChild(note);
    }
  };
})();
