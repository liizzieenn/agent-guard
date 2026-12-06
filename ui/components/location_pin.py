"""Optional GPS pin. Browser GPS adapter imported from magazia@94a9f80:my-store/js/geocoding.js.

The browser shares a position only after the customer clicks and grants permission.
No automatic reverse geocoding; the user still provides the city, street and house.
"""
import math

import streamlit as st


JS = r"""
function getCurrentPosition() {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("unsupported"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => resolve({ lat: position.coords.latitude, lng: position.coords.longitude }),
      reject,
      { timeout: 10000, enableHighAccuracy: true, maximumAge: 60000 }
    );
  });
}

export default function({ parentElement, setStateValue }) {
  const button = parentElement.querySelector("button");
  const status = parentElement.querySelector("[role=status]");
  const clear = parentElement.querySelector("[data-clear]");
  let alive = true;
  button.onclick = async () => {
    button.disabled = true;
    status.textContent = "მდებარეობას ვადგენ…";
    try {
      const point = await getCurrentPosition();
      if (!alive) return;
      status.textContent = "წერტილი არჩეულია.";
      setStateValue("pin", point);
    } catch (error) {
      if (!alive) return;
      status.textContent = error?.code === 1
        ? "მდებარეობის ნებართვა არ მიგიციათ. მისამართი ხელითაც შეგიძლიათ შეავსოთ."
        : "მდებარეობა ვერ დადგინდა. მისამართი ხელით შეავსეთ.";
    } finally {
      if (alive) button.disabled = false;
    }
  };
  clear.onclick = () => {
    status.textContent = "წერტილი მოხსნილია.";
    setStateValue("pin", null);
  };
  return () => { alive = false; };
}
"""

picker = st.components.v2.component(
    "ag_delivery_pin",
    html="""<div class="ag-pin-tools"><button type="button">ჩემი მდებარეობის გამოყენება</button>
    <button type="button" data-clear>წერტილის მოხსნა</button><span role="status" aria-live="polite"></span></div>""",
    css=""".ag-pin-tools { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; }
    button { color:#171717; background:#fff; border:1px solid #ddd; border-radius:.5rem;
             padding:.5rem .7rem; font:inherit; cursor:pointer; }
    button:hover { background:#f2f2f2; } button:disabled { cursor:wait; opacity:.65; }
    [role=status] { color:#555; font-size:.88rem; }""",
    js=JS,
)


def pin_url(pin: object) -> str:
    if not isinstance(pin, dict):
        return ""
    lat, lng = pin.get("lat"), pin.get("lng")
    if not all(type(n) in (float, int) and math.isfinite(n) for n in (lat, lng)):
        return ""
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        return ""
    return f"https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lng:.5f}#map=18/{lat:.5f}/{lng:.5f}"


def location_pin() -> str:
    result = picker(key="delivery_pin", on_pin_change=lambda: None)
    url = pin_url(result.get("pin"))
    if url:
        st.caption("რუკის წერტილი მისამართთან ერთად შენახვისას დაემატება კურიერის შენიშვნას.")
        st.link_button("წერტილის ნახვა რუკაზე", url, icon=":material/map:")
    return url
