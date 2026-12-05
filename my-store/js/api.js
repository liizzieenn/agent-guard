// სერვერთან საუბარი (/api) და შესული მომხმარებლის მდგომარეობა

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function api(path, { method = "GET", body, form } = {}) {
  const options = { method, credentials: "same-origin", headers: {} };
  if (form) {
    options.body = form; // FormData: ფოტოების ატვირთვა
  } else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError("სერვერთან კავშირი ვერ მოხერხდა. შეამოწმე ინტერნეტი.", 0);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "დაფიქსირდა შეცდომა. სცადე თავიდან.";
    throw new ApiError(detail, response.status);
  }
  return data;
}

const Session = {
  user: null,
  lastAddress: null,

  apply(data) {
    this.user = data.user;
    this.lastAddress = data.last_address;
    renderAccountLink();
  },

  async load() {
    try {
      this.apply(await api("/api/auth/me"));
    } catch {
      this.apply({ user: null, last_address: null });
    }
    return this.user;
  },

  async logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    this.apply({ user: null, last_address: null });
  },
};

// ზედა ზოლში: "შესვლა" ან მომხმარებლის სახელი; ადმინს დამატებით "ადმინი"
function renderAccountLink() {
  const link = $("accountLink");
  if (link) {
    const firstName = Session.user ? Session.user.name.split(" ")[0] : "";
    link.textContent = Session.user ? `👤 ${firstName}` : "შესვლა";
    link.title = Session.user ? "ჩემი შეკვეთები" : "შესვლა / რეგისტრაცია";
  }
  const adminLink = $("adminLink");
  if (adminLink) adminLink.hidden = !(Session.user && Session.user.role === "admin");
}
