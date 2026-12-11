import base64
import json
import logging
import os
import secrets
import time
from typing import Any
from urllib.parse import urlparse

from pey_client import PeyApiError, PeyClient
from security import validate_callback_url

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CHARGE_EXPIRATION_SECONDS = 600
PLAN_DURATIONS = {
    "cloud_monthly": 30,
    "cloud_yearly": 365,
}


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Build an HTTP API Gateway v2 JSON response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _get_table():
    """Return the PeyCodiTransactions DynamoDB Table resource lazily."""
    import boto3

    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _get_plan_price_cents(plan: str) -> int:
    """Resolve plan price in cents from hidden env vars, defaulting to 1 cent ($0.01 MXN) for demo."""
    env_key = (
        "CLOUD_YEARLY_PRICE_CENTS"
        if plan == "cloud_yearly"
        else "CLOUD_MONTHLY_PRICE_CENTS"
    )
    raw = os.environ.get(env_key, "1").strip()
    try:
        cents = int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {env_key} configuration") from exc
    if cents <= 0:
        raise ValueError(f"{env_key} must be positive")
    return cents


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body")
    if raw_body is None:
        raise ValueError("Request body is required")
    if isinstance(raw_body, dict):
        return raw_body
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object")
    return parsed


def subscribe_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Create a CoDi charge to subscribe/activate a store in PulsoPay Cloud."""
    platform_key = os.environ.get("PLATFORM_PEY_API_KEY", "").strip()
    if not platform_key:
        logger.error(json.dumps({"event": "tenant_subscribe_missing_platform_key"}))
        return _json_response(500, {"error": "Platform billing is not configured"})

    try:
        body = _parse_body(event)
        store_id = str(body.get("store_id", "")).strip()
        site_url = str(body.get("site_url", "")).strip()
        plan = str(body.get("plan", "cloud_monthly")).strip().lower()
        charge_type = str(body.get("type", "qr")).strip().lower()
        phone = str(body.get("phone", "")).strip() or None

        if not store_id:
            raise ValueError("store_id is required")
        if plan not in PLAN_DURATIONS:
            raise ValueError("plan must be 'cloud_monthly' or 'cloud_yearly'")
        if charge_type not in ("qr", "push"):
            raise ValueError("type must be 'qr' or 'push'")
        if charge_type == "push" and not phone:
            raise ValueError("phone is required when type is 'push'")

        validated_site = validate_callback_url(site_url)
        allowed_host = (urlparse(validated_site).hostname or "").strip().lower()
        price_cents = _get_plan_price_cents(plan)
    except (ValueError, json.JSONDecodeError) as exc:
        return _json_response(400, {"error": str(exc)})

    now_ts = int(time.time())
    order_id = f"sub-{now_ts}"
    amount_mxn = price_cents / 100.0
    concept = f"PulsoPay Cloud ({plan}) - {store_id}"

    try:
        client = PeyClient(api_key=platform_key)
        if charge_type == "qr":
            pey_result = client.create_qr_charge(
                amount_mxn=amount_mxn,
                concept=concept,
                expiration_seconds=CHARGE_EXPIRATION_SECONDS,
                num_ref=str(now_ts)[-7:],
                metadata={"tx_kind": "SUBSCRIPTION", "store_id": store_id, "plan": plan},
            )
        else:
            pey_result = client.create_push_charge(
                amount_mxn=amount_mxn,
                phone=phone,
                concept=concept,
                expiration_seconds=CHARGE_EXPIRATION_SECONDS,
                num_ref=str(now_ts)[-7:],
                metadata={"tx_kind": "SUBSCRIPTION", "store_id": store_id, "plan": plan},
            )
    except ValueError as exc:
        return _json_response(400, {"error": str(exc)})
    except PeyApiError as exc:
        upstream_status = exc.status_code if 400 <= exc.status_code < 500 else 502
        return _json_response(upstream_status, {"error": exc.message})

    pey_reference = pey_result.get("pey_reference")
    if not pey_reference:
        return _json_response(502, {"error": "PEY API did not return a charge reference"})

    expires_at = now_ts + CHARGE_EXPIRATION_SECONDS
    pending_secret = secrets.token_hex(32)

    item: dict[str, Any] = {
        "pey_reference": str(pey_reference),
        "store_id": "__platform__",
        "tenant_store_id": store_id,
        "order_id": order_id,
        "amount_cents": price_cents,
        "charge_type": charge_type,
        "status": "PENDING",
        "tx_kind": "SUBSCRIPTION",
        "plan": plan,
        "duration_days": PLAN_DURATIONS[plan],
        "allowed_callback_host": allowed_host,
        "pending_wc_shared_secret": pending_secret,
        "credentials_claimed": False,
        "created_at": now_ts,
        "expires_at": expires_at,
        "wc_callback_url": validated_site,
    }
    if pey_result.get("qr_data"):
        item["qr_data"] = pey_result["qr_data"]
    if pey_result.get("deep_link"):
        item["deep_link"] = pey_result["deep_link"]

    try:
        table = _get_table()
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(pey_reference)",
        )
    except Exception as exc:
        logger.error(json.dumps({"event": "tenant_subscribe_ddb_error", "error": str(exc)}))
        return _json_response(500, {"error": "Failed to persist subscription charge"})

    return _json_response(
        201,
        {
            "pey_reference": str(pey_reference),
            "store_id": store_id,
            "plan": plan,
            "amount_cents": price_cents,
            "charge_type": charge_type,
            "status": "PENDING",
            "qr_data": pey_result.get("qr_data"),
            "deep_link": pey_result.get("deep_link"),
            "created_at": now_ts,
            "expires_at": expires_at,
        },
    )


def activation_status_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Poll subscription activation status and claim isolated tenant credentials once PAID."""
    path_params = event.get("pathParameters") or {}
    reference = str(path_params.get("reference", "")).strip()
    if not reference:
        return _json_response(400, {"error": "reference path parameter is required"})

    try:
        table = _get_table()
        item = table.get_item(Key={"pey_reference": reference}).get("Item")
        if not item or item.get("tx_kind") != "SUBSCRIPTION":
            return _json_response(404, {"error": "Subscription charge not found"})

        now_ts = int(time.time())
        expires_at = int(item.get("expires_at", 0))
        status = str(item.get("status", "PENDING"))

        if status == "PENDING" and expires_at > 0 and now_ts >= expires_at:
            try:
                table.update_item(
                    Key={"pey_reference": reference},
                    UpdateExpression="SET #s = :expired",
                    ConditionExpression="#s = :pending",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":expired": "EXPIRED", ":pending": "PENDING"},
                )
                status = "EXPIRED"
            except Exception as exc:
                if (
                    getattr(exc, "response", {}).get("Error", {}).get("Code")
                    == "ConditionalCheckFailedException"
                ):
                    refetched = table.get_item(Key={"pey_reference": reference}).get("Item")
                    if refetched:
                        item = refetched
                        status = str(item.get("status", status))
                else:
                    raise

        response_payload: dict[str, Any] = {
            "pey_reference": reference,
            "store_id": item.get("tenant_store_id"),
            "plan": item.get("plan"),
            "amount_cents": int(item.get("amount_cents", 0)),
            "status": status,
            "remaining_seconds": max(0, expires_at - now_ts) if status == "PENDING" else 0,
        }

        if status == "PAID":
            if item.get("credentials_claimed") is True:
                response_payload["credentials_claimed"] = True
            else:
                try:
                    table.update_item(
                        Key={"pey_reference": reference},
                        UpdateExpression="SET credentials_claimed = :claimed",
                        ConditionExpression="attribute_not_exists(credentials_claimed) OR credentials_claimed = :unclaimed",
                        ExpressionAttributeValues={":claimed": True, ":unclaimed": False},
                    )
                    response_payload["credentials_claimed"] = False
                    response_payload["wc_shared_secret"] = item.get("pending_wc_shared_secret", "")
                    response_payload["license_expires_at"] = (
                        int(item.get("paid_at") or now_ts)
                        + int(item.get("duration_days", 30)) * 86400
                    )
                except Exception as exc:
                    if (
                        getattr(exc, "response", {}).get("Error", {}).get("Code")
                        == "ConditionalCheckFailedException"
                    ):
                        response_payload["credentials_claimed"] = True
                    else:
                        raise

        return _json_response(200, response_payload)
    except Exception as exc:
        logger.error(json.dumps({"event": "tenant_activation_error", "error": str(exc)}))
        return _json_response(500, {"error": "Failed to check activation status"})
