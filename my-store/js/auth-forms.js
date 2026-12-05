// შესვლის და რეგისტრაციის ფორმა. გამოიყენება კალათაში (შეკვეთამდე) და account.html-ზე.

function mountAuthForms(container, { onSuccess, initialTab = "login" }) {
  container.innerHTML = `
    <div class="auth">
      <div class="tabs" role="tablist">
        <button type="button" role="tab" data-tab="login">შესვლა</button>
        <button type="button" role="tab" data-tab="register">რეგისტრაცია</button>
      </div>

      <form class="auth-form" data-form="login" novalidate>
        <div class="field">
          <label>ელფოსტა ან ტელეფონი</label>
          <input name="identifier" autocomplete="username" placeholder="name@mail.ge ან 555 12 34 56" required>
        </div>
        <div class="field">
          <label>პაროლი</label>
          <input name="password" type="password" autocomplete="current-password" required>
        </div>
        <p class="form-error" role="alert"></p>
        <button class="primary-button" type="submit">შესვლა</button>
      </form>

      <form class="auth-form" data-form="register" novalidate hidden>
        <div class="field">
          <label>სახელი და გვარი</label>
          <input name="name" autocomplete="name" required>
        </div>
        <div class="field">
          <label>ელფოსტა ან ტელეფონი</label>
          <input name="identifier" autocomplete="username" placeholder="name@mail.ge ან 555 12 34 56" required>
          <small class="muted">რომელიც გირჩევნია: ამით შეხვალ შემდეგ ჯერზე.</small>
        </div>
        <div class="field">
          <label>პაროლი <span class="optional">(მინიმუმ 8 სიმბოლო)</span></label>
          <input name="password" type="password" autocomplete="new-password" minlength="8" required>
        </div>
        <p class="form-error" role="alert"></p>
        <button class="primary-button" type="submit">რეგისტრაცია</button>
      </form>
    </div>`;

  const tabs = container.querySelectorAll("[data-tab]");
  const forms = container.querySelectorAll("[data-form]");

  function showTab(name) {
    tabs.forEach((tab) => tab.setAttribute("aria-selected", tab.dataset.tab === name));
    forms.forEach((form) => { form.hidden = form.dataset.form !== name; });
  }
  tabs.forEach((tab) => { tab.onclick = () => showTab(tab.dataset.tab); });
  showTab(initialTab);

  forms.forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = form.querySelector(".form-error");
      const button = form.querySelector("button[type=submit]");
      const values = Object.fromEntries(new FormData(form).entries());
      error.textContent = "";

      if (form.dataset.form === "register") {
        if ((values.name || "").trim().length < 2) return void (error.textContent = "შეიყვანე სახელი და გვარი.");
        if ((values.password || "").length < 8) return void (error.textContent = "პაროლი მინიმუმ 8 სიმბოლო უნდა იყოს.");
      }
      if (!(values.identifier || "").trim()) return void (error.textContent = "შეიყვანე ელფოსტა ან ტელეფონი.");

      button.disabled = true;
      try {
        const data = await api(`/api/auth/${form.dataset.form}`, { method: "POST", body: values });
        Session.apply(data);
        onSuccess(data);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        button.disabled = false;
      }
    });
  });

  const firstInput = container.querySelector("form:not([hidden]) input");
  if (firstInput) firstInput.focus();
}
