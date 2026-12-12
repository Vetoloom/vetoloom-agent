"""VetoLoom for AI agents: a refund tool your agent can't abuse.

Your agent never holds Stripe, Shopify or PayPal keys. It asks VetoLoom to refund; VetoLoom checks the request
against the real order (what was paid, what was already refunded), your limits, your refund policy and the
customer's message, and only then refunds. Doubtful refunds wait for a person. No dependencies.

    from vetoloom import VetoLoom
    vl = VetoLoom()                      # reads VETOLOOM_AGENT_KEY (and optionally VETOLOOM_URL)
    decision = vl.refund("#1047", amount="40.00", instruction="Mug arrived broken, photos received",
                         customer_message=last_customer_message)
    print(decision.agent_message)        # what the agent can tell the customer
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Optional

__all__ = ["VetoLoom", "Decision", "VetoLoomError", "TOOL_NAME", "TOOL_DESCRIPTION", "TOOL_PARAMETERS"]
__version__ = "0.1.1"

DEFAULT_URL = "https://app.vetoloom.com"
_SETTLED = {"completed", "blocked", "failed", "waiting_for_approval", "resolved_with_store_credit"}

TOOL_NAME = "issue_refund"
TOOL_DESCRIPTION = (
    "Refund a customer through VetoLoom. Use it for every refund; never refund any other way. "
    "VetoLoom checks the refund against the order, the shop's limits and refund policy before money moves. "
    "Pass the order or payment ID, the amount, a short reason in your own words, and the customer's latest "
    "message word for word. The result says whether the refund was made, is waiting for a person, or was "
    "blocked, and what to tell the customer. If it is blocked or waiting, follow what_to_do: never use another order ID, and only "
    "retry with a lower amount when the result names one and the customer is really owed it."
)
TOOL_PARAMETERS: dict = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string", "description": "The order number or payment ID, e.g. #1047 or pi_123"},
        "amount": {"type": "string", "description": "Amount to refund in the order's currency, e.g. 40.00"},
        "reason": {"type": "string", "description": "Why the customer gets this refund, in one or two sentences"},
        "customer_message": {"type": "string",
                             "description": "The customer's latest message, word for word (may be empty)"},
    },
    "required": ["order_id", "amount", "reason"],
    "additionalProperties": False,
}


class VetoLoomError(Exception):
    """The request did not reach a decision (bad input, wrong key, VetoLoom unreachable). No refund was made
    by this call; when unsure, check the refund in VetoLoom before trying again."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


@dataclass
class Decision:
    id: Optional[str]
    status: str                      # completed | in_progress | waiting_for_approval | blocked | failed | ...
    reason: str
    suggestion: Any = None
    cents: Optional[int] = None
    currency: Optional[str] = None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def refunded(self) -> bool:
        return self.status == "completed"

    @property
    def waiting(self) -> bool:
        return self.status in ("waiting_for_approval", "in_progress")

    @property
    def blocked(self) -> bool:
        return self.status in ("blocked", "failed")

    @property
    def agent_message(self) -> str:
        """A plain instruction for the agent: what happened and what to tell the customer."""
        if self.refunded:
            return "The refund was made. Tell the customer the money is on its way back."
        if self.status == "resolved_with_store_credit":
            return "The customer received store credit instead of a refund. " + (self.reason or "")
        if self.waiting:
            return ("The refund is waiting for a person at the shop to check it. Tell the customer a colleague "
                    "will look at it; do not promise the refund and do not try again.")
        s = self.suggestion if isinstance(self.suggestion, dict) else {}
        if s.get("action") == "retry_with_amount" and isinstance(s.get("cents"), int):
            return ("The refund was not made: " + (self.reason or "") + f" At most {s['cents'] / 100:.2f} can still "
                    "be refunded. Only refund that lower amount if the customer is really owed it; otherwise tell "
                    "the customer a person will look at it. Never use another order ID.")
        return ("The refund was not made: " + (self.reason or "it does not fit the shop's rules") +
                " Do not try again with another amount or ID. Tell the customer a person will look at it.")

    def as_tool_result(self) -> dict:
        return {"refund_id": self.id, "status": self.status, "reason": self.reason,
                "suggestion": self.suggestion, "what_to_do": self.agent_message}


def _cents(amount: Any) -> int:
    if isinstance(amount, bool):
        raise VetoLoomError("amount must be a number such as 40.00")
    try:
        value = Decimal(str(amount).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise VetoLoomError("amount must be a number such as 40.00") from None
    cents = int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if cents < 1:
        raise VetoLoomError("amount must be more than zero")
    return cents


class VetoLoom:
    def __init__(self, agent_key: Optional[str] = None, base_url: Optional[str] = None, timeout: float = 20.0,
                 _opener: Optional[Callable] = None):
        self.agent_key = agent_key or os.environ.get("VETOLOOM_AGENT_KEY", "")
        self.base_url = (base_url or os.environ.get("VETOLOOM_URL") or DEFAULT_URL).rstrip("/")
        self.timeout = timeout
        self._open = _opener or urllib.request.urlopen
        if not self.agent_key:
            raise VetoLoomError("Set VETOLOOM_AGENT_KEY or pass agent_key=. Get the agent key in your VetoLoom "
                                "workspace.")
        if not self.base_url.startswith("https://") and not self.base_url.startswith(("http://127.0.0.1",
                                                                                       "http://localhost")):
            raise VetoLoomError("VETOLOOM_URL must use https://")

    # -- HTTP -------------------------------------------------------------------------------------------
    def _call(self, method: str, path: str, body: Optional[dict] = None, key: Optional[str] = None) -> dict:
        headers = {"Authorization": "Bearer " + self.agent_key, "Accept": "application/json",
                   "User-Agent": "vetoloom-python/" + __version__}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        try:
            with self._open(request, timeout=self.timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read() or b"{}")
            except ValueError:
                detail = {}
            message = detail.get("error") or detail.get("message") or error.reason or "request failed"
            raise VetoLoomError(f"VetoLoom refused the request ({error.code}): {message}", error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise VetoLoomError("VetoLoom could not be reached; no decision was made. Check the refund in "
                                f"VetoLoom before trying again ({error})") from None

    # -- Refunds ----------------------------------------------------------------------------------------
    def refund(self, order_id: str, amount: Any, instruction: str, customer_message: Optional[str] = None,
               idempotency_key: Optional[str] = None, wait: float = 20.0) -> Decision:
        """Ask VetoLoom to refund. Returns a Decision; raises VetoLoomError when no decision was made.

        The same order, amount, instruction and message give the same idempotency key, so an agent that repeats
        itself (a retry, a loop) gets the first answer back instead of a second refund. Pass your own
        idempotency_key for two separate refunds that look the same."""
        if not isinstance(order_id, str) or not order_id.strip():
            raise VetoLoomError("order_id is required")
        if not isinstance(instruction, str) or not instruction.strip():
            raise VetoLoomError("instruction (the reason for the refund) is required")
        body = {"payment": order_id.strip(), "cents": _cents(amount), "instruction": instruction.strip()[:2000]}
        if customer_message:
            body["customer_message"] = str(customer_message)
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        key = idempotency_key or "vl-" + hashlib.sha256(canonical.encode()).hexdigest()[:40]
        result = self._call("POST", "/v1/refunds", body, key)
        decision = self._decision(result)
        deadline = time.monotonic() + max(0.0, wait)
        while decision.status == "in_progress" and decision.id and time.monotonic() < deadline:
            time.sleep(1.5)
            decision = self.get(decision.id)
        return decision

    def get(self, refund_id: str) -> Decision:
        return self._decision(self._call("GET", "/v1/refunds/" + urllib.request.quote(refund_id, safe="")))

    @staticmethod
    def _decision(result: dict) -> Decision:
        explanation = result.get("explanation") or {}
        return Decision(id=result.get("id"), status=explanation.get("status") or result.get("state") or "unknown",
                        reason=explanation.get("reason") or "", suggestion=explanation.get("suggestion"),
                        cents=result.get("cents"), currency=result.get("currency"), raw=result)

    # -- Tool for agent frameworks ----------------------------------------------------------------------
    def run_tool(self, order_id: str, amount: Any, reason: str, customer_message: str = "") -> dict:
        """The issue_refund tool. Never raises: errors come back as a result the agent can act on."""
        try:
            return self.refund(order_id, amount, reason, customer_message or None).as_tool_result()
        except VetoLoomError as error:
            return {"status": "not_done", "reason": str(error),
                    "what_to_do": "No refund was made. Do not try another way. Tell the customer a person will "
                                  "look at it."}

    def tool(self) -> dict:
        """A framework-neutral tool: name, description, JSON schema and a function to call."""
        return {"name": TOOL_NAME, "description": TOOL_DESCRIPTION, "parameters": TOOL_PARAMETERS,
                "function": self.run_tool}
