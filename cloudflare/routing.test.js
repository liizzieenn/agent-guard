// node --test cloudflare/
import assert from "node:assert/strict";
import test from "node:test";
import { route } from "./routing.js";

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
});
