// ადმინი: ყველა შეკვეთა/მგზავრობა, სტატუსის ხელით შეცვლა, ადგილის გახსნა/დაკეტვა.
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const gel = (m) => (m / 100).toFixed(2) + " ₾";
const LABELS = { accepted: "მიღებულია", preparing: "მზადდება", on_the_way: "კურიერი გზაშია", delivered: "მიტანილია",
  searching: "მძღოლს ვეძებთ", driver_assigned: "მძღოლი ნაპოვნია", arriving: "მძღოლი მოდის", in_ride: "გზაში",
  completed: "დასრულდა", cancelled: "გაუქმებულია" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "შეცდომა");
  return data;
}
function toast(t) { const el = $("#toast"); el.textContent = t; el.classList.remove("hidden"); setTimeout(() => el.classList.add("hidden"), 2500); }

async function loadOrders() {
  let orders;
  try { ({ orders } = await api("/api/admin/orders")); } catch (e) { $("#note").textContent = e.message; return; }
  $("#note").classList.add("hidden");
  $("#orders").innerHTML = `<table><tr><th>№</th><th>ტიპი</th><th>რა</th><th>სად</th><th>ჯამი</th><th>გადახდა</th><th>სტატუსი</th></tr>
    ${orders.map((o) => `<tr><td>${esc(o.number)}</td><td>${o.type === "food" ? "მიტანა" : "ტაქსი"}</td>
      <td>${o.type === "food" ? `${esc(o.venue.name)}: ${o.items.map((i) => `${esc(i.name)}×${i.quantity}`).join(", ")}`
        : `${esc(o.ride_class_ka)}${o.driver ? ` · ${esc(o.driver.name)}` : ""}`}</td>
      <td>${o.type === "food" ? `${esc(o.district)}, ${esc(o.street)}` : `${esc(o.from.district)} → ${esc(o.to.district)}`}</td>
      <td>${gel(o.total_minor)}</td><td>${esc(o.payment_status)}</td>
      <td><select data-k="${o.type}" data-id="${o.id}">${[...o.flow, "cancelled"].map((s) =>
        `<option value="${s}" ${s === o.status ? "selected" : ""}>${LABELS[s]}</option>`).join("")}</select></td></tr>`).join("")}</table>`;
  $("#orders").querySelectorAll("select").forEach((s) => s.onchange = async () => {
    await api(`/api/admin/${s.dataset.k}/${s.dataset.id}/status`, { method: "POST", body: { status: s.value } });
    toast("სტატუსი შეიცვალა");
  });
}
async function loadVenues() {
  const { venues } = await api("/api/venues");
  $("#venues").innerHTML = `<table><tr><th></th><th>ადგილი</th><th>უბანი</th><th>სტატუსი</th></tr>
    ${venues.map((v) => `<tr><td>${esc(v.emoji)}</td><td>${esc(v.name)}</td><td>${esc(v.district)}</td>
      <td><button class="${v.is_open ? "ghost" : "primary"}" data-id="${v.id}" data-open="${v.is_open ? 0 : 1}">${v.is_open ? "დაკეტვა" : "გახსნა"}</button></td></tr>`).join("")}</table>`;
  $("#venues").querySelectorAll("button").forEach((b) => b.onclick = async () => {
    try { await api(`/api/admin/venues/${b.dataset.id}`, { method: "POST", body: { is_open: b.dataset.open === "1" } }); loadVenues(); }
    catch (e) { toast(e.message); }
  });
}
loadOrders(); loadVenues(); setInterval(loadOrders, 8000);
