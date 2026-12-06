// ჩემი ანგარიში: შესვლა/რეგისტრაცია, შეკვეთები, გაუქმება, ხელახლა გადახდა, თანხის დაბრუნების მოთხოვნა

let myOrders = [];

async function showAccount() {
  const user = await Session.load();
  loadSubscription();
  $("guestView").hidden = Boolean(user);
  $("memberView").hidden = !user;
  if (!user) {
    mountAuthForms($("authForms"), {
      onSuccess: () => {
        const next = new URLSearchParams(location.search).get("next");
        if (next === "admin.html" && Session.user.role === "admin") location.href = "admin.html";
        else showAccount();
      },
    });
    return;
  }
  $("memberView").insertBefore($("subscription"), $("memberView").children[1]); // პროფილის შემდეგ
  $("profileName").textContent = user.name;
  $("profileContact").textContent = [user.email, formatPhone(user.phone)].filter(Boolean).join(" · ");
  await loadMyOrders();
}

async function loadMyOrders() {
  try {
    myOrders = (await api("/api/orders")).orders;
  } catch (error) {
    $("myOrders").innerHTML = `<div class="empty">${escapeHtml(error.message)}</div>`;
    return;
  }
  renderMyOrders();
}

function renderMyOrders() {
  const list = $("myOrders");
  if (!myOrders.length) {
    list.innerHTML = '<div class="empty">შეკვეთები ჯერ არ გაქვს. <a href="index.html">გადადი მაღაზიაში</a></div>';
    return;
  }
  list.innerHTML = myOrders.map(orderHtml).join("");
}

function orderHtml(order) {
  const items = order.items.map((item) => `
    <li>
      <span>${item.quantity} × ${escapeHtml(item.name)}
        ${item.promotion_title ? `<small class="discount">${escapeHtml(item.promotion_title)}</small>` : ""}
        ${item.refunded_quantity ? `<small class="muted">(${item.refunded_quantity} დაბრუნდა)</small>` : ""}
      </span>
      <span>${formatPrice(item.total_minor)}</span>
    </li>`).join("");

  const refunds = order.refund_requests.map((refund) => `
    <div class="refund-note refund-${refund.status}">
      <b>თანხის დაბრუნება ${formatPrice(refund.amount_minor)}: ${REFUND_STATUS_LABELS[refund.status] || refund.status}</b>
      <div class="muted small">${formatDateTime(refund.created_at)} · ${escapeHtml(refund.reason)}</div>
      ${refund.admin_note ? `<div class="small">მაღაზიის პასუხი: ${escapeHtml(refund.admin_note)}</div>` : ""}
    </div>`).join("");

  const actions = [
    order.can_pay ? `<button type="button" class="primary-button inline" data-action="pay">გადახდა</button>` : "",
    order.can_cancel ? `<button type="button" class="small-button danger" data-action="cancel">შეკვეთის გაუქმება</button>` : "",
    order.can_request_refund ? `<button type="button" class="small-button" data-action="refund">თანხის დაბრუნების მოთხოვნა</button>` : "",
    `<a class="small-button" href="/api/orders/${order.id}/invoice" target="_blank" rel="noopener">ინვოისი</a>`,
  ].join("");

  return `
    <article class="order-card account-order" data-id="${order.id}">
      <header class="order-card-header">
        <div><strong>#${order.number}</strong> <time class="muted">${formatDateTime(order.created_at)}</time></div>
        ${statusBadgeHtml(order.status)}
      </header>
      <div class="muted small">
        ${PAYMENT_METHOD_LABELS[order.payment_method]} · ${PAYMENT_STATUS_LABELS[order.payment_status] || order.payment_status}
      </div>
      <div class="small">${escapeHtml(formatAddressLine(order.address))}</div>
      <ul class="order-items">${items}</ul>
      <div class="order-totals">
        ${order.discount_minor ? `<span class="discount">ფასდაკლება −${formatPrice(order.discount_minor)}</span>` : ""}
        <span class="muted">მიტანა ${order.delivery_fee_minor ? formatPrice(order.delivery_fee_minor) : `უფასო${order.member_order ? " (გამომწერი)" : ""}`}</span>
        ${order.refunded_minor ? `<span>დაბრუნდა ${formatPrice(order.refunded_minor)}</span>` : ""}
        <b>${formatPrice(order.total_minor)}</b>
      </div>
      ${order.refund_deadline && order.can_request_refund ? `<p class="muted small">დაბრუნების მოთხოვნა შესაძლებელია ${formatDate(order.refund_deadline)}-მდე.</p>` : ""}
      ${refunds}
      <p class="form-error" data-role="error"></p>
      ${solanaPayHtml(order)}
      <div class="order-actions">${actions}</div>
      <form class="refund-form" data-role="refund-form" hidden></form>
    </article>`;
}

function refundFormHtml(order) {
  const rows = order.items
    .filter((item) => item.quantity > item.refunded_quantity)
    .map((item) => {
      const available = item.quantity - item.refunded_quantity;
      const options = Array.from({ length: available + 1 }, (_, n) => `<option value="${n}" ${n === available ? "selected" : ""}>${n}</option>`).join("");
      return `<label class="refund-row"><span>${escapeHtml(item.name)}</span>
        <select data-item-id="${item.id}" aria-label="რაოდენობა">${options}</select></label>`;
    }).join("");
  return `
    <h4>რომელი პროდუქტების დაბრუნება გინდა?</h4>
    ${rows}
    <div class="field">
      <label>მიზეზი</label>
      <textarea name="reason" rows="2" maxlength="500" placeholder="მაგ. ზომა არ მოერგო, დაზიანებული მოვიდა…" required></textarea>
    </div>
    <div class="order-actions">
      <button type="submit" class="primary-button inline">მოთხოვნის გაგზავნა</button>
      <button type="button" class="small-button" data-action="close-refund">გაუქმება</button>
    </div>`;
}

async function runOrderAction(card, action) {
  const order = myOrders.find((o) => String(o.id) === card.dataset.id);
  const error = card.querySelector('[data-role="error"]');
  error.textContent = "";
  try {
    if (action === "pay") {
      const { payment_url } = await api(`/api/orders/${order.id}/pay`, { method: "POST" });
      location.href = payment_url;
      return;
    }
    if (action === "cancel") {
      const refundText = order.payment_status === "paid" ? " ბარათით გადახდილი თანხა დაგიბრუნდება." : "";
      if (!confirm(`გავაუქმო შეკვეთა #${order.number}?${refundText}`)) return;
      await api(`/api/orders/${order.id}/cancel`, { method: "POST" });
      await loadMyOrders();
      return;
    }
    if (action === "refund") {
      const form = card.querySelector('[data-role="refund-form"]');
      form.innerHTML = refundFormHtml(order);
      form.hidden = false;
      form.querySelector("textarea").focus();
      return;
    }
    if (action === "close-refund") {
      card.querySelector('[data-role="refund-form"]').hidden = true;
    }
  } catch (err) {
    error.textContent = err.message;
  }
}

async function submitRefund(form) {
  const card = form.closest(".order-card");
  const error = card.querySelector('[data-role="error"]');
  const items = [...form.querySelectorAll("select[data-item-id]")]
    .map((select) => ({ item_id: Number(select.dataset.itemId), quantity: Number(select.value) }))
    .filter((item) => item.quantity > 0);
  const reason = form.querySelector("textarea").value.trim();
  error.textContent = "";
  if (!items.length) return void (error.textContent = "აირჩიე მინიმუმ ერთი პროდუქტი.");
  if (reason.length < 5) return void (error.textContent = "მოკლედ აღწერე მიზეზი.");
  try {
    await api(`/api/orders/${card.dataset.id}/refund-requests`, { method: "POST", body: { reason, items } });
    await loadMyOrders();
  } catch (err) {
    error.textContent = err.message;
  }
}

bindSolanaPay($("myOrders"), () => loadMyOrders());
$("myOrders").addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (button) runOrderAction(button.closest(".order-card"), button.dataset.action);
});
$("myOrders").addEventListener("submit", (event) => {
  event.preventDefault();
  submitRefund(event.target);
});
// ---------- გამოწერა ----------

let subscriptionState = null;

async function loadSubscription() {
  try {
    subscriptionState = await api("/api/subscription");
  } catch {
    return;
  }
  renderSubscription();
  if (location.hash === "#subscription") $("subscription").scrollIntoView({ block: "start" });
}

function subscriptionBenefitsHtml(sub, delivery) {
  return `
    <ul class="benefits">
      <li><b>უფასო მიტანა</b> ყველა შეკვეთაზე${delivery.fee_minor ? ` (ნაცვლად ${formatPrice(delivery.fee_minor)}-ისა)` : ""}</li>
      <li><b>სპეციალური ფასდაკლებები</b>, მხოლოდ გამომწერებისთვის</li>
      <li>გაუქმება ნებისმიერ დროს, ერთი ღილაკით</li>
    </ul>`;
}

function renderSubscription() {
  const box = $("subscription");
  const { subscription: sub, delivery } = subscriptionState;
  const loggedIn = Boolean(Session.user);
  if (!sub.enabled && !sub.is_member) {
    box.hidden = true;
    return;
  }
  box.hidden = false;
  box.classList.toggle("active", sub.is_member);
  const price = `${formatPrice(sub.price_minor)}/თვე`;
  let body;

  if (sub.is_member) {
    const until = formatDate(sub.current_period_end);
    body = `
      <div class="subscription-head"><h2>შენ გამომწერი ხარ</h2><span class="status-badge status-delivered">აქტიური</span></div>
      ${sub.auto_renew
        ? `<p>შემდეგი გადახდა: <b>${until}</b>, ${price}${sub.card_mask ? `, ბარათიდან ${escapeHtml(sub.card_mask.slice(-8))}` : ""}.</p>`
        : `<p>გამოწერა გაუქმებულია. უპირატესობები მოქმედებს <b>${until}</b>-მდე, ბარათიდან აღარაფერი ჩამოიჭრება.</p>`}
      ${sub.saved_minor ? `<p class="discount">გამოწერით უკვე დაზოგე ${formatPrice(sub.saved_minor)}.</p>` : ""}
      ${subscriptionBenefitsHtml(sub, delivery)}
      <div class="order-actions">
        ${sub.can_cancel ? '<button type="button" class="small-button danger" data-sub="cancel">გამოწერის გაუქმება</button>' : ""}
        ${sub.can_resume ? '<button type="button" class="primary-button inline" data-sub="resume">გამოწერის აღდგენა</button>' : ""}
      </div>`;
  } else {
    const warning = sub.status === "past_due"
      ? `<p class="form-error">ყოველთვიური გადახდა ვერ ჩამოიჭრა${sub.last_error ? ` (${escapeHtml(sub.last_error)})` : ""}. ჩვენ რამდენიმე დღე ისევ ვცდით, ან გამოიწერე სხვა ბარათით.</p>`
      : sub.status === "pending" && sub.last_error ? `<p class="form-error">წინა მცდელობა: ${escapeHtml(sub.last_error)}.</p>` : "";
    body = `
      <div class="subscription-head"><h2>გამოწერა</h2><span class="subscription-price">${price}</span></div>
      ${warning}
      ${subscriptionBenefitsHtml(sub, delivery)}
      <div class="order-actions">
        ${loggedIn
          ? `<button type="button" class="primary-button inline" data-sub="subscribe">გამოწერა: ${price} →</button>`
          : '<span class="muted">გამოსაწერად შედი ან დარეგისტრირდი ქვემოთ.</span>'}
      </div>
      <p class="muted small">გადახდა ბარათით, TBC-ის გვერდზე. ყოველ თვე თანხა ავტომატურად ჩამოიჭრება იმავე ბარათიდან.
        ბარათის მონაცემები ინახება ბანკში, ჩვენთან არა.</p>`;
  }
  box.innerHTML = `${body}<p class="form-error" data-role="sub-error"></p>`;
  renderProfileSubscription(sub, price);
}

// პროფილის ველში: გამომწერს სტატუსი, დანარჩენს ღილაკი, რომელიც გამოწერას პირდაპირ იწყებს
function renderProfileSubscription(sub, price) {
  const slot = $("profileSubscription");
  if (!slot) return;
  if (sub.is_member) {
    slot.innerHTML = `<span class="member-pill">გამომწერი · ${formatDate(sub.current_period_end)}-მდე</span>`;
  } else if (sub.enabled && Session.user) {
    slot.innerHTML = `<button type="button" class="primary-button inline" data-sub="subscribe">გამოწერა · ${price}</button>`;
  } else {
    slot.innerHTML = "";
  }
}

async function onSubscriptionClick(event) {
  const button = event.target.closest("[data-sub]");
  if (!button) return;
  const action = button.dataset.sub;
  const error = $("subscription").querySelector('[data-role="sub-error"]');
  error.textContent = "";
  if (action === "cancel") {
    const until = formatDate(subscriptionState.subscription.current_period_end);
    if (!confirm(`გავაუქმო გამოწერა? უპირატესობები დარჩება ${until}-მდე, შემდეგ ბარათიდან აღარაფერი ჩამოიჭრება.`)) return;
  }
  button.disabled = true;
  try {
    if (action === "subscribe") {
      location.href = (await api("/api/subscription", { method: "POST" })).payment_url;
      return;
    }
    subscriptionState = await api(`/api/subscription/${action}`, { method: "POST" });
    renderSubscription();
  } catch (err) {
    error.textContent = err.message;
    button.disabled = false;
    if (!$("subscription").contains(button)) alert(err.message); // პროფილის ღილაკი: შეცდომა მაშინვე ჩანს
  }
}
$("subscription").addEventListener("click", onSubscriptionClick);
$("profileSubscription").addEventListener("click", onSubscriptionClick);

$("logoutButton").onclick = async () => {
  await Session.logout();
  showAccount();
};

showAccount();
