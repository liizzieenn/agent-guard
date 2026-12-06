// Cloudflare Worker: Agent Guard + სამი მაღაზია ერთ კონტეინერში (Cloudflare Containers).
// კონტეინერი: Dockerfile.agentguard, გაშვება deploy/run-cloudflare.sh. ბილიკები: cloudflare/routing.js.
// საიდუმლოები (Cloudflare → Settings → Variables and Secrets, ან `npx wrangler secret put NAME`):
//   ANTHROPIC_API_KEY (სავალდებულო); MANDATE_HMAC_KEY, FIREWALL_HMAC_KEY, ADAPTER_HMAC_KEY, SERVICE_TOKEN,
//   UI_TOKEN (არასავალდებულო, ≥32 სიმბოლო; თუ არ არის, კონტეინერი შემთხვევითს ქმნის).
import { DurableObject } from "cloudflare:workers";
import { APP_COOKIE, route } from "./routing.js";

const PASS_ENV = ["ANTHROPIC_API_KEY", "MANDATE_HMAC_KEY", "FIREWALL_HMAC_KEY", "ADAPTER_HMAC_KEY",
  "SERVICE_TOKEN", "UI_TOKEN", "STORE_ADMIN_EMAIL", "STORE_ADMIN_PASSWORD", "CHQARA_ADMIN", "AGENT_MODEL", "STORE_SOLANA_KEY"];
const BOOT_TIMEOUT_MS = 120_000;

export class AgentGuardContainer extends DurableObject {
  async ensureStarted(publicHost) {
    const c = this.ctx.container;
    if (c.running) return;
    const env = { PUBLIC_HOST: publicHost, PYTHONUTF8: "1" };
    for (const k of PASS_ENV) if (this.env[k]) env[k] = String(this.env[k]);
    // ერთი კონტეინერი (Worker ყოველთვის idFromName("main")-ს იყენებს); standard-2: ~12 Python პროცესისთვის
    c.start({ image: c.images.base, instance: "standard-2", entrypoint: ["bash", "deploy/run-cloudflare.sh"],
      env, enableInternet: true });
    c.monitor().catch(() => {}); // კონტეინერი გაჩერდა: შემდეგი მოთხოვნა თავიდან ჩართავს
  }

  async fetch(request) {
    const port = Number(request.headers.get("x-ag-port"));
    const host = request.headers.get("x-ag-host");
    await this.ensureStarted(host);
    const tcp = this.ctx.container.getTcpPort(port);
    const deadline = Date.now() + BOOT_TIMEOUT_MS;
    for (;;) {
      try {
        return await tcp.fetch(request.url, request);
      } catch (err) {
        if (Date.now() > deadline) {
          return new Response("სერვისი ჯერ ირთვება, სცადეთ ცოტა ხანში.", { status: 503 });
        }
        await new Promise((r) => setTimeout(r, 1000)); // პირველი ჩართვისას სერვისებს რამდენიმე წამი სჭირდება
      }
    }
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const r = route(request.url, { referer: request.headers.get("referer") ?? undefined,
      cookie: request.headers.get("cookie") ?? "" });
    if (r.redirect) return Response.redirect(new URL(r.redirect, url).toString(), 302);

    const target = new URL(r.path, "http://container");
    const headers = new Headers(request.headers);
    headers.set("x-ag-port", String(r.port));
    headers.set("x-ag-host", url.host);
    headers.set("x-forwarded-proto", "https");
    headers.set("x-forwarded-host", url.host);
    if (r.app) headers.set("x-forwarded-prefix", `/${r.app}`);
    const inner = new Request(target, { method: request.method, headers, body: request.body, redirect: "manual" });

    const stub = env.AGENT_GUARD.get(env.AGENT_GUARD.idFromName("main")); // ერთი კონტეინერი ყველასთვის
    const res = await stub.fetch(inner);
    if (res.webSocket || res.status === 101) return res; // Streamlit-ის WebSocket

    const out = new Response(res.body, res);
    // მაღაზიის შიდა გადამისამართება (Location: /...) პრეფიქსით
    const loc = out.headers.get("location");
    if (r.app && loc && loc.startsWith("/") && !loc.startsWith(`/${r.app}/`)) {
      out.headers.set("location", `/${r.app}${loc}`);
    }
    // რომელი საიტი გაიხსნა ბოლოს (გადამისამართებებისა და Referer-ის გარეშე მოთხოვნებისთვის)
    if ((out.headers.get("content-type") || "").includes("text/html")) {
      out.headers.append("set-cookie", `${APP_COOKIE}=${r.app || "agent"}; Path=/; Secure; SameSite=Lax`);
    }
    return out;
  },
};
