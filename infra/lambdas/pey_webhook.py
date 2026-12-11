import base64
import hashlib
import hmac
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any

from security import resolve_store_shared_secret

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

REFERENCE_KEYS = ("codiQrId", "transactionId", "id", "pey_reference")
SUPPORTED_PAYMENT_EVENTS = ("codi.qr.payment_received", "codi.pn.payment_received")


class WebhookSignatureError(Exception):
    """Raised when a Standard Webhooks signature or timestamp check fails."""


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Build an HTTP API Gateway v2 JSON response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _get_table():
    """Return the DynamoDB Table resource lazily so boto3 is resolved at runtime."""
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _extract_raw_body(event: dict[str, Any]) -> str:
    """Return the exact raw request body string required for signature verification."""
    raw_body = event.get("body")
    if raw_body is None:
        raise ValueError("Request body is required")
    if event.get("isBase64Encoded"):
        return base64.b64decode(raw_body).decode("utf-8")
    if not isinstance(raw_body, str):
        return json.dumps(raw_body)
    return raw_body


def verify_standard_webhook(
    raw_body: str,
    headers: dict[str, str],
    secret: str,
    tolerance_seconds: int = 300,
) -> None:
    """Verify PEY Standard Webhooks HMAC-SHA256 signature and timestamp window."""
    if not secret:
        raise RuntimeError("PEY_WEBHOOK_SECRET is not configured")

    lowered = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    webhook_id = lowered.get("webhook-id", "").strip()
    webhook_timestamp = lowered.get("webhook-timestamp", "").strip()
    webhook_signature = lowered.get("webhook-signature", "").strip()

    if not webhook_id or not webhook_timestamp or not webhook_signature:
        raise WebhookSignatureError("Missing required Standard Webhooks headers")

    try:
        ts_int = int(webhook_timestamp)
    except ValueError as exc:
        raise WebhookSignatureError("Invalid webhook-timestamp header") from exc

    if abs(int(time.time()) - ts_int) > tolerance_seconds:
        raise WebhookSignatureError("Webhook timestamp outside tolerance window")

    raw_secret = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    try:
        key_bytes = base64.b64decode(raw_secret)
    except Exception as exc:
        raise RuntimeError("Invalid PEY_WEBHOOK_SECRET encoding") from exc

    signed_content = f"{webhook_id}.{webhook_timestamp}.{raw_body}".encode("utf-8")
    expected_sig = base64.b64encode(
        hmac.new(key_bytes, signed_content, hashlib.sha256).digest()
    ).decode("utf-8")

    for entry in webhook_signature.split():
        parts = entry.split(",", 1)
        if len(parts) == 2 and parts[0] == "v1":
            if hmac.compare_digest(expected_sig, parts[1]):
                return

    raise WebhookSignatureError("Webhook signature mismatch")


def notify_woocommerce(
    callback_url: str,
    payload: dict[str, Any],
    shared_secret: str,
    timeout_seconds: int = 8,
) -> bool:
    """Notify WooCommerce of a completed CoDi payment with an HMAC-SHA256 signature."""
    if not callback_url:
        return False

    body_str = json.dumps(payload, separators=(",", ":"))
    timestamp = str(int(time.time()))
    signing_input = f"{timestamp}.{body_str}".encode("utf-8")
    signature = hmac.new(
        shared_secret.encode("utf-8"), signing_input, hashlib.sha256
    ).hexdigest()

    request = urllib.request.Request(
        url=callback_url,
        data=body_str.encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-PulsoPay-Timestamp": timestamp,
            "X-PulsoPay-Signature": signature,
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as resp:
            status_code = resp.getcode()
            logger.info(
                json.dumps(
                    {
                        "event": "wc_callback_delivered",
                        "status_code": status_code,
                        "order_id": payload.get("order_id"),
                    }
                )
            )
            return 200 <= status_code < 300
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        logger.error(
            json.dumps(
                {
                    "event": "wc_callback_failed",
                    "order_id": payload.get("order_id"),
                    "error": str(exc),
                }
            )
        )
        return False


def _extract_reference(payload: dict[str, Any]) -> str | None:
    """Extract the PEY charge reference from top-level or nested payload.data."""
    candidates = [payload]
    nested_data = payload.get("data")
    if isinstance(nested_data, dict):
        candidates.append(nested_data)

    for source in candidates:
        for key in REFERENCE_KEYS:
            val = source.get(key)
            if val not in (None, ""):
                return str(val)
    return None


def _extract_webhook_amount_cents(raw_payload: dict[str, Any]) -> int | None:
    """Extract paid amount in cents from PEY webhook payload (amount in MXN)."""
    sources = [raw_payload]
    if isinstance(raw_payload.get("data"), dict):
        sources.append(raw_payload["data"])

    for src in sources:
        if src.get("amount") is not None:
            try:
                return int(round(float(src["amount"]) * 100))
            except (TypeError, ValueError):
                return None
    return None


def _get_tenants_table():
    """Return the PulsoPayTenants DynamoDB Table resource lazily."""
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TENANTS_TABLE_NAME"])


def _activate_tenant_subscription(
    table: Any,
    pey_reference: str,
    item: dict[str, Any],
    paid_at: int,
) -> tuple[int, dict[str, Any]]:
    """Activate or renew a tenant license in PulsoPayTenants upon subscription payment."""
    tenant_store_id = str(item.get("tenant_store_id") or "").strip()
    if not tenant_store_id:
        return 400, {"error": "Missing tenant_store_id in subscription transaction"}

    duration_days = int(item.get("duration_days", 30))
    license_expires_at = paid_at + (duration_days * 86400)

    tenants_table = _get_tenants_table()
    tenants_table.put_item(
        Item={
            "store_id": tenant_store_id,
            "plan": str(item.get("plan", "cloud_monthly")),
            "status": "ACTIVE",
            "wc_shared_secret": str(item.get("pending_wc_shared_secret", "")),
            "allowed_callback_host": str(item.get("allowed_callback_host", "")),
            "activated_at": paid_at,
            "expires_at": license_expires_at,
            "last_pey_reference": pey_reference,
        }
    )

    table.update_item(
        Key={"pey_reference": pey_reference},
        UpdateExpression="SET wc_notified = :notified",
        ExpressionAttributeValues={":notified": True},
    )

    logger.info(
        json.dumps(
            {
                "event": "tenant_subscription_activated",
                "store_id": tenant_store_id,
                "pey_reference": pey_reference,
                "expires_at": license_expires_at,
            }
        )
    )
    return 200, {
        "status": "PAID",
        "pey_reference": pey_reference,
        "tenant_activated": True,
        "store_id": tenant_store_id,
    }


def _deliver_wc_callback(
    table: Any,
    pey_reference: str,
    item: dict[str, Any],
    paid_at: int,
) -> tuple[int, dict[str, Any]]:
    """Deliver signed callback to WooCommerce (or activate tenant subscription) and return 502 on failure."""
    if item.get("tx_kind") == "SUBSCRIPTION":
        return _activate_tenant_subscription(table, pey_reference, item, paid_at)

    store_id = str(item.get("store_id") or "")
    shared_secret, _ = resolve_store_shared_secret(store_id, check_expiry=False)
    wc_payload = {
        "pey_reference": pey_reference,
        "store_id": item.get("store_id"),
        "order_id": item.get("order_id"),
        "amount_cents": int(item.get("amount_cents", 0)),
        "status": "PAID",
        "paid_at": paid_at,
    }
    wc_notified = notify_woocommerce(
        callback_url=str(item.get("wc_callback_url", "")),
        payload=wc_payload,
        shared_secret=shared_secret,
    )
    table.update_item(
        Key={"pey_reference": pey_reference},
        UpdateExpression="SET wc_notified = :notified",
        ExpressionAttributeValues={":notified": wc_notified},
    )

    logger.info(
        json.dumps(
            {
                "event": "transaction_reconciled",
                "pey_reference": pey_reference,
                "order_id": item.get("order_id"),
                "wc_notified": wc_notified,
            }
        )
    )

    if not wc_notified:
        return 502, {
            "status": "PAID",
            "pey_reference": pey_reference,
            "wc_notified": False,
            "error": "Failed to deliver callback to WooCommerce",
        }

    return 200, {
        "status": "PAID",
        "pey_reference": pey_reference,
        "wc_notified": True,
    }


def reconcile_paid_transaction(
    pey_reference: str,
    raw_payload: dict[str, Any],
    require_amount: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Idempotently mark a transaction as PAID in DynamoDB and reliably notify WooCommerce."""
    table = _get_table()
    response = table.get_item(Key={"pey_reference": pey_reference})
    item = response.get("Item")
    if not item:
        return 404, {"error": "Transaction not found", "pey_reference": pey_reference}

    expected_cents = int(item.get("amount_cents", 0))
    reported_cents = _extract_webhook_amount_cents(raw_payload)
    if require_amount:
        if reported_cents is None or reported_cents != expected_cents:
            logger.warning(
                json.dumps(
                    {
                        "event": "webhook_amount_mismatch",
                        "pey_reference": pey_reference,
                        "expected_cents": expected_cents,
                        "reported_cents": reported_cents,
                    }
                )
            )
            return 400, {"error": "Webhook amount mismatch", "pey_reference": pey_reference}

    if item.get("status") == "PAID":
        if item.get("wc_notified") is True:
            logger.info(
                json.dumps(
                    {
                        "event": "webhook_idempotent_skip",
                        "pey_reference": pey_reference,
                    }
                )
            )
            return 200, {
                "status": "already_paid",
                "pey_reference": pey_reference,
                "idempotent": True,
            }

        paid_at = int(item.get("paid_at") or raw_payload.get("datePaid") or time.time())
        return _deliver_wc_callback(table, pey_reference, item, paid_at)

    paid_at = int(raw_payload.get("datePaid") or time.time())
    try:
        table.update_item(
            Key={"pey_reference": pey_reference},
            UpdateExpression="SET #s = :paid, paid_at = :paid_at, wc_notified = :notified_false",
            ConditionExpression="#s <> :paid",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":paid": "PAID",
                ":paid_at": paid_at,
                ":notified_false": False,
            },
        )
    except Exception as exc:
        if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            refetched = table.get_item(Key={"pey_reference": pey_reference}).get("Item")
            if refetched and refetched.get("wc_notified") is True:
                return 200, {
                    "status": "already_paid",
                    "pey_reference": pey_reference,
                    "idempotent": True,
                }
            if refetched:
                return _deliver_wc_callback(table, pey_reference, refetched, paid_at)
            return 200, {
                "status": "already_paid",
                "pey_reference": pey_reference,
                "idempotent": True,
            }
        raise

    return _deliver_wc_callback(table, pey_reference, item, paid_at)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle PEY Standard Webhooks events with signature verification and idempotency."""
    try:
        raw_body = _extract_raw_body(event)
    except ValueError as exc:
        return _json_response(400, {"error": str(exc)})

    webhook_secret = os.environ.get("PEY_WEBHOOK_SECRET", "")
    try:
        verify_standard_webhook(
            raw_body=raw_body,
            headers=event.get("headers") or {},
            secret=webhook_secret,
        )
    except RuntimeError as exc:
        logger.error(json.dumps({"event": "pey_webhook_config_error", "error": str(exc)}))
        return _json_response(500, {"error": "Webhook verification not configured"})
    except WebhookSignatureError as exc:
        logger.warning(json.dumps({"event": "pey_webhook_invalid_signature", "error": str(exc)}))
        return _json_response(401, {"error": str(exc)})

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return _json_response(400, {"error": "Invalid JSON body"})

    if not isinstance(payload, dict):
        return _json_response(400, {"error": "JSON body must be an object"})

    event_type = str(payload.get("type", "")).strip()
    if not event_type:
        return _json_response(400, {"error": "Missing webhook event type"})

    if event_type not in SUPPORTED_PAYMENT_EVENTS:
        logger.info(json.dumps({"event": "pey_webhook_ignored_type", "type": event_type}))
        return _json_response(200, {"status": "ignored", "type": event_type})

    pey_reference = _extract_reference(payload)
    if not pey_reference:
        return _json_response(400, {"error": "Missing charge reference in webhook payload"})

    try:
        status_code, resp_body = reconcile_paid_transaction(
            pey_reference, payload, require_amount=True
        )
        return _json_response(status_code, resp_body)
    except Exception as exc:
        logger.error(
            json.dumps(
                {
                    "event": "pey_webhook_internal_error",
                    "pey_reference": pey_reference,
                    "error": str(exc),
                }
            )
        )
        return _json_response(500, {"error": "Internal error processing webhook"})
