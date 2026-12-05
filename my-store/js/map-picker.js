// "რუკაზე არჩევა": ფანჯარა რუკით. მომხმარებელი აჭერს რუკას ან გადაათრევს ნიშნულს,
// ჩვენ ვპოულობთ მისამართს და "არჩევაზე" ვაბრუნებთ { lat, lng, address }.

const MapPicker = (() => {
  let map = null;
  let marker = null;
  let selection = null;
  let onConfirm = null;
  let lookupCounter = 0; // ძველი პასუხები რომ ახალს არ გადაეწეროს

  function showPreview(text) {
    $("mapAddressPreview").textContent = text;
  }

  function ensureMap() {
    if (map) {
      map.invalidateSize();
      return;
    }
    map = L.map("mapCanvas").setView([TBILISI_CENTER.lat, TBILISI_CENTER.lng], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", (event) => placeMarker(event.latlng.lat, event.latlng.lng));
  }

  function placeMarker(lat, lng) {
    if (!marker) {
      marker = L.marker([lat, lng], { draggable: true }).addTo(map);
      marker.on("dragend", () => {
        const position = marker.getLatLng();
        lookUpAddress(position.lat, position.lng);
      });
    } else {
      marker.setLatLng([lat, lng]);
    }
    lookUpAddress(lat, lng);
  }

  function removeMarker() {
    if (marker) map.removeLayer(marker);
    marker = null;
  }

  async function lookUpAddress(lat, lng) {
    const lookupId = ++lookupCounter;
    selection = { lat, lng, address: null };
    $("confirmMapButton").disabled = true;
    showPreview("ვეძებ მისამართს…");
    try {
      const address = await reverseGeocode(lat, lng);
      if (lookupId !== lookupCounter) return;
      selection = { lat, lng, address };
      showPreview(formatAddressLine(address) || "მისამართი ვერ ამოვიცანი, მაგრამ წერტილს მაინც შევინახავთ.");
    } catch (error) {
      if (error.name === "AbortError" || lookupId !== lookupCounter) return;
      showPreview("მისამართი ვერ ამოვიცანი. შეგიძლია აირჩიო ეს წერტილი და ველები ხელით შეავსო.");
    }
    $("confirmMapButton").disabled = false;
  }

  async function locateMe() {
    const button = $("mapLocateButton");
    button.disabled = true;
    showPreview("ვადგენ შენს მდებარეობას…");
    try {
      const position = await getCurrentPosition();
      map.setView([position.lat, position.lng], 17);
      placeMarker(position.lat, position.lng);
    } catch (error) {
      showPreview(geolocationErrorText(error));
    } finally {
      button.disabled = false;
    }
  }

  // start: { point: {lat,lng} | null, query: "ტექსტური მისამართი" | "" }
  async function open(start, callback) {
    onConfirm = callback;
    selection = null;
    lookupCounter++;
    $("confirmMapButton").disabled = true;
    showPreview("დააჭირე რუკას შენი შენობის ადგილზე.");
    $("mapModal").hidden = false;
    ensureMap();

    if (start.point) {
      map.setView([start.point.lat, start.point.lng], 17);
      placeMarker(start.point.lat, start.point.lng);
      return;
    }

    removeMarker();
    map.setView([TBILISI_CENTER.lat, TBILISI_CENTER.lng], 13);
    if (start.query) {
      try {
        const found = await searchAddress(start.query);
        if (found && !isClosed() && !selection) map.setView([found.lat, found.lng], 17);
      } catch {
        // ძებნა თუ ვერ მოხერხდა, რუკა თბილისზე რჩება
      }
    }
  }

  function close() {
    lookupCounter++;
    $("mapModal").hidden = true;
  }

  function isClosed() {
    return $("mapModal").hidden;
  }

  function confirm() {
    if (!selection) return;
    const chosen = selection;
    close();
    if (onConfirm) onConfirm(chosen);
  }

  $("closeMapButton").onclick = close;
  $("confirmMapButton").onclick = confirm;
  $("mapLocateButton").onclick = locateMe;
  $("mapModal").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) close();
  });

  return { open, close, isClosed };
})();
