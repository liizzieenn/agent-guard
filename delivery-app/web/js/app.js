// „ჩქარა“: მიტანა და ტაქსი. ერთგვერდიანი, ჩარჩოს გარეშე.
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const gel = (m) => (m / 100).toFixed(2) + " ₾";

const DISTRICT_CENTERS = {}; // უბანი → [lat, lng] (ტაქსის რუკისთვის)
const state = {
  user: null, district: localStorage.getItem("district") || "ვაკე", kind: "", q: "",
  venue: null, cart: [], ride: { cls: "comfort", quote: null }, poll: null,
};

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = data.detail;
    const msg = typeof d === "string" ? d : d?.message || (Array.isArray(d) ? "შეამოწმეთ შევსებული ველები." : "შეცდომა");
    throw Object.assign(new Error(msg), { status: r.status });
  }
  return data;
}

function toast(text) {
  const t = $("#toast"); t.textContent = text; t.classList.remove("hidden");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), 3000);
}
function modal(html) { $("#modalBox").className = "modal-box"; $("#modalBox").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

// ---------- ანგარიში ----------
async function loadMe() {
  try { state.user = (await api("/api/auth/me")).user; } catch { state.user = null; }
  $("#who").textContent = state.user ? `👤 ${state.user.name}` : "";
  $("#authBtn").textContent = state.user ? "გასვლა" : "შესვლა";
}
$("#authBtn").onclick = async () => {
  if (state.user) { await api("/api/auth/logout", { method: "POST" }); await loadMe(); toast("გამოხვედით"); return; }
  authModal("login");
};
function authModal(mode, after) {
  const reg = mode === "register";
  modal(`<h2>${reg ? "რეგისტრაცია" : "შესვლა"}</h2>
    <form class="form" id="authForm">
      ${reg ? '<input name="name" placeholder="სახელი" required>' : ""}
      <input name="identifier" placeholder="ელფოსტა ან ტელეფონი" required autocomplete="username">
      <input name="password" type="password" placeholder="პაროლი (მინ. 8 სიმბოლო)" required autocomplete="${reg ? "new-password" : "current-password"}">
      <div class="error" id="authErr"></div>
      <button class="primary">${reg ? "დარეგისტრირება" : "შესვლა"}</button>
      <button type="button" class="ghost" id="authSwitch">${reg ? "უკვე გაქვთ ანგარიში? შესვლა" : "ახალი ხართ? რეგისტრაცია"}</button>
    </form>`);
  $("#authSwitch").onclick = () => authModal(reg ? "login" : "register", after);
  $("#authForm").onsubmit = async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    try {
      await api(`/api/auth/${reg ? "register" : "login"}`, { method: "POST", body: f });
      closeModal(); await loadMe(); toast(`გამარჯობა, ${state.user.name}!`); after && after();
    } catch (err) { $("#authErr").textContent = err.message; }
  };
}
function needLogin(then) { if (state.user) return true; authModal("login", then); return false; }

// ---------- ჩანართები ----------
document.querySelectorAll(".tabs button").forEach((b) => b.onclick = () => showTab(b.dataset.tab));
function showTab(tab) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach((s) => s.classList.toggle("hidden", s.id !== `tab-${tab}`));
  $("#cart").classList.toggle("hidden", tab !== "food" || !state.cart.length);
  if (tab === "orders") loadOrders();
}

// ლოგოზე დაჭერა: მთავარი გვერდი (მიტანა, ყველა ადგილი), კალათა რჩება
byId("brandHome").onclick = (e) => {
  e.preventDefault();
  state.venue = null; state.kind = ""; state.q = ""; $("#search").value = "";
  showTab("food"); loadVenues(); window.scrollTo({ top: 0 });
};

// ---------- უბნები ----------
async function loadDistricts() {
  const { districts, centers } = await api("/api/districts");
  Object.assign(DISTRICT_CENTERS, centers);
  const opts = districts.map((d) => `<option>${esc(d)}</option>`).join("");
  ["#district", "#fromDistrict", "#toDistrict"].forEach((s) => $(s).innerHTML = opts);
  $("#district").value = state.district; $("#fromDistrict").value = state.district; $("#toDistrict").value = "ძველი თბილისი";
  $("#district").onchange = (e) => setDistrict(e.target.value);
  renderLocLabel();
}

// ზედა ზოლის მისამართი: არჩევა რუკაზე (როგორც შეკვეთისას); უბანი ფასისა და დროისთვის თავისით ირჩევა
function setDistrict(d) {
  state.district = d; localStorage.setItem("district", d);
  $("#district").value = d; $("#fromDistrict").value = d;
  state.venue ? openVenue(state.venue.id) : loadVenues(); renderCart();
}
function renderLocLabel() {
  const a = lastAddress();
  byId("locLabel").textContent = a.street ? formatAddressLine(a) : `${state.district} · აირჩიე რუკაზე`;
}
byId("locBtn").onclick = () => {
  if (typeof L === "undefined") { toast("რუკა ვერ ჩაიტვირთა. შეამოწმე ინტერნეტი."); return; }
  const a = lastAddress();
  MapPicker.open({ point: a.lat != null ? { lat: a.lat, lng: a.lng } : null, query: "" }, (r) => {
    const addr = r.address || {};
    const keep = lastAddress();
    localStorage.setItem("lastAddress", JSON.stringify({ ...keep,
      city: addr.city || keep.city || "თბილისი", street: addr.street || "", house_number: addr.house_number || "",
      lat: Math.round(r.lat * 1e6) / 1e6, lng: Math.round(r.lng * 1e6) / 1e6 }));
    const d = nearestDistrict(r.lat, r.lng);
    renderLocLabel();
    if (d) setDistrict(d);
    toast(addr.street ? `მისამართი: ${formatAddressLine(addr)}` : "წერტილი შენახულია; ქუჩას შეკვეთისას ჩაწერ.");
  });
};

// ---------- მიტანა ----------
async function loadVenues() {
  const p = new URLSearchParams({ district: state.district });
  if (state.kind) p.set("kind", state.kind);
  if (state.q) p.set("q", state.q);
  const { venues, kinds } = await api(`/api/venues?${p}`);
  $("#kinds").innerHTML = [["", "ყველა"], ...Object.entries(kinds)].map(([k, v]) =>
    `<button data-kind="${k}" class="${k === state.kind ? "active" : ""}">${esc(v)}</button>`).join("");
  $("#kinds").querySelectorAll("button").forEach((b) => b.onclick = () => { state.kind = b.dataset.kind; loadVenues(); });
  $("#venues").innerHTML = venues.length ? venues.map((v) => `
    <div class="venue ${v.is_open ? "" : "closed"}" data-id="${v.id}">
      <div class="pic">${esc(v.emoji)}</div>
      <div class="body">
        <h3>${esc(v.name)}</h3>
        <div class="meta"><span>⭐ ${v.rating}</span><span>${esc(v.cuisine)}</span>
          <span>🛵 მიტანა ${v.delivery_percent}%</span><span>⏱ ${v.eta_minutes} წთ</span></div>
        ${v.is_open ? "" : '<span class="badge bad">დაკეტილია</span>'}
      </div>
    </div>`).join("") : '<p class="muted">ვერაფერი ვიპოვე. სცადეთ სხვა სიტყვა.</p>';
  $("#venues").querySelectorAll(".venue").forEach((el) => el.onclick = () => openVenue(+el.dataset.id));
  $("#venues").classList.remove("hidden"); $("#kinds").classList.remove("hidden"); $(".hero").classList.remove("hidden");
  $("#venueView").classList.add("hidden");
}
let searchT;
$("#search").oninput = (e) => { clearTimeout(searchT); searchT = setTimeout(() => { state.q = e.target.value.trim(); loadVenues(); }, 250); };

async function openVenue(id) {
  const { venue, menu } = await api(`/api/venues/${id}?district=${encodeURIComponent(state.district)}`);
  state.venue = venue;
  const sections = {};
  menu.forEach((m) => (sections[m.section] ||= []).push(m));
  $("#venueView").innerHTML = `
    <button class="back" id="back">← ყველა ადგილი</button>
    <div class="venue-head"><div class="pic">${esc(venue.emoji)}</div><div>
      <h2>${esc(venue.name)}</h2>
      <div class="muted">⭐ ${venue.rating} · ${esc(venue.cuisine)} · ${esc(venue.district)} · მიტანა შეკვეთის ${venue.delivery_percent}% · ~${venue.eta_minutes} წთ</div>
      <div class="muted">მინიმალური შეკვეთა: ${gel(venue.min_order_minor)}</div>
      ${venue.is_open ? "" : '<span class="badge bad">ახლა დაკეტილია</span>'}
    </div></div>
    ${Object.entries(sections).map(([s, items]) => `<h3 class="section-title">${esc(s)}</h3><div class="menu">${items.map((m) => `
      <div class="item"><div><b>${esc(m.name)}</b><span class="muted">${esc(m.description)}</span>
        <div class="price">${gel(m.price_minor)}</div></div>
        ${m.is_available && venue.is_open ? `<button class="add" data-id="${m.id}">+</button>` : '<span class="badge warn">არ არის</span>'}
      </div>`).join("")}</div>`).join("")}`;
  $("#back").onclick = () => { state.venue = null; loadVenues(); };
  $("#venueView").querySelectorAll(".add").forEach((b) => b.onclick = () => addToCart(menu.find((m) => m.id === +b.dataset.id)));
  ["#venues", "#kinds", ".hero"].forEach((s) => $(s).classList.add("hidden"));
  $("#venueView").classList.remove("hidden");
  window.scrollTo({ top: 0 });
}

function addToCart(item) {
  if (state.cart.length && state.cart[0].venue_id !== state.venue.id) {
    if (!confirm("კალათაში სხვა ადგილის პროდუქტებია. გავასუფთაოთ?")) return;
    state.cart = [];
  }
  const line = state.cart.find((l) => l.item_id === item.id);
  line ? line.quantity++ : state.cart.push({ item_id: item.id, name: item.name, price: item.price_minor, quantity: 1,
    venue_id: state.venue.id, venue_name: state.venue.name });
  renderCart();
}

async function renderCart() {
  const box = $("#cart");
  if (!state.cart.length) { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  let q = null;
  try {
    q = await api("/api/food/quote", { method: "POST", body: { venue_id: state.cart[0].venue_id, district: state.district,
      items: state.cart.map((l) => ({ item_id: l.item_id, quantity: l.quantity })) } });
  } catch (e) { toast(e.message); }
  box.innerHTML = `<h3>🛍️ ${esc(state.cart[0].venue_name)}</h3>
    ${state.cart.map((l, i) => `<div class="cart-line"><span>${esc(l.name)}</span>
      <span class="qty"><button data-i="${i}" data-d="-1">−</button>${l.quantity}<button data-i="${i}" data-d="1">+</button></span>
      <span>${gel(l.price * l.quantity)}</span></div>`).join("")}
    ${q ? `<div class="totals"><div><span>პროდუქტები</span><span>${gel(q.subtotal_minor)}</span></div>
      <div><span>მიტანა (${q.delivery_percent}%)</span><span>${gel(q.delivery_fee_minor)}</span></div>
      <div class="sum"><span>ჯამი</span><span>${gel(q.total_minor)}</span></div>
      <div class="muted">⏱ დაახლოებით ${q.eta_minutes} წუთში</div>
      ${q.min_order_ok ? "" : `<div class="error">მინიმალური შეკვეთა: ${gel(q.venue.min_order_minor)}</div>`}</div>` : ""}
    <button class="primary" id="checkout" ${q && q.min_order_ok ? "" : "disabled"}>შეკვეთა</button>`;
  box.querySelectorAll(".qty button").forEach((b) => b.onclick = () => {
    const l = state.cart[+b.dataset.i]; l.quantity += +b.dataset.d;
    if (l.quantity <= 0) state.cart.splice(+b.dataset.i, 1);
    renderCart();
  });
  const btn = $("#checkout"); if (btn) btn.onclick = () => needLogin(checkoutModal) && checkoutModal();
}

function cardFields() {
  return `<div id="cardBox" class="form">
    <input name="number" placeholder="ბარათის ნომერი" inputmode="numeric" autocomplete="cc-number">
    <div class="row"><input name="expiry" placeholder="MM/YY" autocomplete="cc-exp"><input name="cvc" placeholder="CVC" inputmode="numeric" autocomplete="cc-csc"></div>
    <input name="holder" placeholder="მფლობელი (არასავალდებულო)" autocomplete="cc-name">
    <div class="muted">სატესტო: 4111 1111 1111 1111 გადის · 4000 0000 0000 0002 უარყოფილია</div>
  </div>`;
}
function payToggle(form) {
  let method = "card";
  form.querySelectorAll(".pay-choice button").forEach((b) => b.onclick = () => {
    method = b.dataset.m;
    form.querySelectorAll(".pay-choice button").forEach((x) => x.classList.toggle("sel", x === b));
    form.querySelector("#cardBox").classList.toggle("hidden", method !== "card");
  });
  return () => method;
}
function cardFrom(f) { return { number: f.number, expiry: f.expiry, cvc: f.cvc, holder: f.holder || "" }; }

// ---------- გადახდა: მისამართი „ყველაფრის“ ფორმით (my-store/index.html) ----------
const CITIES = ["თბილისი", "რუსთავი", "მცხეთა", "ბათუმი", "ქუთაისი", "გორი", "თელავი"];
const REQUIRED = { customerName: "ჩაწერე სახელი", phoneNumber: "ჩაწერე ტელეფონი", city: "ჩაწერე ქალაქი",
  street: "ჩაწერე ქუჩა", houseNumber: "ჩაწერე ნომერი" };
let picked = null; // რუკიდან/GPS-დან არჩეული წერტილი

function lastAddress() { try { return JSON.parse(localStorage.getItem("lastAddress") || "{}"); } catch { return {}; } }

async function checkoutModal() {
  let q;
  try {
    q = await api("/api/food/quote", { method: "POST", body: { venue_id: state.cart[0].venue_id, district: state.district,
      items: state.cart.map((l) => ({ item_id: l.item_id, quantity: l.quantity })) } });
  } catch (e) { toast(e.message); return; }
  const last = lastAddress();
  picked = last.lat != null ? { lat: last.lat, lng: last.lng } : null;
  modal(`<h2>შეკვეთის გაფორმება</h2>
    <form class="form" id="coForm" novalidate>
      <fieldset><legend>საკონტაქტო</legend>
        <div class="field"><label>სახელი <span class="req">*</span></label>
          <input id="customerName" name="name" autocomplete="name" value="${esc(last.name || state.user?.name || "")}"></div>
        <div class="field"><label>ტელეფონი <span class="req">*</span></label>
          <div class="phone-row"><select id="phoneCode"><option value="+995">🇬🇪 +995</option><option value="+374">🇦🇲 +374</option>
            <option value="+994">🇦🇿 +994</option><option value="+90">🇹🇷 +90</option></select>
          <input id="phoneNumber" type="tel" inputmode="tel" autocomplete="tel-national" placeholder="555 12 34 56" value="${esc(last.phone || "")}"></div></div>
      </fieldset>
      <fieldset><legend>მიტანის მისამართი</legend>
        <div class="location-buttons"><button type="button" class="ghost" id="pickOnMap">🗺️ რუკაზე არჩევა</button>
          <button type="button" class="ghost" id="useMyLocation">🎯 ჩემი მდებარეობა</button></div>
        <p class="location-message" id="locMsg" aria-live="polite">${picked ? "📍 წინა მისამართის წერტილი შენახულია." : ""}</p>
        <div class="field"><label>ქალაქი <span class="req">*</span></label>
          <input id="city" list="cityOptions" value="${esc(last.city || "თბილისი")}" autocomplete="address-level2">
          <datalist id="cityOptions">${CITIES.map((c) => `<option value="${c}">`).join("")}</datalist></div>
        <div class="field-row">
          <div class="field"><label>ქუჩა <span class="req">*</span></label>
            <input id="street" autocomplete="address-line1" placeholder="მაგ. ჭავჭავაძის გამზირი" value="${esc(last.street || "")}"></div>
          <div class="field"><label>ნომერი <span class="req">*</span></label>
            <input id="houseNumber" placeholder="12ა" value="${esc(last.house_number || "")}"></div>
        </div>
        <div class="field"><label>აღწერა <span class="muted">(არასავალდებულო)</span></label>
          <textarea id="addressDetails" rows="2" maxlength="300" placeholder="სადარბაზო, სართული, ბინა, ორიენტირი…">${esc(last.details || "")}</textarea></div>
        <div class="field"><label>კარის კოდი <span class="muted">(არასავალდებულო)</span></label>
          <input id="doorCode" maxlength="20" autocomplete="off" placeholder="მაგ. 1234#"></div>
        <div class="field"><label>კომენტარი კურიერს <span class="muted">(არასავალდებულო)</span></label>
          <input id="courierNote" maxlength="300" placeholder="მაგ. დამირეკეთ მისვლისას"></div>
        <div class="muted">უბანი მიტანის დროისთვის: <b>${esc(state.district)}</b> (რუკიდან თავისით ირჩევა)</div>
      </fieldset>
      <fieldset><legend>გადახდა</legend>
        <div class="pay-choice"><button type="button" data-m="card" class="sel">💳 ბარათით</button><button type="button" data-m="cash">💵 ნაღდით კურიერთან</button></div>
        ${cardFields()}
      </fieldset>
      <fieldset><legend>შეკვეთა · ${esc(q.venue.name)}</legend>
        <div class="summary">
          ${q.lines.map((l) => `<div><span>${esc(l.name)} × ${l.quantity}</span><span>${gel(l.line_total_minor)}</span></div>`).join("")}
          <div><span>პროდუქტები</span><span>${gel(q.subtotal_minor)}</span></div>
          <div class="fee"><span>🛵 მიტანა (${q.delivery_percent}%)</span><span>${gel(q.delivery_fee_minor)}</span></div>
          <div class="sum"><span>გადასახდელი</span><span>${gel(q.total_minor)}</span></div>
          <div class="muted">⏱ დაახლოებით ${q.eta_minutes} წუთში</div>
        </div>
      </fieldset>
      <div class="error" id="coErr"></div>
      <button class="primary">${gel(q.total_minor)} · შეკვეთის დადასტურება</button>
    </form>`);
  $("#modalBox").classList.add("wide");
  const form = $("#coForm"); const method = payToggle(form);
  const locMsg = (t, kind = "") => { const m = byId("locMsg"); m.textContent = t; m.className = `location-message ${kind}`; };
  const apply = (r) => {
    picked = { lat: Math.round(r.lat * 1e6) / 1e6, lng: Math.round(r.lng * 1e6) / 1e6 };
    const near = nearestDistrict(r.lat, r.lng);
    if (near && near !== state.district) setDistrict(near);
    const a = r.address;
    if (!a) { locMsg("📍 წერტილი შენახულია, მაგრამ მისამართი ვერ ამოვიცანი. შეავსე ველები ხელით.", "warn"); return; }
    if (a.city) byId("city").value = a.city;
    byId("street").value = a.street; byId("houseNumber").value = a.house_number;
    if (!a.street) locMsg("📍 წერტილი შენახულია. ქუჩა ვერ ამოვიცანი, ჩაწერე ხელით.", "warn");
    else if (!a.house_number) { locMsg("📍 მისამართი შეივსო, მაგრამ ნომერი ვერ მოიძებნა. ჩაწერე ხელით.", "warn"); byId("houseNumber").focus(); }
    else locMsg("📍 მისამართი შეივსო. შეამოწმე და საჭიროებისას დააზუსტე.", "success");
  };
  byId("pickOnMap").onclick = () => {
    if (typeof L === "undefined") { locMsg("რუკა ვერ ჩაიტვირთა. შეავსე მისამართი ხელით.", "warn"); return; }
    const typed = byId("street").value.trim() ? formatAddressLine({ city: byId("city").value.trim(),
      street: byId("street").value.trim(), house_number: byId("houseNumber").value.trim() }) : "";
    MapPicker.open({ point: picked, query: typed }, apply);
  };
  byId("useMyLocation").onclick = async (e) => {
    e.target.disabled = true; locMsg("ვადგენ შენს მდებარეობას…");
    try {
      const pos = await getCurrentPosition(); locMsg("ვეძებ მისამართს…");
      let address = null; try { address = await reverseGeocode(pos.lat, pos.lng); } catch { /* კოორდინატები მაინც გამოგვადგება */ }
      apply({ ...pos, address });
    } catch (err) { locMsg(geolocationErrorText(err), "warn"); }
    finally { e.target.disabled = false; }
  };
  ["city", "street"].forEach((id) => byId(id).addEventListener("input", () => { picked = null; }));
  form.onsubmit = async (e) => {
    e.preventDefault();
    let bad = null;
    for (const [id, msg] of Object.entries(REQUIRED)) {
      const ok = byId(id).value.trim().length > 0;
      ok ? byId(id).removeAttribute("aria-invalid") : byId(id).setAttribute("aria-invalid", "true");
      if (!ok && !bad) bad = msg;
    }
    if (bad) { $("#coErr").textContent = bad; return; }
    const f = Object.fromEntries(new FormData(form));
    const address = { city: byId("city").value.trim(), street: byId("street").value.trim(),
      house_number: byId("houseNumber").value.trim(), details: byId("addressDetails").value.trim(),
      door_code: byId("doorCode").value.trim(), lat: picked?.lat ?? null, lng: picked?.lng ?? null };
    const contact = { name: byId("customerName").value.trim(), phone: `${byId("phoneCode").value} ${byId("phoneNumber").value.trim()}` };
    const body = { venue_id: state.cart[0].venue_id, district: state.district, contact, address,
      note: byId("courierNote").value.trim(), items: state.cart.map((l) => ({ item_id: l.item_id, quantity: l.quantity })),
      payment_method: method(), card: method() === "card" ? cardFrom(f) : null };
    try {
      const { order } = await api("/api/food/orders", { method: "POST", body });
      // კარის კოდს არ ვიმახსოვრებთ
      localStorage.setItem("lastAddress", JSON.stringify({ name: contact.name, phone: byId("phoneNumber").value.trim(),
        city: address.city, street: address.street, house_number: address.house_number, details: address.details,
        lat: address.lat, lng: address.lng }));
      closeModal(); renderLocLabel();
      state.cart = []; renderCart(); toast(`შეკვეთა ${order.number} მიღებულია!`); showTab("orders");
    } catch (err) { $("#coErr").textContent = err.message; }
  };
}

// ---------- ტაქსი ----------
const RIDE_ICON = { economy: "🚗", comfort: "🚘", xl: "🚐" };
const ridePts = { from: null, to: null }; // რუკიდან/GPS-დან არჩეული წერტილები

function rideMsg(k, t, kind = "") { const m = byId(`${k}Msg`); m.textContent = t; m.className = `location-message ${kind}`; }
function nearestDistrict(lat, lng) {
  // უბნის ცენტრი, რომელიც ყველაზე ახლოსაა (ფასისთვის); server/geo.py-ის კოორდინატები
  let best = null, bestD = Infinity;
  for (const [name, [la, lo]] of Object.entries(DISTRICT_CENTERS)) {
    const d = (la - lat) ** 2 + ((lo - lng) * Math.cos(lat * Math.PI / 180)) ** 2;
    if (d < bestD) { bestD = d; best = name; }
  }
  return best;
}
function applyRidePoint(k, r) {
  ridePts[k] = { lat: Math.round(r.lat * 1e6) / 1e6, lng: Math.round(r.lng * 1e6) / 1e6 };
  const d = nearestDistrict(r.lat, r.lng); if (d) byId(`${k}District`).value = d;
  const a = r.address;
  if (!a) { rideMsg(k, "📍 წერტილი შენახულია, მისამართი ვერ ამოვიცანი. შეავსე ხელით.", "warn"); return; }
  if (a.city) byId(`${k}City`).value = a.city;
  byId(`${k}Street`).value = a.street; byId(`${k}House`).value = a.house_number;
  rideMsg(k, a.street ? "📍 მისამართი შეივსო. შეამოწმე." : "📍 წერტილი შენახულია. ქუჩა ჩაწერე ხელით.", a.street ? "success" : "warn");
  state.ride.quote = null; $("#taxiOptions").innerHTML = "";
}
document.querySelectorAll("[data-map]").forEach((b) => b.onclick = () => {
  const k = b.dataset.map;
  if (typeof L === "undefined") { rideMsg(k, "რუკა ვერ ჩაიტვირთა. შეავსე ხელით.", "warn"); return; }
  const typed = byId(`${k}Street`).value.trim() ? formatAddressLine({ city: byId(`${k}City`).value.trim(),
    street: byId(`${k}Street`).value.trim(), house_number: byId(`${k}House`).value.trim() }) : "";
  MapPicker.open({ point: ridePts[k], query: typed }, (r) => applyRidePoint(k, r));
});
document.querySelectorAll("[data-gps]").forEach((b) => b.onclick = async () => {
  const k = b.dataset.gps; b.disabled = true; rideMsg(k, "ვადგენ შენს მდებარეობას…");
  try {
    const pos = await getCurrentPosition(); rideMsg(k, "ვეძებ მისამართს…");
    let address = null; try { address = await reverseGeocode(pos.lat, pos.lng); } catch { /* წერტილი მაინც გამოგვადგება */ }
    applyRidePoint(k, { ...pos, address });
  } catch (err) { rideMsg(k, geolocationErrorText(err), "warn"); }
  finally { b.disabled = false; }
});
["from", "to"].forEach((k) => ["City", "Street"].forEach((f) => byId(`${k}${f}`).addEventListener("input", () => { ridePts[k] = null; })));
["fromDistrict", "toDistrict"].forEach((id) => byId(id).addEventListener("change", () => { state.ride.quote = null; $("#taxiOptions").innerHTML = ""; }));
function ridePlace(k) {
  const street = [byId(`${k}Street`).value.trim(), byId(`${k}House`).value.trim()].filter(Boolean).join(" ");
  const city = byId(`${k}City`).value.trim();
  return street ? [street, city && city !== "თბილისი" ? city : ""].filter(Boolean).join(", ") : "";
}
$("#taxiQuote").onclick = async () => {
  try {
    const q = await api("/api/taxi/quote", { method: "POST", body: { from_district: $("#fromDistrict").value, to_district: $("#toDistrict").value } });
    state.ride.quote = q; renderRideOptions();
  } catch (e) { toast(e.message); }
};
function renderRideOptions() {
  const q = state.ride.quote;
  $("#taxiOptions").innerHTML = `<p class="muted">${q.distance_km} კმ · დაახლოებით ${q.minutes} წთ</p>
    ${q.options.map((o) => `<div class="ride-opt ${o.ride_class === state.ride.cls ? "sel" : ""}" data-c="${o.ride_class}">
      <div style="display:flex;align-items:center"><span class="icon">${RIDE_ICON[o.ride_class]}</span>
        <div><b>${esc(o.name)}</b><div class="muted">${o.seats} ადგილი · მოვა ~${o.pickup_minutes} წთ-ში</div></div></div>
      <b>${gel(o.fare_minor)}</b></div>`).join("")}
    <button class="primary" id="callTaxi" style="width:100%;margin-top:14px">ტაქსის გამოძახება</button>`;
  $("#taxiOptions").querySelectorAll(".ride-opt").forEach((el) => el.onclick = () => { state.ride.cls = el.dataset.c; renderRideOptions(); });
  $("#callTaxi").onclick = () => needLogin(rideModal) && rideModal();
}
function rideModal() {
  const from = ridePlace("from"), to = ridePlace("to");
  ["from", "to"].forEach((k) => byId(`${k}Street`).toggleAttribute("aria-invalid", ridePlace(k).length < 3));
  if (from.length < 3 || to.length < 3) { toast("ჩაწერეთ ქუჩა საიდანაც და სადაც მიდიხართ (ან აირჩიეთ რუკაზე)."); return; }
  const opt = state.ride.quote.options.find((o) => o.ride_class === state.ride.cls);
  modal(`<h2>${RIDE_ICON[opt.ride_class]} ${esc(opt.name)} · ${gel(opt.fare_minor)}</h2>
    <p class="muted">${esc($("#fromDistrict").value)}, ${esc(from)} → ${esc($("#toDistrict").value)}, ${esc(to)}</p>
    <form class="form" id="rideForm">
      <div class="pay-choice"><button type="button" data-m="card" class="sel">💳 ბარათით</button><button type="button" data-m="cash">💵 ნაღდით მძღოლთან</button></div>
      ${cardFields()}
      <div class="error" id="rideErr"></div>
      <button class="primary">გამოძახება</button>
    </form>`);
  const form = $("#rideForm"); const method = payToggle(form);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    try {
      const { ride } = await api("/api/taxi/rides", { method: "POST", body: {
        from_district: $("#fromDistrict").value, from_street: from, to_district: $("#toDistrict").value, to_street: to,
        ride_class: state.ride.cls, payment_method: method(), card: method() === "card" ? cardFrom(f) : null,
        from_lat: ridePts.from?.lat ?? null, from_lng: ridePts.from?.lng ?? null,
        to_lat: ridePts.to?.lat ?? null, to_lng: ridePts.to?.lng ?? null, note: byId("rideNote").value.trim() } });
      closeModal(); toast("ტაქსი გამოძახებულია!"); trackRide(ride.id);
    } catch (err) { $("#rideErr").textContent = err.message; }
  };
}
async function trackRide(id) {
  clearInterval(state.poll);
  const draw = async () => {
    try {
      const { ride } = await api(`/api/taxi/rides/${id}`);
      $("#rideLive").classList.remove("hidden");
      $("#rideLive").innerHTML = `<h2>${RIDE_ICON[ride.ride_class]} ${esc(ride.status_ka)}</h2>${orderBody(ride)}`;
      bindCancel($("#rideLive"), () => draw());
      if (["completed", "cancelled"].includes(ride.status)) clearInterval(state.poll);
    } catch { clearInterval(state.poll); }
  };
  await draw(); state.poll = setInterval(draw, 4000);
}

// ---------- შეკვეთები ----------
function steps(o) {
  if (o.status === "cancelled") return '<span class="badge bad">გაუქმებულია</span>';
  const i = o.flow.indexOf(o.status);
  return `<div class="steps">${o.flow.map((_, k) => `<span class="${k <= i ? "on" : ""}"></span>`).join("")}</div>`;
}
const PAY_KA = { paid: "გადახდილია", cash_on_delivery: "ნაღდით კურიერთან", cash_to_driver: "ნაღდით მძღოლთან",
  refunded: "თანხა დაბრუნდა", partially_refunded: "დაბრუნდა (გაუქმების საფასურის გარდა)", not_required: "გადასახდელი არაა",
  cancel_fee_due: "გაუქმების საფასური მძღოლთან" };
function orderBody(o) {
  const pay = `${PAY_KA[o.payment_status] || esc(o.payment_status)}${o.card_last4 ? ` · ···· ${esc(o.card_last4)}` : ""}`;
  const what = o.type === "food"
    ? `<div class="muted">${o.items.map((i) => `${esc(i.name)} × ${i.quantity}`).join(", ")}</div>
       <div class="muted">📍 ${esc(formatAddressLine(o.address))}${o.address.details ? ` · ${esc(o.address.details)}` : ""} · ⏱ ~${o.eta_minutes} წთ</div>
       <div class="muted">🛵 მიტანა (${o.delivery_percent}%): ${gel(o.delivery_fee_minor)}</div>`
    : `<div class="muted">📍 ${esc(o.from.district)}, ${esc(o.from.street)} → ${esc(o.to.district)}, ${esc(o.to.street)} · ${o.distance_km} კმ</div>${o.note ? `<div class="muted">💬 ${esc(o.note)}</div>` : ""}
       ${o.driver ? `<div class="driver"><span class="ava">🧑‍✈️</span><div><b>${esc(o.driver.name)}</b> · ⭐ ${o.driver.rating}<div class="muted">${esc(o.driver.car)} · ${esc(o.driver.plate)}</div></div></div>` : ""}`;
  return `${steps(o)}${what}<div class="muted">💳 ${pay} · <b>${gel(o.total_minor)}</b></div>
    ${o.can_cancel ? `<button class="danger" style="margin-top:10px" data-cancel="${o.type}:${o.id}">გაუქმება</button>` : ""}`;
}
function bindCancel(root, after) {
  root.querySelectorAll("[data-cancel]").forEach((b) => b.onclick = async () => {
    const [type, id] = b.dataset.cancel.split(":");
    if (!confirm("ნამდვილად გავაუქმოთ?")) return;
    try {
      const r = await api(type === "food" ? `/api/food/orders/${id}/cancel` : `/api/taxi/rides/${id}/cancel`, { method: "POST" });
      toast(r.cancel_fee_minor ? `გაუქმდა · საფასური ${gel(r.cancel_fee_minor)}` : "გაუქმდა"); after();
    } catch (e) { toast(e.message); }
  });
}
async function loadOrders() {
  clearInterval(loadOrders.t);
  if (!state.user) { $("#orders").innerHTML = '<p class="muted">შეკვეთების სანახავად შედით ანგარიშზე.</p>'; return; }
  const draw = async () => {
    if ($("#tab-orders").classList.contains("hidden")) return clearInterval(loadOrders.t);
    const { orders } = await api("/api/my/orders");
    $("#orders").innerHTML = orders.length ? orders.map((o) => `<div class="order">
      <div class="order-head"><b>${o.type === "food" ? `${esc(o.venue.emoji)} ${esc(o.venue.name)}` : `${RIDE_ICON[o.ride_class]} ტაქსი · ${esc(o.ride_class_ka)}`}</b>
        <span class="badge">${esc(o.status_ka)}</span></div>
      <div class="muted">${esc(o.number)} · ${new Date(o.created_at).toLocaleString("ka-GE")}</div>
      ${orderBody(o)}</div>`).join("") : '<p class="muted">შეკვეთა ჯერ არ გაქვთ.</p>';
    bindCancel($("#orders"), draw);
  };
  await draw(); loadOrders.t = setInterval(draw, 5000);
}

// ---------- დაწყება ----------
(async () => { await loadMe(); await loadDistricts(); await loadVenues(); })();
