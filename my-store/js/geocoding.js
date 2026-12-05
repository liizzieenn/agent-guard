// მისამართი <-> კოორდინატები OpenStreetMap-ის Nominatim სერვისით (უფასოა, გასაღები არ სჭირდება)
// და ბრაუზერის GPS. Nominatim-ის წესით მოთხოვნები მხოლოდ მომხმარებლის მოქმედებაზე იგზავნება.

const NOMINATIM_URL = "https://nominatim.openstreetmap.org";

let reverseGeocodeController = null;

function parseNominatimAddress(result) {
  const parts = result.address || {};
  return {
    city: parts.city || parts.town || parts.village || parts.municipality || parts.county || "",
    street: parts.road || parts.pedestrian || parts.footway || parts.residential || "",
    house_number: parts.house_number || "",
  };
}

// კოორდინატებიდან მისამართი: { city, street, house_number }
async function reverseGeocode(lat, lng) {
  if (reverseGeocodeController) reverseGeocodeController.abort();
  reverseGeocodeController = new AbortController();

  const url = `${NOMINATIM_URL}/reverse?format=jsonv2&addressdetails=1&zoom=18&accept-language=ka&lat=${lat}&lon=${lng}`;
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
    signal: reverseGeocodeController.signal,
  });
  if (!response.ok) throw new Error("Nominatim HTTP " + response.status);
  const data = await response.json();
  if (data.error) throw new Error(data.error);
  return parseNominatimAddress(data);
}

// ტექსტური მისამართიდან კოორდინატები: { lat, lng } ან null
async function searchAddress(query) {
  const url = `${NOMINATIM_URL}/search?format=jsonv2&limit=1&countrycodes=ge&accept-language=ka&q=${encodeURIComponent(query)}`;
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) return null;
  const [first] = await response.json();
  return first ? { lat: Number(first.lat), lng: Number(first.lon) } : null;
}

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

function geolocationErrorText(error) {
  if (error && error.code === 1) {
    return "მდებარეობაზე წვდომა არ დაუშვი. ჩართე ბრაუზერის პარამეტრებში ან აირჩიე რუკაზე.";
  }
  if (error && error.message === "unsupported") {
    return "ამ ბრაუზერში მდებარეობის დადგენა არ მუშაობს. აირჩიე რუკაზე.";
  }
  return "მდებარეობა ვერ დადგინდა. სცადე „რუკაზე არჩევა“ ან შეავსე ხელით.";
}
