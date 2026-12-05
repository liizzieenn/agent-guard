// ადმინ პანელის გაშვება: შემოწმება (მხოლოდ ადმინი), ჩანართები და ფანჯრების დახურვა

const TAB_LOADERS = {
  orders: loadAdminOrders,
  refunds: loadAdminRefunds,
  products: loadAdminProducts,
  promotions: loadAdminPromotions,
  customers: loadCustomers,
  membership: loadMembership,
};

function showTab(name) {
  document.querySelectorAll(".admin-tabs [data-tab]").forEach((tab) => {
    tab.setAttribute("aria-selected", tab.dataset.tab === name);
  });
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== name;
  });
  history.replaceState(null, "", "#" + name);
  TAB_LOADERS[name]();
  if (name === "orders" && ordersMap) setTimeout(() => ordersMap.invalidateSize(), 0);
}

async function startAdmin() {
  const user = await Session.load();
  if (!user || user.role !== "admin") {
    const gate = $("adminGate");
    gate.hidden = false;
    gate.innerHTML = user
      ? `<h1>წვდომა არ გაქვს</h1><p class="muted">ეს გვერდი მხოლოდ ადმინისთვისაა. შენ შესული ხარ როგორც ${escapeHtml(user.name)}.</p>
         <a class="primary-button inline" href="index.html">მაღაზიაში დაბრუნება</a>`
      : `<h1>ადმინ პანელი</h1><p class="muted">გასაგრძელებლად შედი ადმინის ანგარიშით.</p>
         <a class="primary-button inline" href="account.html?next=admin.html">შესვლა</a>`;
    return;
  }
  $("adminUser").textContent = "👤 " + user.name;
  $("adminApp").hidden = false;
  document.querySelectorAll(".admin-tabs [data-tab]").forEach((tab) => {
    tab.onclick = () => showTab(tab.dataset.tab);
  });
  const initial = location.hash.slice(1);
  showTab(TAB_LOADERS[initial] ? initial : "orders");
  if (initial !== "refunds") loadAdminRefunds(); // მოთხოვნების რაოდენობა ჩანართზე
}

// ფორმის ფანჯრები: × ან "გაუქმება" ან Escape
document.querySelectorAll("[data-close]").forEach((button) => {
  button.onclick = () => { button.closest(".modal").hidden = true; };
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") document.querySelectorAll(".modal").forEach((modal) => { modal.hidden = true; });
});

// ახალი შეკვეთები ყოველ 30 წამში (თუ ჩანართი ღიაა)
setInterval(() => {
  if (!document.hidden && !$("adminApp").hidden && !document.querySelector('[data-panel="orders"]').hidden) {
    loadAdminOrders();
  }
}, 30000);

startAdmin();
