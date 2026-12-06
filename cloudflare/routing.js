// საჯარო მისამართი → კონტეინერის პორტი. ცალკე ფაილია, რომ ტესტით შემოწმდეს (cloudflare/routing.test.js).
//   /                → Agent Guard (Streamlit 8501)
//   /yvelaferi/...   → „ყველაფერი“ 8000 (პრეფიქსი იჭრება)
//   /chqara/...      → „ჩქარა“ 8012
//   /crypto/...      → Crypto Shop 8011
// საიტები ბმულებს აბსოლუტურად წერენ (/api/..., /css/..., /static/...). ასეთ მოთხოვნას პრეფიქსი არ აქვს,
// ამიტომ საიტს ვცნობთ Referer-ით (იმ გვერდით, საიდანაც მოთხოვნა წავიდა) ან ბოლოს გახსნილი საიტის cookie-ით.

export const APPS = { yvelaferi: 8000, chqara: 8012, crypto: 8011 };
export const AGENT_PORT = 8501;
export const APP_COOKIE = "ag_app";

function appOfPath(pathname) {
  const first = pathname.split("/")[1] || "";
  return Object.hasOwn(APPS, first) ? first : null;
}

function cookieApp(cookieHeader) {
  const m = /(?:^|;\s*)ag_app=([a-z]+)/.exec(cookieHeader || "");
  return m && Object.hasOwn(APPS, m[1]) ? m[1] : null;
}

// Streamlit-ის საკუთარი ბილიკები ყოველთვის აგენტს ეკუთვნის
const AGENT_PATHS = ["/_stcore/", "/static/media/", "/component/", "/app/static/", "/~/+/"];

/**
 * @returns {{ port: number, path: string, app: string | null, redirect?: string }}
 */
export function route(url, headers = {}) {
  const u = new URL(url);
  const own = appOfPath(u.pathname);
  if (own) {
    const rest = u.pathname.slice(own.length + 1);
    if (rest === "") return { port: APPS[own], path: "/", app: own, redirect: `/${own}/${u.search}` };
    return { port: APPS[own], path: rest + u.search, app: own };
  }
  if (AGENT_PATHS.some((p) => u.pathname.startsWith(p))) return { port: AGENT_PORT, path: u.pathname + u.search, app: null };
  let refApp = null;
  try {
    const ref = headers.referer ? new URL(headers.referer) : null;
    if (ref && ref.origin === u.origin) refApp = appOfPath(ref.pathname);
  } catch { /* არასწორი Referer */ }
  if (refApp) return { port: APPS[refApp], path: u.pathname + u.search, app: refApp };
  // Referer არ არის (fetch-ი no-referrer-ით, გადამისამართება): ბოლოს გახსნილი საიტი, თუ ეს მისი ტიპიური ბილიკია
  const last = cookieApp(headers.cookie);
  if ((headers.method === "GET" || headers.method === "HEAD" || !headers.method) && last && u.pathname !== "/" && /^\/(?:css\/|js\/|images\/|uploads\/|static\/|payment-result\.html$)/.test(u.pathname)) {
    return { port: APPS[last], path: u.pathname + u.search, app: last };
  }
  return { port: AGENT_PORT, path: u.pathname + u.search, app: null };
}


// A store can return root-relative links. Route compatibility requests by
// their path/query, never by accepting an alternative upstream URL.
export function containerUrl(path) {
  const target = new URL("http://container");
  const question = path.indexOf("?");
  target.pathname = question < 0 ? path : path.slice(0, question);
  if (question >= 0) target.search = path.slice(question);
  return target;
}

export async function fetchWithStartupRetry(tcp, request, { timeoutMs, delay, now = Date.now }) {
  const deadline = now() + timeoutMs;
  // A mutation can have succeeded before the connection failed. Never replay it.
  const retryable = request.method === "GET" && !request.headers.has("upgrade") || request.method === "HEAD";
  for (;;) {
    try {
      return await tcp.fetch(request.url, request);
    } catch {
      if (!retryable || now() >= deadline) {
        return new Response(
          retryable
            ? "სერვისი ჯერ ირთვება, სცადეთ ცოტა ხანში."
            : "მოთხოვნის შედეგი ვერ დადასტურდა. გადაამოწმეთ სტატუსი, სანამ თავიდან გაგზავნით.",
          { status: 503, headers: { "Cache-Control": "no-store" } },
        );
      }
      await delay();
    }
  }
}
