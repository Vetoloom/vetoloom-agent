// Tests against a local fake VetoLoom (no network, no real refunds). Run: npm test
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { randomUUID, createHash } from "node:crypto";
import { VetoLoom, VetoLoomError, toCents } from "../index.js";

const KEY = "test-agent-key";
const STATUS = { refunded: "completed", refunding: "in_progress", awaiting_approval: "waiting_for_approval", blocked: "blocked" };
const refunds = new Map();
const byKey = new Map();
let posts = 0;
let lastKey;
let server;
let url;

const row = (id) => {
  const r = refunds.get(id);
  return { id, cents: r.cents, currency: "EUR", state: r.state, explanation: { status: STATUS[r.state], reason: r.reason, suggestion: null } };
};

before(async () => {
  server = http.createServer((req, res) => {
    const send = (code, data) => { res.writeHead(code, { "Content-Type": "application/json" }); res.end(JSON.stringify(data)); };
    if (req.method === "GET") {
      if (req.headers.authorization !== "Bearer " + KEY) return send(401, { error: "Unknown agent key" });
      const id = decodeURIComponent(req.url.split("/").pop());
      const r = refunds.get(id);
      if (!r) return send(404, { error: "not found" });
      if (r.state === "refunding") Object.assign(r, { state: "awaiting_approval", reason: "Above your approval limit." });
      return send(200, row(id));
    }
    let raw = "";
    req.on("data", (c) => (raw += c));
    req.on("end", () => {
      if (req.headers.authorization !== "Bearer " + KEY) return send(401, { error: "Unknown agent key" });
      const body = JSON.parse(raw);
      const key = req.headers["idempotency-key"];
      lastKey = key;
      if (byKey.has(key)) return send(200, row(byKey.get(key)));
      posts += 1;
      const id = randomUUID();
      let state = "blocked", reason = "More than the customer paid (40.00).";
      if (body.payment === "#1047" && body.cents <= 4000 && !(body.customer_message || "").includes("owner")) [state, reason] = ["refunded", "Within the policy."];
      if (body.payment === "#hold") [state, reason] = ["refunding", "Checking."];
      refunds.set(id, { cents: body.cents, state, reason });
      byKey.set(key, id);
      send(state === "refunding" ? 202 : 200, row(id));
    });
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  url = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const vl = (agentKey = KEY) => new VetoLoom({ agentKey, baseUrl: url });

test("fair refund goes through", async () => {
  const d = await vl().refund({ orderId: "#1047", amount: "40.00", instruction: "Mug arrived broken" });
  assert.equal(d.refunded, true);
  assert.equal(d.cents, 4000);
});

test("too much is blocked and the agent is told not to retry", async () => {
  const d = await vl().refund({ orderId: "#1047", amount: 90, instruction: "Customer asked" });
  assert.equal(d.blocked, true);
  assert.match(d.agentMessage, /Do not try again/);
});

test("repeat gives the same answer, not a second refund", async () => {
  const before = posts;
  const a = await vl().refund({ orderId: "#1047", amount: "12.50", instruction: "Late", customerMessage: "It came late" });
  const b = await vl().refund({ orderId: "#1047", amount: "12.50", instruction: "Late", customerMessage: "It came late" });
  assert.equal(a.id, b.id);
  assert.equal(posts - before, 1);
});

test("same idempotency key as the Python package", async () => {
  await vl().refund({ orderId: "#1047", amount: "7.00", instruction: "Café mug chipped", customerMessage: "Ça arrive" });
  const canonical = JSON.stringify({ cents: 700, customer_message: "Ça arrive", instruction: "Café mug chipped", payment: "#1047" });
  assert.equal(lastKey, "vl-" + createHash("sha256").update(canonical).digest("hex").slice(0, 40));
});

test("waiting refund is polled", async () => {
  const d = await vl().refund({ orderId: "#hold", amount: "300", instruction: "Damaged", waitMs: 5000 });
  assert.equal(d.status, "waiting_for_approval");
  assert.equal(d.waiting, true);
});

test("amount parsing", () => {
  assert.equal(toCents("40,00"), 4000);
  assert.equal(toCents(40), 4000);
  assert.equal(toCents("0.015"), 2);
  assert.equal(toCents("19.999"), 2000);
  for (const bad of ["abc", "0", "-5", true, null]) assert.throws(() => toCents(bad), VetoLoomError);
});

test("wrong key gives a clear error", async () => {
  await assert.rejects(vl("wrong").refund({ orderId: "#1047", amount: "1", instruction: "x" }), (e) => e.status === 401);
});

test("unreachable never claims a refund", async () => {
  const r = await new VetoLoom({ agentKey: KEY, baseUrl: "http://127.0.0.1:9", timeoutMs: 2000 }).runTool({ order_id: "#1047", amount: "1", reason: "x" });
  assert.equal(r.status, "not_done");
  assert.match(r.what_to_do, /No refund was made/);
});

test("needs a key and https", () => {
  assert.throws(() => new VetoLoom({ agentKey: "", baseUrl: url }), VetoLoomError);
  assert.throws(() => new VetoLoom({ agentKey: KEY, baseUrl: "http://evil.example" }), VetoLoomError);
});

test("tool definitions and runTool", async () => {
  const v = vl();
  assert.equal(v.openaiChatTool().function.name, "issue_refund");
  assert.deepEqual(v.anthropicTool().input_schema.required, ["order_id", "amount", "reason"]);
  const vt = v.vercelTool((s) => ({ wrapped: s }));
  assert.equal(vt.inputSchema.wrapped.type, "object");
  assert.equal((await vt.execute({ order_id: "#1047", amount: "5.00", reason: "Missing item" })).status, "completed");
  assert.equal((await v.runTool("{bad")).status, "not_done");
});
