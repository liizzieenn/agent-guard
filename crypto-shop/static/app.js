const $ = (id) => document.getElementById(id);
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
  $("addrRow").hidden = !c || c.symbol !== "SOL";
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

$("coin").addEventListener("change", renderQuote);
$("gel").addEventListener("input", renderQuote);
$("market").addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (tr) { $("coin").value = tr.dataset.s; renderQuote(); $("gel").focus(); }
});

$("buyForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("buyBtn"), msg = $("msg");
  btn.disabled = true; msg.className = "msg"; msg.textContent = "მუშავდება…";
  try {
    const r = await api("/api/buy", { symbol: $("coin").value, gel: parseFloat($("gel").value),
      card_number: $("card").value, address: $("address").value.trim() || null });
    msg.className = "msg ok";
    msg.innerHTML = `✅ იყიდე ${r.amount} ${r.symbol}. ` +
      (r.explorer ? `<a href="${r.explorer}" target="_blank" rel="noopener">ნახე ტრანზაქცია</a>` : "შეკვეთა მიღებულია.") +
      (r.note ? `<br><span class="small">${esc(r.note)}</span>` : "");
  } catch (err) {
    msg.className = "msg err"; msg.textContent = err.message;
  } finally { btn.disabled = false; }
});

loadPrices().catch((e) => ($("liveBadge").textContent = e.message));
setInterval(() => loadPrices().catch(() => {}), 60000);
