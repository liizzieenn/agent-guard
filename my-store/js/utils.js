// დამხმარე ფუნქციები, რომლებსაც ყველა გვერდი იყენებს

const $ = (id) => document.getElementById(id);

// თბილისის ცენტრი: რუკა აქედან იწყება, თუ სხვა წერტილი არ ვიცით
const TBILISI_CENTER = { lat: 41.7151, lng: 44.8271 };

const ORDER_STATUS_LABELS = {
  awaiting_payment: "გადახდის მოლოდინში",
  new: "ახალი",
  confirmed: "დადასტურებული",
  delivering: "გზაშია",
  delivered: "მიტანილია",
  cancelled: "გაუქმებული",
};

const PAYMENT_STATUS_LABELS = {
  unpaid: "გადაიხდის მიტანისას",
  pending: "გადახდა მიმდინარეობს",
  paid: "გადახდილია",
  failed: "გადახდა ვერ შესრულდა",
  partially_refunded: "ნაწილობრივ დაბრუნდა",
  refunded: "თანხა დაბრუნდა",
};

const PAYMENT_METHOD_LABELS = { cash: "💵 კურიერთან", card: "💳 ბარათით ონლაინ", solana: "◎ Solana (devnet)" };

const SUBSCRIPTION_STATUS_LABELS = {
  pending: "გადახდის მოლოდინში",
  active: "აქტიური",
  past_due: "გადახდა ვერ ჩამოიჭრა",
  expired: "დასრულებული",
};

const REFUND_STATUS_LABELS = {
  requested: "განხილვაშია",
  processing: "მუშავდება",
  refunded: "დაბრუნებულია",
  rejected: "უარყოფილია",
};

function createImage(src, alt = "") {
  const image = document.createElement("img");
  image.src = src;
  image.alt = alt;
  image.loading = "lazy";
  return image;
}

// ფასები ყველგან თეთრებშია: 8500 -> "85 ₾", 2990 -> "29,90 ₾"
function formatPrice(minor) {
  const hasTetri = minor % 100 !== 0;
  return (minor / 100).toLocaleString("ka-GE", {
    minimumFractionDigits: hasTetri ? 2 : 0,
    maximumFractionDigits: 2,
  }) + " ₾";
}

function formatDateTime(isoString) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleString("ka-GE", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDate(isoString) {
  if (!isoString) return "";
  return new Date(isoString).toLocaleDateString("ka-GE", { day: "numeric", month: "long", year: "numeric" });
}

// +995555123456 -> +995 555 12 34 56
function formatPhone(phone) {
  const match = /^\+995(\d{3})(\d{2})(\d{2})(\d{2})$/.exec(phone || "");
  return match ? `+995 ${match[1]} ${match[2]} ${match[3]} ${match[4]}` : phone || "";
}

// მომხმარებლის ტექსტი HTML-ში ჩასმამდე
function escapeHtml(value) {
  const replacements = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value ?? "").replace(/[&<>"']/g, (char) => replacements[char]);
}

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) ?? fallback : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

// "ჭავჭავაძის გამზ. 12, თბილისი"
function formatAddressLine(address) {
  const streetLine = [address.street, address.house_number].filter(Boolean).join(" ");
  return [streetLine, address.city].filter(Boolean).join(", ");
}

function hasCoordinates(address) {
  return typeof address.lat === "number" && typeof address.lng === "number";
}

function googleMapsLink(address) {
  const query = hasCoordinates(address) ? `${address.lat},${address.lng}` : formatAddressLine(address);
  return "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(query);
}

// ფასის HTML პროდუქტის ბარათისთვის: ფასდაკლებისას ძველი ფასი გადახაზულია
function productPriceHtml(product) {
  const promotion = product.promotion;
  if (promotion && promotion.unit_price_minor < product.price_minor) {
    return `<span class="price sale">${formatPrice(promotion.unit_price_minor)}</span>
            <s class="old-price">${formatPrice(product.price_minor)}</s>`;
  }
  return `<span class="price">${formatPrice(product.price_minor)}</span>`;
}

function promotionBadgeHtml(product) {
  const promotion = product.promotion;
  const badges = [];
  if (promotion) {
    const star = promotion.members_only ? "⭐ " : "";
    badges.push(`<span class="promo-badge ${promotion.members_only ? "member" : ""}" title="${escapeHtml(promotion.title)}">${star}${escapeHtml(promotion.label)}</span>`);
  }
  // არაგამომწერს ვაჩვენებთ, რას მიიღებდა გამოწერით
  const teaser = product.member_promotion;
  if (teaser) {
    badges.push(`<span class="promo-badge member" title="გამომწერებისთვის: ${escapeHtml(teaser.title)}">⭐ ${escapeHtml(teaser.label)}</span>`);
  }
  return badges.length ? `<span class="badge-stack">${badges.join("")}</span>` : "";
}

// "⭐ გამომწერებს: 27 ₾" პროდუქტის ფანჯარაში
function memberPriceHtml(product) {
  const teaser = product.member_promotion;
  if (!teaser) return "";
  const text = teaser.kind === "bundle"
    ? `${teaser.buy_quantity}+${teaser.free_quantity} აქცია`
    : formatPrice(teaser.unit_price_minor);
  return `<a class="member-price" href="account.html#subscription">⭐ გამომწერებს: <b>${text}</b></a>`;
}

function statusBadgeHtml(status) {
  return `<span class="status-badge status-${escapeHtml(status)}">${escapeHtml(ORDER_STATUS_LABELS[status] || status)}</span>`;
}

// მარაგი: null = არ აღირიცხება (არაფერს ვაჩვენებთ)
function stockHtml(product) {
  if (product.stock === null || product.stock === undefined) return "";
  if (product.stock === 0) return '<span class="stock stock-out">ამოიწურა</span>';
  if (product.stock <= 5) return `<span class="stock stock-low">დარჩა ${product.stock} ცალი</span>`;
  return `<span class="stock stock-in">მარაგშია: ${product.stock} ცალი</span>`;
}
