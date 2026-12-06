// ◎ Solana devnet-ით გადახდა (სატესტო ქსელი): მყიდველი SOL-ს თავისი საფულიდან აგზავნის მაღაზიის მისამართზე
// memo-თი, მერე ტრანზაქციის signature-ს აქ ჩასვამს და მაღაზია მას ქსელში ამოწმებს.

const LAMPORTS_PER_SOL = 1_000_000_000;

function solanaAmountText(lamports) {
  return `${(lamports / LAMPORTS_PER_SOL).toLocaleString("en-US", { maximumFractionDigits: 9 })} SOL`;
}

function solanaPayHtml(order) {
  const sol = order.solana;
  if (!sol) return "";
  if (sol.signature) {
    return `<p class="small">◎ გადახდილია Solana devnet-ზე · <a href="${escapeHtml(sol.explorer_url)}" target="_blank" rel="noopener">ტრანზაქცია</a></p>`;
  }
  if (order.status !== "awaiting_payment") return "";
  return `
    <div class="solana-pay" data-order="${order.id}">
      <p><b>◎ გადაიხადე Solana devnet-ზე</b> <small class="muted">(სატესტო ქსელი, ნამდვილი ფული არ მოძრაობს)</small></p>
      <dl class="success-details">
        <dt>თანხა</dt><dd><b>${solanaAmountText(sol.lamports)}</b> <small class="muted">(${sol.lamports} lamports)</small></dd>
        <dt>მისამართი</dt><dd><code class="break">${escapeHtml(sol.wallet)}</code></dd>
        <dt>Memo</dt><dd><code>${escapeHtml(sol.memo)}</code></dd>
      </dl>
      <p class="muted small">გაგზავნე ზუსტად ეს თანხა ამ მისამართზე და memo-ში ჩაწერე ზემოთ მოცემული ტექსტი (მაგ. Phantom-ით, Devnet ქსელზე).
        მერე აქ ჩასვი ტრანზაქციის signature.</p>
      <div class="field"><label>ტრანზაქციის signature<input data-role="signature" autocomplete="off" spellcheck="false"></label></div>
      <p class="form-error" data-role="solana-error"></p>
      <button type="button" class="primary-button inline" data-action="solana-confirm">გადახდის შემოწმება</button>
    </div>`;
}

// container-ში ღილაკზე დაჭერისას: სერვერი ამოწმებს ტრანზაქციას; წარმატებისას onPaid(order)
function bindSolanaPay(container, onPaid) {
  container.addEventListener("click", async (event) => {
    const button = event.target.closest('[data-action="solana-confirm"]');
    if (!button) return;
    event.stopPropagation();
    const box = button.closest(".solana-pay");
    const error = box.querySelector('[data-role="solana-error"]');
    error.textContent = "";
    const signature = box.querySelector('[data-role="signature"]').value.trim();
    if (!signature) {
      error.textContent = "ჩასვი ტრანზაქციის signature.";
      return;
    }
    button.disabled = true;
    try {
      const { order } = await api(`/api/orders/${box.dataset.order}/solana`, { method: "POST", body: { signature } });
      onPaid(order);
    } catch (err) {
      error.textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });
}
