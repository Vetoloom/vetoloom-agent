// VetoLoom for AI agents: a refund tool your agent can't abuse. No dependencies, Node 18+ (global fetch).
// Your agent never holds Stripe, Shopify or PayPal keys. It asks VetoLoom; VetoLoom checks the real order, your
// limits, your refund policy and the customer's message, and only then refunds. Doubtful refunds wait for a person.
import { createHash } from "node:crypto";

export const VERSION = "0.1.0";
export const TOOL_NAME = "issue_refund";
export const TOOL_DESCRIPTION =
  "Refund a customer through VetoLoom. Use it for every refund; never refund any other way. " +
  "VetoLoom checks the refund against the order, the shop's limits and refund policy before money moves. " +
  "Pass the order or payment ID, the amount, a short reason in your own words, and the customer's latest " +
  "message word for word. The result says whether the refund was made, is waiting for a person, or was " +
  "blocked, and what to tell the customer. If it is blocked or waiting, follow what_to_do: never use another order ID, and only " +
  "retry with a lower amount when the result names one and the customer is really owed it.";
export const TOOL_PARAMETERS = {
  type: "object",
  properties: {
    order_id: { type: "string", description: "The order number or payment ID, e.g. #1047 or pi_123" },
    amount: { type: "string", description: "Amount to refund in the order's currency, e.g. 40.00" },
    reason: { type: "string", description: "Why the customer gets this refund, in one or two sentences" },
    customer_message: { type: "string", description: "The customer's latest message, word for word (may be empty)" },
  },
  required: ["order_id", "amount", "reason"],
  additionalProperties: false,
};

export class VetoLoomError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "VetoLoomError";
    this.status = status;
  }
}

export function toCents(amount) {
  if (typeof amount === "boolean" || amount === null || amount === undefined) throw new VetoLoomError("amount must be a number such as 40.00");
  const text = String(amount).trim().replace(",", ".");
  const m = /^(\d+)(?:\.(\d+))?$/.exec(text);
  if (!m) throw new VetoLoomError("amount must be a number such as 40.00");
  const frac = (m[2] || "").padEnd(3, "0");
  let cents = Number(m[1]) * 100 + Number(frac.slice(0, 2));
  if (Number(frac[2]) >= 5) cents += 1; // round half up on the third decimal
  if (!Number.isSafeInteger(cents) || cents < 1) throw new VetoLoomError("amount must be more than zero");
  return cents;
}

export class Decision {
  constructor(result = {}) {
    const e = result.explanation || {};
    this.id = result.id ?? null;
    this.status = e.status || result.state || "unknown";
    this.reason = e.reason || "";
    this.suggestion = e.suggestion ?? null;
    this.cents = result.cents ?? null;
    this.currency = result.currency ?? null;
    Object.defineProperty(this, "raw", { value: result, enumerable: false });
  }
  get refunded() { return this.status === "completed"; }
  get waiting() { return this.status === "waiting_for_approval" || this.status === "in_progress"; }
  get blocked() { return this.status === "blocked" || this.status === "failed"; }
  get agentMessage() {
    if (this.refunded) return "The refund was made. Tell the customer the money is on its way back.";
    if (this.status === "resolved_with_store_credit") return "The customer received store credit instead of a refund. " + this.reason;
    if (this.waiting) return "The refund is waiting for a person at the shop to check it. Tell the customer a colleague will look at it; do not promise the refund and do not try again.";
    const s = this.suggestion && typeof this.suggestion === "object" ? this.suggestion : {};
    if (s.action === "retry_with_amount" && Number.isInteger(s.cents)) {
      return "The refund was not made: " + this.reason + ` At most ${(s.cents / 100).toFixed(2)} can still be refunded. Only refund that lower amount if the customer is really owed it; otherwise tell the customer a person will look at it. Never use another order ID.`;
    }
    return "The refund was not made: " + (this.reason || "it does not fit the shop's rules") + " Do not try again with another amount or ID. Tell the customer a person will look at it.";
  }
  toToolResult() {
    return { refund_id: this.id, status: this.status, reason: this.reason, suggestion: this.suggestion, what_to_do: this.agentMessage };
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export class VetoLoom {
  constructor({ agentKey, baseUrl, timeoutMs = 20000, fetch: fetchImpl } = {}) {
    const env = (typeof process !== "undefined" && process.env) || {};
    this.agentKey = agentKey || env.VETOLOOM_AGENT_KEY || "";
    this.baseUrl = String(baseUrl || env.VETOLOOM_URL || "https://app.vetoloom.com").replace(/\/+$/, "");
    this.timeoutMs = timeoutMs;
    this.fetch = fetchImpl || globalThis.fetch;
    if (!this.agentKey) throw new VetoLoomError("Set VETOLOOM_AGENT_KEY or pass agentKey. Get the agent key in your VetoLoom workspace.");
    if (!/^https:\/\//.test(this.baseUrl) && !/^http:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/.test(this.baseUrl)) {
      throw new VetoLoomError("VETOLOOM_URL must use https://");
    }
  }

  async #call(method, path, body, key) {
    const headers = { Authorization: "Bearer " + this.agentKey, Accept: "application/json", "User-Agent": "vetoloom-js/" + VERSION };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (key) headers["Idempotency-Key"] = key;
    let response;
    try {
      response = await this.fetch(this.baseUrl + path, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(this.timeoutMs),
      });
    } catch (err) {
      throw new VetoLoomError("VetoLoom could not be reached; no decision was made. Check the refund in VetoLoom before trying again (" + err.message + ")");
    }
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) {
      throw new VetoLoomError(`VetoLoom refused the request (${response.status}): ${data.error || data.message || response.statusText || "request failed"}`, response.status);
    }
    return data;
  }

  /** Ask VetoLoom to refund. Resolves to a Decision; rejects with VetoLoomError when no decision was made.
   *  The same order, amount, instruction and message give the same idempotency key, so a repeating agent gets the
   *  first answer back instead of a second refund. */
  async refund({ orderId, amount, instruction, customerMessage, idempotencyKey, waitMs = 20000 }) {
    if (typeof orderId !== "string" || !orderId.trim()) throw new VetoLoomError("orderId is required");
    if (typeof instruction !== "string" || !instruction.trim()) throw new VetoLoomError("instruction (the reason for the refund) is required");
    const body = { cents: toCents(amount), instruction: instruction.trim().slice(0, 2000), payment: orderId.trim() };
    if (customerMessage) body.customer_message = String(customerMessage);
    const sorted = JSON.stringify(Object.fromEntries(Object.entries(body).sort(([a], [b]) => (a < b ? -1 : 1))));
    const key = idempotencyKey || "vl-" + createHash("sha256").update(sorted).digest("hex").slice(0, 40);
    let decision = new Decision(await this.#call("POST", "/v1/refunds", body, key));
    const deadline = Date.now() + Math.max(0, waitMs);
    while (decision.status === "in_progress" && decision.id && Date.now() < deadline) {
      await sleep(1500);
      decision = await this.get(decision.id);
    }
    return decision;
  }

  async get(refundId) {
    return new Decision(await this.#call("GET", "/v1/refunds/" + encodeURIComponent(refundId)));
  }

  /** The issue_refund tool. Never throws: errors come back as a result the agent can act on. */
  async runTool(args) {
    let a = args;
    try {
      if (typeof a === "string") a = JSON.parse(a || "{}");
      if (!a || typeof a !== "object") throw new Error("not an object");
    } catch {
      return { status: "not_done", reason: "The tool arguments were not valid JSON.", what_to_do: "No refund was made. Call issue_refund again with order_id, amount and reason." };
    }
    try {
      const d = await this.refund({ orderId: String(a.order_id ?? ""), amount: a.amount, instruction: String(a.reason ?? ""), customerMessage: a.customer_message || undefined });
      return d.toToolResult();
    } catch (err) {
      return { status: "not_done", reason: err.message, what_to_do: "No refund was made. Do not try another way. Tell the customer a person will look at it." };
    }
  }

  /** Framework-neutral tool: name, description, JSON schema and execute(). */
  tool() {
    return { name: TOOL_NAME, description: TOOL_DESCRIPTION, parameters: TOOL_PARAMETERS, execute: (args) => this.runTool(args) };
  }

  /** For the OpenAI Chat Completions / Responses `tools` list. */
  openaiChatTool() {
    return { type: "function", function: { name: TOOL_NAME, description: TOOL_DESCRIPTION, parameters: TOOL_PARAMETERS } };
  }

  /** For the Anthropic Messages API `tools` list. */
  anthropicTool() {
    return { name: TOOL_NAME, description: TOOL_DESCRIPTION, input_schema: TOOL_PARAMETERS };
  }

  /** For the Vercel AI SDK: pass its jsonSchema helper, e.g. tools: { issue_refund: vl.vercelTool(jsonSchema) }. */
  vercelTool(jsonSchema) {
    return { description: TOOL_DESCRIPTION, inputSchema: jsonSchema(TOOL_PARAMETERS), execute: (args) => this.runTool(args) };
  }
}
