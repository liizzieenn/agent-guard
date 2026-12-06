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
  const ask = (options) => new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      (position) => resolve({ lat: position.coords.latitude, lng: position.coords.longitude }),
      reject,
      options
    );
  });
  if (!navigator.geolocation || !window.isSecureContext) {
    return Promise.reject(new Error(navigator.geolocation ? "insecure" : "unsupported"));
  }
  // ჯერ ზუსტი GPS; თუ ვერ მოასწრო ან ვერ დაადგინა (მაგ. კომპიუტერზე GPS არ არის), ვცდით Wi-Fi-ით
  return ask({ timeout: 10000, enableHighAccuracy: true, maximumAge: 60000 }).catch((error) => {
    if (error && error.code === 1) throw error; // ნებართვაზე უარი: თავიდან აღარ ვკითხავთ
    return ask({ timeout: 20000, enableHighAccuracy: false, maximumAge: 300000 });
  });
}

function geolocationErrorText(error) {
  if (error && error.code === 1) {
    return "მდებარეობაზე წვდომა არ დაუშვი. დააჭირე მისამართის ზოლში ბოქლომს → მდებარეობა → დაშვება, ან აირჩიე რუკაზე.";
  }
  if (error && error.code === 2) {
    return "კომპიუტერმა მდებარეობა ვერ დაადგინა. Mac-ზე: System Settings → Privacy & Security → Location Services → ჩართე შენი ბრაუზერისთვის. ან აირჩიე რუკაზე.";
  }
  if (error && error.code === 3) {
    return "მდებარეობის დადგენას დიდი დრო დასჭირდა. შეამოწმე Wi-Fi და სცადე თავიდან, ან აირჩიე რუკაზე.";
  }
  if (error && error.message === "insecure") {
    return "მდებარეობა მუშაობს მხოლოდ https-ზე ან 127.0.0.1/localhost-ზე. გახსენი საიტი ასეთი მისამართით ან აირჩიე რუკაზე.";
  }
  if (error && error.message === "unsupported") {
    return "ამ ბრაუზერში მდებარეობის დადგენა არ მუშაობს. აირჩიე რუკაზე.";
  }
  return "მდებარეობა ვერ დადგინდა. სცადე „რუკაზე არჩევა“ ან შეავსე ხელით.";
}
