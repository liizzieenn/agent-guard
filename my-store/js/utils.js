// დამხმარე ფუნქციები, რომლებსაც მაღაზიაც და ადმინ პანელიც იყენებს

const $ = (id) => document.getElementById(id);

// თბილისის ცენტრი: რუკა აქედან იწყება, თუ სხვა წერტილი არ ვიცით
const TBILISI_CENTER = { lat: 41.7151, lng: 44.8271 };

function createImage(src, alt = "") {
  const image = document.createElement("img");
  image.src = src;
  image.alt = alt;
  image.loading = "lazy";
  return image;
}

function formatPrice(amount) {
  return amount.toLocaleString("ka-GE") + " ₾";
}

function formatDateTime(isoString) {
  return new Date(isoString).toLocaleString("ka-GE", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// +995555123456 -> +995 555 12 34 56
function formatPhone(phone) {
  const match = /^\+995(\d{3})(\d{2})(\d{2})(\d{2})$/.exec(phone || "");
  return match ? `+995 ${match[1]} ${match[2]} ${match[3]} ${match[4]}` : phone;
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
