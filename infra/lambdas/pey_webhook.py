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

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

REFERENCE_KEYS = ("codiQrId", "transactionId", "pey_reference")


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
    """Extract the PEY charge reference from a webhook or simulation payload."""
    for key in REFERENCE_KEYS:
        val = payload.get(key)
        if val not in (None, ""):
            return str(val)
    return None


def reconcile_paid_transaction(
    pey_reference: str, raw_payload: dict[str, Any]
) -> tuple[int, dict[str, Any]]:
    """Idempotently mark a transaction as PAID in DynamoDB and notify WooCommerce."""
    table = _get_table()
    response = table.get_item(Key={"pey_reference": pey_reference})
    item = response.get("Item")
    if not item:
        return 404, {"error": "Transaction not found", "pey_reference": pey_reference}

    if item.get("status") == "PAID":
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

    paid_at = int(raw_payload.get("datePaid") or time.time())
    try:
        table.update_item(
            Key={"pey_reference": pey_reference},
            UpdateExpression="SET #s = :paid, paid_at = :paid_at",
            ConditionExpression="#s <> :paid",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":paid": "PAID", ":paid_at": paid_at},
        )
    except Exception as exc:
        if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return 200, {
                "status": "already_paid",
                "pey_reference": pey_reference,
                "idempotent": True,
            }
        raise

    shared_secret = os.environ.get("WC_SHARED_SECRET", "")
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

    logger.info(
        json.dumps(
            {
                "event": "transaction_marked_paid",
                "pey_reference": pey_reference,
                "order_id": item.get("order_id"),
                "wc_notified": wc_notified,
            }
        )
    )
    return 200, {
        "status": "PAID",
        "pey_reference": pey_reference,
        "wc_notified": wc_notified,
    }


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

    event_type = payload.get("type", "")
    if event_type and event_type not in ("codi.qr.payment_received", "codi.pn.payment_received"):
        logger.info(json.dumps({"event": "pey_webhook_ignored_type", "type": event_type}))
        return _json_response(200, {"status": "ignored", "type": event_type})

    pey_reference = _extract_reference(payload)
    if not pey_reference:
        return _json_response(400, {"error": "Missing charge reference in webhook payload"})

    try:
        status_code, resp_body = reconcile_paid_transaction(pey_reference, payload)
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
