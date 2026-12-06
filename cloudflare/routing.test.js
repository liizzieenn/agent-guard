// node --test cloudflare/*.test.js
import assert from "node:assert/strict";
import test from "node:test";
import { containerUrl, fetchWithStartupRetry, route } from "./routing.js";

const H = "https://agent-guard1.example.workers.dev";

test("მთავარი გვერდი Agent Guard-ია", () => {
  assert.deepEqual(route(`${H}/`), { port: 8501, path: "/", app: null });
  assert.equal(route(`${H}/_stcore/stream`, { referer: `${H}/yvelaferi/` }).port, 8501);
  assert.equal(route(`${H}/payment_methods`).port, 8501);
});

test("მაღაზიები პრეფიქსით, პრეფიქსი იჭრება", () => {
  assert.deepEqual(route(`${H}/yvelaferi/account.html?x=1`), { port: 8000, path: "/account.html?x=1", app: "yvelaferi" });
  assert.deepEqual(route(`${H}/chqara/admin`), { port: 8012, path: "/admin", app: "chqara" });
  assert.equal(route(`${H}/crypto/`).port, 8011);
});

test("პრეფიქსი სლეშის გარეშე გადამისამართდება", () => {
  assert.equal(route(`${H}/chqara`).redirect, "/chqara/");
});

test("აბსოლუტური ბილიკები Referer-ით სწორ საიტზე მიდის", () => {
  assert.deepEqual(route(`${H}/api/products`, { referer: `${H}/yvelaferi/` }), { port: 8000, path: "/api/products", app: "yvelaferi" });
  assert.equal(route(`${H}/css/style.css`, { referer: `${H}/chqara/` }).port, 8012);
  assert.equal(route(`${H}/static/app.js`, { referer: `${H}/crypto/` }).port, 8011);
  assert.equal(route(`${H}/api/health`, { referer: "https://evil.example/chqara/" }).port, 8501);
});

test("Referer-ის გარეშე: ბოლოს გახსნილი საიტის cookie", () => {
  assert.equal(route(`${H}/payment-result.html`, { cookie: "ag_app=yvelaferi" }).port, 8000);
  assert.equal(route(`${H}/`, { cookie: "ag_app=yvelaferi" }).port, 8501);
  assert.equal(route(`${H}/api/x`, { cookie: "ag_app=agent" }).port, 8501);
  assert.equal(route(`${H}/api/x`, { cookie: "ag_app=crypto" }).port, 8501);
});

test("write requests never fall back to a different tab's last store", () => {
  assert.equal(route(`${H}/api/order`, { cookie: "ag_app=crypto", method: "POST" }).port, 8501);
  assert.equal(route(`${H}/chqara/api/order`, { cookie: "ag_app=crypto", method: "POST" }).port, 8012);
  assert.equal(route(`${H}/api/order`, { referer: `${H}/chqara/`, cookie: "ag_app=crypto", method: "POST" }).port, 8012);
  assert.equal(route(`${H}/api/order`, { referer: `${H.replace("https:", "http:")}/crypto/`, method: "POST" }).port, 8501);
});

test("upstream URL retains container authority for unusual paths", () => {
  const result = containerUrl("//foo/bar?x=1");
  assert.equal(result.origin, "http://container");
  assert.equal(result.pathname, "//foo/bar");
  assert.equal(result.search, "?x=1");
});

test("failed checkout request is not automatically sent twice", async () => {
  let calls = 0;
  const tcp = { fetch: () => { calls++; throw new Error("connection closed"); } };
  const res = await fetchWithStartupRetry(tcp, new Request(`${H}/chqara/api/order`, { method: "POST" }), {
    timeoutMs: 100, delay: () => assert.fail("unexpected retry"),
  });
  assert.equal(calls, 1);
  assert.equal(res.status, 503);
});

test("catalog GET can wait for startup", async () => {
  let calls = 0;
  const tcp = { fetch: () => {
    if (++calls === 1) throw new Error("starting");
    return new Response("ready");
  } };
  const res = await fetchWithStartupRetry(tcp, new Request(`${H}/crypto/api/prices`), {
    timeoutMs: 100, delay: () => {}, now: () => 0,
  });
  assert.equal(calls, 2);
  assert.equal(await res.text(), "ready");
});
