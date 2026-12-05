// შეკვეთის გაფორმება: საკონტაქტო ინფორმაცია, მიტანის მისამართი, შემოწმება და შენახვა

const CUSTOMER_STORAGE_KEY = "store.customer"; // შემდეგ ჯერზე ფორმა თავისით შეივსება
const REQUIRED_FIELD_IDS = ["customerName", "phoneNumber", "city", "street", "houseNumber"];
const PANEL_TITLES = {
  cart: "თქვენი კალათა",
  checkout: "შეკვეთის გაფორმება",
  success: "შეკვეთა მიღებულია",
};

let currentPanelView = "cart";
let selectedCoordinates = null; // { lat, lng }: რუკიდან ან GPS-დან

function showPanelView(view) {
  currentPanelView = view;
  $("cartView").hidden = view !== "cart";
  $("checkoutForm").hidden = view !== "checkout";
  $("successView").hidden = view !== "success";
  $("backToCartButton").hidden = view !== "checkout";
  $("panelTitle").textContent = PANEL_TITLES[view];
}

function startCheckout() {
  if (!getCartLines().length) return;
  renderOrderSummary();
  $("formError").textContent = "";
  showPanelView("checkout");
  const firstEmpty = REQUIRED_FIELD_IDS.find((id) => !$(id).value.trim());
  $(firstEmpty || "customerName").focus();
}

function renderOrderSummary() {
  const rows = getCartLines()
    .map(({ product, quantity }) => `
      <div class="summary-line">
        <span>${quantity} × ${escapeHtml(product.name)}</span>
        <span>${formatPrice(product.price * quantity)}</span>
      </div>`)
    .join("");
  $("orderSummary").innerHTML = rows;
  $("checkoutTotal").textContent = formatPrice(getCartTotal());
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

// result: { lat, lng, address: { city, street, houseNumber } | null }
function applyPickedLocation(result) {
  selectedCoordinates = { lat: roundCoordinate(result.lat), lng: roundCoordinate(result.lng) };
  const address = result.address;

  if (!address) {
    setLocationMessage("📍 წერტილი შენახულია, მაგრამ მისამართი ვერ ამოვიცანი. შეავსე ველები ხელით.", "warn");
    $("street").focus();
    return;
  }

  if (address.city) $("city").value = address.city;
  $("street").value = address.street;
  $("houseNumber").value = address.houseNumber;
  ["city", "street", "houseNumber"].forEach((id) => {
    if ($(id).value.trim()) setFieldError(id, "");
  });

  if (!address.street) {
    setLocationMessage("📍 წერტილი შენახულია. ქუჩა ვერ ამოვიცანი, ჩაწერე ხელით.", "warn");
    $("street").focus();
  } else if (!address.houseNumber) {
    setLocationMessage("📍 მისამართი შეივსო, მაგრამ ქუჩის ნომერი ვერ მოიძებნა. ჩაწერე ხელით.", "warn");
    $("houseNumber").focus();
  } else {
    setLocationMessage("📍 მისამართი შეივსო. შეამოწმე და საჭიროებისას დააზუსტე.", "success");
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
        houseNumber: $("houseNumber").value.trim(),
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
  if (!$("city").value.trim()) errors.city = "შეიყვანე ქალაქი.";
  if (!$("street").value.trim()) errors.street = "შეიყვანე ქუჩა.";
  if (!$("houseNumber").value.trim()) errors.houseNumber = "შეიყვანე ნომერი.";

  REQUIRED_FIELD_IDS.forEach((id) => setFieldError(id, errors[id]));
  return REQUIRED_FIELD_IDS.find((id) => errors[id]) || null;
}

// ---------- შენახვა ----------

function readAddressFields() {
  return {
    city: $("city").value.trim(),
    street: $("street").value.trim(),
    houseNumber: $("houseNumber").value.trim(),
    details: $("addressDetails").value.trim(),
    doorCode: $("doorCode").value.trim(),
    lat: selectedCoordinates ? selectedCoordinates.lat : null,
    lng: selectedCoordinates ? selectedCoordinates.lng : null,
  };
}

function rememberCustomer() {
  writeJson(CUSTOMER_STORAGE_KEY, {
    name: $("customerName").value.trim(),
    phoneCountry: $("phoneCountry").value,
    phoneNumber: $("phoneNumber").value.trim(),
    address: readAddressFields(),
  });
}

function restoreCustomer() {
  const saved = readJson(CUSTOMER_STORAGE_KEY, null);
  if (!saved) return;
  $("customerName").value = saved.name || "";
  if (saved.phoneCountry) $("phoneCountry").value = saved.phoneCountry;
  $("phoneNumber").value = saved.phoneNumber || "";
  const address = saved.address || {};
  $("city").value = address.city || $("city").value;
  $("street").value = address.street || "";
  $("houseNumber").value = address.houseNumber || "";
  $("addressDetails").value = address.details || "";
  $("doorCode").value = address.doorCode || "";
  if (hasCoordinates(address)) {
    selectedCoordinates = { lat: address.lat, lng: address.lng };
    setLocationMessage("📍 გამოყენებულია წინა შეკვეთის მისამართი.");
  }
}

function submitOrder(event) {
  event.preventDefault();
  $("formError").textContent = "";

  const firstInvalidField = validateCheckout();
  if (firstInvalidField) {
    $(firstInvalidField).focus();
    return;
  }

  const lines = getCartLines();
  if (!lines.length) {
    showPanelView("cart");
    return;
  }

  let order;
  try {
    order = createOrder({
      customer: { name: $("customerName").value.trim(), phone: readPhone().full },
      address: readAddressFields(),
      items: lines.map(({ product, quantity }) => ({
        productId: product.id,
        name: product.name,
        price: product.price,
        quantity,
      })),
      total: getCartTotal(),
      paymentMethod: "მიტანისას",
    });
  } catch {
    $("formError").textContent = "შეკვეთა ვერ შეინახა. სცადე თავიდან ან დაგვირეკე.";
    return;
  }

  rememberCustomer();
  clearCart();
  renderSuccess(order);
  showPanelView("success");
}

function renderSuccess(order) {
  $("successView").innerHTML = `
    <div class="success">
      <div class="success-icon">✅</div>
      <h3>შეკვეთა #${order.number} მიღებულია</h3>
      <p>გმადლობთ, ${escapeHtml(order.customer.name)}! კურიერი დაგიკავშირდება ნომერზე
        <b>${escapeHtml(formatPhone(order.customer.phone))}</b>.</p>
      <dl class="success-details">
        <dt>მისამართი</dt><dd>${escapeHtml(formatAddressLine(order.address))}</dd>
        ${order.address.details ? `<dt>აღწერა</dt><dd>${escapeHtml(order.address.details)}</dd>` : ""}
        <dt>ჯამი</dt><dd>${formatPrice(order.total)} (გადახდა მიტანისას)</dd>
      </dl>
      <button type="button" class="primary-button" id="continueShoppingButton">მაღაზიაში დაბრუნება</button>
    </div>`;
  $("continueShoppingButton").onclick = () => {
    closeCart();
    showPanelView("cart");
  };
}

// ---------- ღილაკები და ველები ----------

$("goToCheckoutButton").onclick = startCheckout;
$("backToCartButton").onclick = () => showPanelView("cart");
$("checkoutForm").addEventListener("submit", submitOrder);
$("pickOnMapButton").onclick = openMapPicker;
$("useMyLocationButton").onclick = useMyLocation;
$("city").addEventListener("input", forgetCoordinatesOnManualEdit);
$("street").addEventListener("input", forgetCoordinatesOnManualEdit);
REQUIRED_FIELD_IDS.forEach((id) => {
  $(id).addEventListener("input", () => setFieldError(id, ""));
});
