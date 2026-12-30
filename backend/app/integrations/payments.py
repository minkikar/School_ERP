"""Online payments behind one interface.

``LocalProvider`` simulates a gateway on this machine; every payment it produces is marked as simulated.
The Razorpay and Cashfree classes hold only the signature rules, written from their public documentation
in December 2026. They have never been run against those services and need credentials and sandbox testing.

Amounts are paise everywhere here. Card numbers, UPI PINs and similar details never reach Satrika.
"""

import base64
import hashlib
import hmac
import json
import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import settings
from app.core.errors import AppError


@dataclass(frozen=True)
class ProviderEvent:
    event_id: str
    order_id: str
    kind: str  # paid or failed
    amount_paise: int
    payment_ref: str
    payload: dict[str, Any]


class PaymentProvider(Protocol):
    name: str
    simulated: bool

    def create_order(self, amount_paise: int, reference: str) -> str: ...
    def read_webhook(self, body: bytes, headers: Mapping[str, str]) -> ProviderEvent: ...


def _bad_signature() -> AppError:
    return AppError(400, "bad_signature", "The payment notification could not be verified.")


class LocalProvider:
    """Signs its own callbacks, so the verification path is exercised exactly as with a real gateway."""

    name, simulated = "local", True

    def _sign(self, body: bytes) -> str:
        return hmac.new(b"local-pay:" + settings.secret_key.get_secret_value().encode(), body, hashlib.sha256).hexdigest()

    def create_order(self, amount_paise: int, reference: str) -> str:
        return f"local_{uuid.uuid4().hex}"

    def simulate(self, order_id: str, amount_paise: int, succeed: bool) -> tuple[bytes, dict[str, str]]:
        body = json.dumps({"id": f"evt_{uuid.uuid4().hex}", "order_id": order_id, "amount": amount_paise,
                           "status": "paid" if succeed else "failed", "payment_id": f"pay_{uuid.uuid4().hex[:14]}"}).encode()
        return body, {"x-local-signature": self._sign(body)}

    def read_webhook(self, body: bytes, headers: Mapping[str, str]) -> ProviderEvent:
        if not hmac.compare_digest(self._sign(body), headers.get("x-local-signature", "")):
            raise _bad_signature()
        data = json.loads(body)
        return ProviderEvent(data["id"], data["order_id"], data["status"], int(data["amount"]), data["payment_id"], data)


class RazorpaySignature:
    """HMAC-SHA256 over the raw body with the webhook secret, compared as hex."""

    @staticmethod
    def verify(body: bytes, signature: str, secret: str) -> bool:
        return hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), signature)

    @staticmethod
    def verify_checkout(order_id: str, payment_id: str, signature: str, key_secret: str) -> bool:
        expected = hmac.new(key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)


class CashfreeSignature:
    """HMAC-SHA256 over timestamp + raw body with the client secret, compared as base64."""

    @staticmethod
    def verify(body: bytes, timestamp: str, signature: str, secret: str) -> bool:
        expected = base64.b64encode(hmac.new(secret.encode(), timestamp.encode() + body, hashlib.sha256).digest()).decode()
        return hmac.compare_digest(expected, signature)


def provider() -> LocalProvider:
    if settings.payment_provider != "local":
        raise AppError(503, "payments_not_configured",
                       f"Online payment through {os.path.basename(settings.payment_provider)} is not set up yet.")
    return LocalProvider()
