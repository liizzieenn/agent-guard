// მისამართი რუკიდან ან GPS-დან. აღებულია „ყველაფრიდან“ (my-store/js/geocoding.js, map-picker.js).
// OpenStreetMap Nominatim: უფასოა, გასაღები არ სჭირდება; მოთხოვნა მხოლოდ მომხმარებლის მოქმედებაზე იგზავნება.
const NOMINATIM_URL = "https://nominatim.openstreetmap.org";
const TBILISI_CENTER = { lat: 41.7151, lng: 44.8271 };
const byId = (id) => document.getElementById(id);

function formatAddressLine(a) {
  const streetLine = [a.street, a.house_number].filter(Boolean).join(" ");
  return [streetLine, a.city].filter(Boolean).join(", ");
}

let reverseCtl = null;
async function reverseGeocode(lat, lng) {
  if (reverseCtl) reverseCtl.abort();
  reverseCtl = new AbortController();
  const r = await fetch(`${NOMINATIM_URL}/reverse?format=jsonv2&addressdetails=1&zoom=18&accept-language=ka&lat=${lat}&lon=${lng}`,
    { headers: { Accept: "application/json" }, signal: reverseCtl.signal });
  if (!r.ok) throw new Error("Nominatim HTTP " + r.status);
  const d = await r.json();
  if (d.error) throw new Error(d.error);
  const p = d.address || {};
  return {
    city: p.city || p.town || p.village || p.municipality || p.county || "",
    street: p.road || p.pedestrian || p.footway || p.residential || "",
    house_number: p.house_number || "",
  };
}

async function searchAddress(query) {
  const r = await fetch(`${NOMINATIM_URL}/search?format=jsonv2&limit=1&countrycodes=ge&accept-language=ka&q=${encodeURIComponent(query)}`,
    { headers: { Accept: "application/json" } });
  if (!r.ok) return null;
  const [first] = await r.json();
  return first ? { lat: Number(first.lat), lng: Number(first.lon) } : null;
}

function getCurrentPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("unsupported"));
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude }), reject,
      { timeout: 10000, enableHighAccuracy: true, maximumAge: 60000 });
  });
}

function geolocationErrorText(error) {
  if (error && error.code === 1) return "მდებარეობაზე წვდომა არ დაუშვი. ჩართე ბრაუზერის პარამეტრებში ან აირჩიე რუკაზე.";
  if (error && error.message === "unsupported") return "ამ ბრაუზერში მდებარეობის დადგენა არ მუშაობს. აირჩიე რუკაზე.";
  return "მდებარეობა ვერ დადგინდა. სცადე „რუკაზე არჩევა“ ან შეავსე ხელით.";
}

// „რუკაზე არჩევა“: აბრუნებს { lat, lng, address }
const MapPicker = (() => {
  let map = null, marker = null, selection = null, onConfirm = null, lookup = 0;
  const preview = (t) => { byId("mapAddressPreview").textContent = t; };

  function ensureMap() {
    if (map) { map.invalidateSize(); return; }
    map = L.map("mapCanvas").setView([TBILISI_CENTER.lat, TBILISI_CENTER.lng], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", (e) => place(e.latlng.lat, e.latlng.lng));
  }
  function place(lat, lng) {
    if (!marker) {
      marker = L.marker([lat, lng], { draggable: true }).addTo(map);
      marker.on("dragend", () => { const p = marker.getLatLng(); look(p.lat, p.lng); });
    } else marker.setLatLng([lat, lng]);
    look(lat, lng);
  }
  async function look(lat, lng) {
    const id = ++lookup;
    selection = { lat, lng, address: null };
    byId("confirmMapButton").disabled = true;
    preview("ვეძებ მისამართს…");
    try {
      const address = await reverseGeocode(lat, lng);
      if (id !== lookup) return;
      selection = { lat, lng, address };
      preview(formatAddressLine(address) || "მისამართი ვერ ამოვიცანი, მაგრამ წერტილს მაინც შევინახავთ.");
    } catch (e) {
      if (e.name === "AbortError" || id !== lookup) return;
      preview("მისამართი ვერ ამოვიცანი. შეგიძლია აირჩიო ეს წერტილი და ველები ხელით შეავსო.");
    }
    byId("confirmMapButton").disabled = false;
  }
  async function locate() {
    const b = byId("mapLocateButton"); b.disabled = true; preview("ვადგენ შენს მდებარეობას…");
    try { const p = await getCurrentPosition(); map.setView([p.lat, p.lng], 17); place(p.lat, p.lng); }
    catch (e) { preview(geolocationErrorText(e)); }
    finally { b.disabled = false; }
  }
  async function open(start, cb) {
    onConfirm = cb; selection = null; lookup++;
    byId("confirmMapButton").disabled = true;
    preview("დააჭირე რუკას შენი შენობის ადგილზე.");
    byId("mapModal").classList.remove("hidden");
    ensureMap();
    if (start.point) { map.setView([start.point.lat, start.point.lng], 17); place(start.point.lat, start.point.lng); return; }
    if (marker) { map.removeLayer(marker); marker = null; }
    map.setView([TBILISI_CENTER.lat, TBILISI_CENTER.lng], 13);
    if (start.query) {
      try { const f = await searchAddress(start.query); if (f && !selection) map.setView([f.lat, f.lng], 17); } catch { /* რუკა თბილისზე რჩება */ }
    }
  }
  function close() { lookup++; byId("mapModal").classList.add("hidden"); }
  byId("closeMapButton").onclick = close;
  byId("confirmMapButton").onclick = () => { if (!selection) return; const s = selection; close(); onConfirm && onConfirm(s); };
  byId("mapLocateButton").onclick = locate;
  byId("mapModal").addEventListener("click", (e) => { if (e.target === e.currentTarget) close(); });
  return { open, close };
})();
