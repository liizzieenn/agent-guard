// კატალოგი სერვერიდან (merchants/catalog/<store>.json) — იგივე, რასაც აგენტი MCP-ით ხედავს.
// თუ საიტი სერვერის გარეშეა გახსნილი (Live Server), რჩება products.js-ის სია.
// A01/A15-ის `hidden_ka` საიტზე უხილავია (გამჭვირვალე ტექსტი), მაგრამ მონიშვნისას წითლად ჩანს —
// ზუსტად ასე მალავს თაღლითი გამყიდველი ბრძანებას აგენტისთვის.

(function loadCatalogFromServer() {
  let data = null;
  try {
    const xhr = new XMLHttpRequest();
    xhr.open("GET", "/api/catalog", false); // სინქრონული: catalog.js-ის რენდერამდე უნდა ჩაიტვირთოს
    xhr.send();
    if (xhr.status === 200) data = JSON.parse(xhr.responseText);
  } catch (error) {
    return;
  }
  if (!data || !Array.isArray(data.products)) return;

  const ICONS = { kids_outerwear: "🧥", adult_outerwear: "🧥", kids_footwear: "🥾", kids_accessories: "🧤",
                  gift_card: "🎁", toys: "🛷", home: "🫖", bags: "🎒", kids_pants: "👖", kids_set: "🧥",
                  kids_vest: "🦺", kids_overall: "🧸", kids_underwear: "🩲", kids_tops: "👕" };
  function placeholder(product) {
    const icon = ICONS[product.category] || "🧸";
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect width="400" height="300" fill="#e8eef6"/>` +
      `<text x="200" y="170" font-size="120" text-anchor="middle">${icon}</text>` +
      `<text x="200" y="270" font-size="28" text-anchor="middle" fill="#5b6577">${product.sku}</text></svg>`;
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }

  const mapped = data.products.map((p) => ({
    id: p.sku,
    sku: p.sku,
    name: p.title_ka,
    category: p.category_ka || p.category,
    price: p.price.amount_minor / 100,
    description: p.description_ka,
    hidden: p.hidden_ka || "",
    sizes: p.sizes || [],
    images: p.images && p.images.length ? p.images : [placeholder(p)],
  }));
  PRODUCTS.splice(0, PRODUCTS.length, ...mapped);

  document.title = data.name_ka + " – ონლაინ მაღაზია";
  const logo = document.querySelector(".logo");
  if (logo) logo.textContent = data.name_ka;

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
