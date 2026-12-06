const $ = (id) => document.getElementById(id);
let devnetQuote = null;
let market = { coins: [], fee_percent: 1.5 };

const gel = (n) => n.toLocaleString("ka-GE", { maximumFractionDigits: n < 10 ? 4 : 2 }) + " ₾";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "შეცდომა. შეამოწმე ველები.");
  return data;
}

function coin() { return market.coins.find((c) => c.symbol === $("coin").value); }

function renderQuote() {
  const c = coin(), amount = parseFloat($("gel").value);
  const devnet = $("paymentMethod").value === "devnet";
  $("addrRow").hidden = devnet || !c || c.symbol !== "SOL";
  $("cardRow").hidden = devnet;
  $("card").disabled = devnet;
  $("buyBtn").textContent = devnet ? "Devnet შეკვეთის მომზადება" : "ყიდვა";
  if (!c || !(amount > 0)) return ($("quote").textContent = "—");
  const net = amount * (1 - market.fee_percent / 100);
  $("quote").innerHTML = `მიიღებ ≈ <b>${(net / c.gel).toFixed(c.decimals)} ${c.symbol}</b><br>
    <span class="small muted">1 ${c.symbol} = ${gel(c.gel)} · საკომისიო ${market.fee_percent}%</span>`;
}

async function loadPrices() {
  market = await api("/api/prices");
  const sel = $("coin"), current = sel.value || "SOL";
  sel.innerHTML = market.coins.map((c) => `<option value="${c.symbol}">${c.name} (${c.symbol})</option>`).join("");
  sel.value = current;
  $("market").innerHTML = market.coins.map((c) => `<tr data-s="${c.symbol}"><td><b>${c.symbol}</b> <span class="muted small">${c.name}</span></td>
    <td>${gel(c.gel)}</td><td class="${c.change >= 0 ? "up" : "down"}">${c.change >= 0 ? "+" : ""}${c.change}%</td></tr>`).join("");
  $("liveBadge").textContent = market.live ? "● ლაივ ფასები" : "დემო ფასები (ინტერნეტი არ არის)";
  $("liveBadge").classList.toggle("live", market.live);
  renderQuote();
}

async function loadPortfolio() {
  const p = await api("/api/portfolio");
  $("holdings").innerHTML = p.holdings.length
    ? p.holdings.map((h) => `<div class="hold"><span>${h.amount} ${h.symbol}</span><span>${gel(h.value_gel)}</span></div>`).join("")
    : "ჯერ არაფერი გაქვს.";
  $("orders").innerHTML = p.orders.map((o) => `<li>${esc(o.created_at.replace("T", " ").slice(0, 16))} ·
    <b>${o.amount} ${o.symbol}</b> ${(o.gel_minor / 100).toFixed(2)} ₾-ად ·
    ${o.tx ? `<a href="https://explorer.solana.com/tx/${esc(o.tx)}?cluster=devnet" target="_blank" rel="noopener">devnet ტრანზაქცია</a>` : "შიდა ბალანსი"}
    ${o.note ? `<div class="small muted">${esc(o.note)}</div>` : ""}</li>`).join("");
}

function resetCheckout() {
  devnetQuote = null;
  $("devnetForm").hidden = true;
  $("devnetSignature").value = "";
  $("devnetMessage").textContent = "";
  renderQuote();
}

$("coin").addEventListener("change", resetCheckout);
$("gel").addEventListener("input", resetCheckout);
$("paymentMethod").addEventListener("change", resetCheckout);
$("market").addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (tr) { $("coin").value = tr.dataset.s; resetCheckout(); $("gel").focus(); }
});

$("buyForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("buyBtn"), msg = $("msg");
  btn.disabled = true; msg.className = "msg"; msg.textContent = "მუშავდება…";
  const symbol = $("coin").value, amount = $("gel").value, method = $("paymentMethod").value;
  try {
    if (method === "devnet") {
      const q = await api("/api/devnet/quote", { symbol, gel: amount });
      if ($("coin").value !== symbol || $("gel").value !== amount || $("paymentMethod").value !== method) {
        msg.textContent = ""; return;
      }
      devnetQuote = q;
      $("devnetWallet").value = q.wallet;
      $("devnetAmount").value = q.sol;
      $("devnetMemo").value = q.memo;
      $("devnetTerms").textContent = `პორტფელში ჩაირიცხება ${q.amount} ${q.symbol}.`;
      $("devnetExpiry").textContent = "გადახდა დაადასტურე " + new Date(1000 * q.expires_at).toLocaleTimeString("ka-GE") + "-მდე.";
      $("devnetMessage").textContent = "";
      $("devnetSignature").value = "";
      $("devnetForm").hidden = false;
      msg.textContent = "";
      return;
    }
    const r = await api("/api/buy", { symbol: $("coin").value, gel: parseFloat($("gel").value),
      card_number: $("card").value, address: $("address").value.trim() || null });
    msg.className = "msg ok";
    msg.innerHTML = `✅ იყიდე ${r.amount} ${r.symbol}. ` +
      (r.explorer ? `<a href="${r.explorer}" target="_blank" rel="noopener">ნახე ტრანზაქცია</a>` : "ჩაირიცხა შენს ბალანსზე.") +
      (r.note ? `<br><span class="small">${esc(r.note)}</span>` : "");
    loadPortfolio();
  } catch (err) {
    msg.className = "msg err"; msg.textContent = err.message;
  } finally { btn.disabled = false; }
});

$("devnetForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!devnetQuote) return;
  const q = devnetQuote, btn = $("devnetConfirm"), msg = $("devnetMessage");
  btn.disabled = true; msg.className = "msg"; msg.textContent = "Devnet ტრანზაქცია მოწმდება…";
  try {
    const r = await api("/api/devnet/quote/" + encodeURIComponent(q.id) + "/confirm",
      { signature: $("devnetSignature").value.trim() });
    await loadPortfolio().catch(() => {});
    if (devnetQuote !== q) return;
    devnetQuote = null;
    $("devnetForm").hidden = true;
    $("msg").className = "msg ok";
    $("msg").textContent = `გადახდა დადასტურდა. პორტფელში ჩაირიცხა ${r.amount} ${r.symbol}. `;
    const link = document.createElement("a");
    link.href = r.explorer; link.target = "_blank"; link.rel = "noopener";
    link.textContent = "ნახე Devnet ტრანზაქცია";
    $("msg").append(link);
  } catch (err) {
    if (devnetQuote === q) { msg.className = "msg err"; msg.textContent = err.message; }
  } finally { btn.disabled = false; }
});

loadPrices().catch((e) => ($("liveBadge").textContent = e.message));
loadPortfolio();
setInterval(() => loadPrices().catch(() => {}), 60000);
