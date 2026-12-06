// შეკვეთის გაფორმება: შესვლა, საკონტაქტო ინფორმაცია, მისამართი, გადახდის ხერხი და გაგზავნა

const REQUIRED_FIELD_IDS = ["customerName", "phoneNumber", "city", "street", "houseNumber"];
const PANEL_TITLES = {
  cart: "თქვენი კალათა",
  auth: "შესვლა",
  checkout: "შეკვეთის გაფორმება",
  success: "შეკვეთა მიღებულია",
};

let currentPanelView = "cart";
let selectedCoordinates = null; // { lat, lng }: რუკიდან ან GPS-დან
let formPrefilled = false;

function showPanelView(view) {
  currentPanelView = view;
  ["cart", "auth", "checkout", "success"].forEach((name) => {
    $(name === "checkout" ? "checkoutForm" : name + "View").hidden = name !== view;
  });
  $("backToCartButton").hidden = !(view === "checkout" || view === "auth");
  $("panelTitle").textContent = PANEL_TITLES[view];
}

function startCheckout() {
  if (!getCartLines().length) return;
  if (!Session.user) {
    showPanelView("auth");
    mountAuthForms($("checkoutAuth"), {
      onSuccess: () => {
        formPrefilled = false;
        startCheckout();
        loadCatalog().then(renderCart); // გამომწერს სხვა ფასი და უფასო მიტანა აქვს
      },
    });
    return;
  }
  prefillForm();
  renderOrderSummary();
  $("formError").textContent = "";
  showPanelView("checkout");
  const firstEmpty = REQUIRED_FIELD_IDS.find((id) => !$(id).value.trim());
  $(firstEmpty || "customerName").focus();
}

function renderOrderSummary() {
  $("orderSummary").innerHTML = getCartLines()
    .map(({ product, quantity }) => {
      const line = quoteLineFor(product.id);
      const total = line ? line.total_minor : product.price_minor * quantity;
      const promo = line && line.discount_minor ? `<small class="discount">${escapeHtml(line.promotion_title)}</small>` : "";
      return `
        <div class="summary-line">
          <span>${quantity} × ${escapeHtml(product.name)} ${promo}</span>
          <span>${formatPrice(total)}</span>
        </div>`;
    })
    .join("");
}

// წინა შეკვეთის მისამართი და ანგარიშის მონაცემები (მხოლოდ ცარიელ ველებში)
function prefillForm() {
  if (formPrefilled || !Session.user) return;
  formPrefilled = true;
  const last = Session.lastAddress || {};
  const fill = (id, value) => { if (value && !$(id).value.trim()) $(id).value = value; };

  fill("customerName", last.customer_name || Session.user.name);
  const phone = last.phone || Session.user.phone || "";
  if (phone.startsWith("+995")) {
    $("phoneCountry").value = "+995";
    fill("phoneNumber", formatPhone(phone).replace("+995 ", ""));
  } else if (phone) {
    fill("phoneNumber", phone);
  }
  if (last.street) {
    $("city").value = last.city || $("city").value;
    fill("street", last.street);
    fill("houseNumber", last.house_number);
    fill("addressDetails", last.address_details);
    fill("doorCode", last.door_code);
    if (typeof last.lat === "number" && typeof last.lng === "number") {
      selectedCoordinates = { lat: last.lat, lng: last.lng };
      setLocationMessage("გამოყენებულია წინა შეკვეთის მისამართი. საჭიროებისას შეცვალე.");
    }
  }
}

// ---------- შეტყობინებები ----------

function setLocationMessage(text, tone = "info") {
  const message = $("locationMessage");
  message.textContent = text;
  message.dataset.tone = tone;
}

function setFieldError(fieldId, text) {
  const input = $(fieldId);
  const error = $(fieldId + "Error");
  if (error) error.textContent = text || "";
  if (text) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
}

// ---------- მისამართი რუკიდან ან GPS-დან ----------

function roundCoordinate(value) {
  return Math.round(value * 1e6) / 1e6;
}

// result: { lat, lng, address: { city, street, house_number } | null }
function applyPickedLocation(result) {
  selectedCoordinates = { lat: roundCoordinate(result.lat), lng: roundCoordinate(result.lng) };
  const address = result.address;

  if (!address) {
    setLocationMessage("წერტილი შენახულია, მაგრამ მისამართი ვერ ამოვიცანი. შეავსე ველები ხელით.", "warn");
    $("street").focus();
    return;
  }

  if (address.city) $("city").value = address.city;
  $("street").value = address.street;
  $("houseNumber").value = address.house_number;
  ["city", "street", "houseNumber"].forEach((id) => {
    if ($(id).value.trim()) setFieldError(id, "");
  });

  if (!address.street) {
    setLocationMessage("წერტილი შენახულია. ქუჩა ვერ ამოვიცანი, ჩაწერე ხელით.", "warn");
    $("street").focus();
  } else if (!address.house_number) {
    setLocationMessage("მისამართი შეივსო, მაგრამ ქუჩის ნომერი ვერ მოიძებნა. ჩაწერე ხელით.", "warn");
    $("houseNumber").focus();
  } else {
    setLocationMessage("მისამართი შეივსო. შეამოწმე და საჭიროებისას დააზუსტე.", "success");
  }
}

function openMapPicker() {
  if (typeof L === "undefined") {
    setLocationMessage("რუკა ვერ ჩაიტვირთა. შეამოწმე ინტერნეტი ან შეავსე მისამართი ხელით.", "warn");
    return;
  }
  const typedAddress = $("street").value.trim()
    ? formatAddressLine({
        city: $("city").value.trim(),
        street: $("street").value.trim(),
        house_number: $("houseNumber").value.trim(),
      })
    : "";
  MapPicker.open({ point: selectedCoordinates, query: typedAddress }, applyPickedLocation);
}

async function useMyLocation() {
  const button = $("useMyLocationButton");
  button.disabled = true;
  setLocationMessage("ვადგენ შენს მდებარეობას…");
  try {
    const position = await getCurrentPosition();
    setLocationMessage("ვეძებ მისამართს…");
    let address = null;
    try {
      address = await reverseGeocode(position.lat, position.lng);
    } catch {
      // მისამართი ვერ ვიპოვეთ, მაგრამ კოორდინატები მაინც გამოგვადგება
    }
    applyPickedLocation({ ...position, address });
  } catch (error) {
    setLocationMessage(geolocationErrorText(error), "warn");
  } finally {
    button.disabled = false;
  }
}

// ქალაქს ან ქუჩას თუ ხელით შეცვლის, ძველი წერტილი რუკაზე აღარ ემთხვევა
function forgetCoordinatesOnManualEdit() {
  if (!selectedCoordinates) return;
  selectedCoordinates = null;
  setLocationMessage("მისამართი ხელით შეიცვალა, ამიტომ რუკის წერტილი მოიხსნა. სურვილისამებრ ხელახლა აირჩიე რუკაზე.");
}

// ---------- შემოწმება ----------

function readPhone() {
  const countryCode = $("phoneCountry").value;
  let digits = $("phoneNumber").value.replace(/\D/g, "");

  if (countryCode === "+995") {
    if (digits.length === 12 && digits.startsWith("995")) digits = digits.slice(3);
    if (digits.startsWith("0")) digits = digits.slice(1);
    if (!/^5\d{8}$/.test(digits)) {
      return { error: "საქართველოს მობილური: 9 ციფრი, იწყება 5-ით (მაგ. 555 12 34 56)." };
    }
  } else if (digits.length < 6 || digits.length > 13) {
    return { error: "ტელეფონის ნომერი არასწორია." };
  }
  return { full: countryCode + digits };
}

function validateCheckout() {
  const errors = {};
  if ($("customerName").value.trim().length < 2) errors.customerName = "შეიყვანე სახელი და გვარი.";
  const phone = readPhone();
  if (phone.error) errors.phoneNumber = phone.error;
  if ($("city").value.trim().length < 2) errors.city = "შეიყვანე ქალაქი.";
  if ($("street").value.trim().length < 2) errors.street = "შეიყვანე ქუჩა.";
  if (!$("houseNumber").value.trim()) errors.houseNumber = "შეიყვანე ნომერი.";

  REQUIRED_FIELD_IDS.forEach((id) => setFieldError(id, errors[id]));
  return REQUIRED_FIELD_IDS.find((id) => errors[id]) || null;
}

// ---------- გაგზავნა ----------

function selectedPaymentMethod() {
  const checked = document.querySelector('input[name="paymentMethod"]:checked');
  return checked ? checked.value : "cash";
}

function updateSubmitLabel() {
  const method = selectedPaymentMethod();
  $("placeOrderButton").textContent = method === "card" ? "გადახდა ბარათით →"
    : method === "solana" ? "შეკვეთა და Solana-თი გადახდა →" : "შეკვეთის დადასტურება";
}

async function submitOrder(event) {
  event.preventDefault();
  $("formError").textContent = "";

  const firstInvalidField = validateCheckout();
  if (firstInvalidField) {
    $(firstInvalidField).focus();
    return;
  }
  const items = getCartItemsPayload();
  if (!items.length) {
    showPanelView("cart");
    return;
  }

  const button = $("placeOrderButton");
  button.disabled = true;
  try {
    const result = await api("/api/orders", {
      method: "POST",
      body: {
        items,
        payment_method: selectedPaymentMethod(),
        contact: { name: $("customerName").value.trim(), phone: readPhone().full },
        address: {
          city: $("city").value.trim(),
          street: $("street").value.trim(),
          house_number: $("houseNumber").value.trim(),
          details: $("addressDetails").value.trim(),
          door_code: $("doorCode").value.trim(),
          lat: selectedCoordinates ? selectedCoordinates.lat : null,
          lng: selectedCoordinates ? selectedCoordinates.lng : null,
        },
      },
    });
    clearCart();
    formPrefilled = false;
    Session.load(); // ახალი "ბოლო მისამართი"

    if (result.payment_url) {
      button.textContent = "გადამისამართება ბანკზე…";
      window.location.href = result.payment_url;
      return;
    }
    renderSuccess(result.order, result.payment_error);
    showPanelView("success");
  } catch (error) {
    if (error.status === 401) {
      Session.apply({ user: null, last_address: null });
      startCheckout();
      return;
    }
    $("formError").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

function renderSuccess(order, paymentError) {
  const paymentNote = paymentError
    ? `<p class="form-error">${escapeHtml(paymentError)} შეკვეთა შენახულია, გადახდა სცადე „ჩემი შეკვეთებიდან“.</p>`
    : "";
  $("successView").innerHTML = `
    <div class="success">
      <div class="success-icon ${paymentError ? "warn" : "ok"}"></div>
      <h3>შეკვეთა #${order.number} მიღებულია</h3>
      <p>გმადლობთ, ${escapeHtml(order.customer.name)}! კურიერი დაგიკავშირდება ნომერზე
        <b>${escapeHtml(formatPhone(order.customer.phone))}</b>.</p>
      ${paymentNote}
      <dl class="success-details">
        <dt>მისამართი</dt><dd>${escapeHtml(formatAddressLine(order.address))}</dd>
        ${order.address.details ? `<dt>აღწერა</dt><dd>${escapeHtml(order.address.details)}</dd>` : ""}
        ${order.discount_minor ? `<dt>ფასდაკლება</dt><dd class="discount">−${formatPrice(order.discount_minor)}</dd>` : ""}
        <dt>მიტანა</dt><dd>${order.delivery_fee_minor ? formatPrice(order.delivery_fee_minor) : `უფასო${order.member_order ? " (გამომწერი)" : ""}`}</dd>
        <dt>ჯამი</dt><dd>${formatPrice(order.total_minor)} · ${PAYMENT_METHOD_LABELS[order.payment_method]}</dd>
      </dl>
      ${solanaPayHtml(order)}
      <a class="secondary-button block" href="account.html">ჩემი შეკვეთები</a>
      <button type="button" class="primary-button" id="continueShoppingButton">მაღაზიაში დაბრუნება</button>
    </div>`;
  $("continueShoppingButton").onclick = () => {
    closeCart();
    showPanelView("cart");
  };
}

// ---------- ღილაკები და ველები ----------

$("goToCheckoutButton").onclick = startCheckout;
bindSolanaPay($("successView"), (order) => renderSuccess(order));
$("backToCartButton").onclick = () => showPanelView("cart");
$("checkoutForm").addEventListener("submit", submitOrder);
$("pickOnMapButton").onclick = openMapPicker;
$("useMyLocationButton").onclick = useMyLocation;
$("city").addEventListener("input", forgetCoordinatesOnManualEdit);
$("street").addEventListener("input", forgetCoordinatesOnManualEdit);
document.querySelectorAll('input[name="paymentMethod"]').forEach((radio) => {
  radio.addEventListener("change", updateSubmitLabel);
});
REQUIRED_FIELD_IDS.forEach((id) => {
  $(id).addEventListener("input", () => setFieldError(id, ""));
});
