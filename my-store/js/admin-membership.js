// ადმინი: მიტანის ფასი, გამოწერის პარამეტრები და გამომწერების სია

let adminSubscriptions = [];

async function loadMembership() {
  try {
    const [{ settings }, { subscriptions }] = await Promise.all([
      api("/api/admin/settings"), api("/api/admin/subscriptions"),
    ]);
    fillSettingsForm(settings);
    adminSubscriptions = subscriptions;
    renderSubscriptionTable();
  } catch (error) {
    $("settingsError").textContent = error.message;
  }
}

const minorToInput = (minor) => String(minor / 100);

function fillSettingsForm(settings) {
  $("stDeliveryFee").value = minorToInput(settings.delivery_fee_minor);
  $("stFreeFrom").value = minorToInput(settings.free_delivery_from_minor);
  $("stSubPrice").value = minorToInput(settings.subscription_price_minor);
  $("stSubEnabled").checked = settings.subscription_enabled;
  for (const [id, key] of SELLER_INPUTS) $(id).value = settings[key] || "";
}

const SELLER_INPUTS = [
  ["slName", "seller_name"], ["slTaxId", "seller_tax_id"], ["slAddress", "seller_address"],
  ["slPhone", "seller_phone"], ["slEmail", "seller_email"], ["slBank", "seller_bank"], ["slIban", "seller_iban"],
];

$("sellerForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("sellerError").textContent = "";
  $("sellerSaved").textContent = "";
  const body = Object.fromEntries(SELLER_INPUTS.map(([id, key]) => [key, $(id).value.trim()]));
  if (!body.seller_name) {
    $("sellerError").textContent = "მაღაზიის სახელი აუცილებელია.";
    return;
  }
  try {
    fillSettingsForm((await api("/api/admin/settings/seller", { method: "PUT", body })).settings);
    $("sellerSaved").textContent = "✓ შენახულია";
  } catch (error) {
    $("sellerError").textContent = error.message;
  }
});

function readAmount(id) {
  const value = Number($(id).value.replace(",", ".").trim() || "0");
  return Number.isFinite(value) ? value : NaN;
}

$("settingsForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("settingsError").textContent = "";
  $("settingsSaved").textContent = "";
  const body = {
    delivery_fee: readAmount("stDeliveryFee"),
    free_delivery_from: readAmount("stFreeFrom"),
    subscription_price: readAmount("stSubPrice"),
    subscription_enabled: $("stSubEnabled").checked,
  };
  if ([body.delivery_fee, body.free_delivery_from, body.subscription_price].some((n) => Number.isNaN(n) || n < 0)) {
    $("settingsError").textContent = "თანხები უნდა იყოს რიცხვები, მაგ. 5 ან 9.99.";
    return;
  }
  try {
    fillSettingsForm((await api("/api/admin/settings", { method: "PUT", body })).settings);
    $("settingsSaved").textContent = "✓ შენახულია";
  } catch (error) {
    $("settingsError").textContent = error.message;
  }
});

function subscriptionStateHtml(sub) {
  if (sub.is_member) {
    return sub.auto_renew
      ? '<span class="status-badge status-delivered">აქტიური</span>'
      : '<span class="status-badge status-confirmed">გაუქმდება ვადაზე</span>';
  }
  const cls = sub.status === "past_due" ? "awaiting_payment" : "cancelled";
  return `<span class="status-badge status-${cls}">${SUBSCRIPTION_STATUS_LABELS[sub.status] || sub.status}</span>`;
}

function renderSubscriptionTable() {
  const table = $("subscriptionTable");
  if (!adminSubscriptions.length) {
    table.innerHTML = '<tr><td class="empty">გამომწერები ჯერ არ არის.</td></tr>';
    return;
  }
  const active = adminSubscriptions.filter((s) => s.is_member).length;
  table.innerHTML = `
    <caption class="muted small">აქტიური: ${active} · სულ: ${adminSubscriptions.length}</caption>
    <thead><tr><th>მომხმარებელი</th><th>სტატუსი</th><th>ფასი</th><th>მოქმედებს</th><th>ბარათი</th><th>თვე</th><th>გადახდილი</th><th></th></tr></thead>
    <tbody>${adminSubscriptions.map((sub) => `
      <tr data-id="${sub.id}">
        <td>${escapeHtml(sub.user.name)}<div class="muted small">${escapeHtml(sub.user.email || formatPhone(sub.user.phone))}</div></td>
        <td>${subscriptionStateHtml(sub)}${sub.last_error ? `<div class="form-error small">${escapeHtml(sub.last_error)}</div>` : ""}</td>
        <td>${formatPrice(sub.price_minor)}</td>
        <td>${sub.current_period_end ? formatDate(sub.current_period_end) + "-მდე" : "—"}</td>
        <td>${escapeHtml(sub.card_mask ? sub.card_mask.slice(-8) : "—")}</td>
        <td>${sub.months}</td>
        <td>${formatPrice(sub.paid_minor)}</td>
        <td>${sub.is_member ? '<button type="button" class="small-button danger" data-action="refund-sub">თანხის დაბრუნება</button>' : ""}</td>
      </tr>`).join("")}</tbody>`;
}

$("subscriptionTable").addEventListener("click", async (event) => {
  const button = event.target.closest('[data-action="refund-sub"]');
  if (!button) return;
  const sub = adminSubscriptions.find((s) => String(s.id) === button.closest("tr").dataset.id);
  if (!confirm(`დავუბრუნო ${sub.user.name}-ს ბოლო თვის თანხა და გავაუქმო გამოწერა ახლავე?`)) return;
  button.disabled = true;
  try {
    const { refunded_minor } = await api(`/api/admin/subscriptions/${sub.id}/refund`, { method: "POST" });
    alert(`დაბრუნდა ${formatPrice(refunded_minor)}.`);
    await loadMembership();
  } catch (error) {
    button.disabled = false;
    alert(error.message);
  }
});

$("runRenewalsButton").onclick = async () => {
  $("runRenewalsResult").textContent = "…";
  try {
    const result = await api("/api/admin/subscriptions/run-renewals", { method: "POST" });
    $("runRenewalsResult").textContent = `განახლდა ${result.renewed}, ვერ ჩამოიჭრა ${result.failed}, დასრულდა ${result.expired}`;
    await loadMembership();
  } catch (error) {
    $("runRenewalsResult").textContent = error.message;
  }
};
