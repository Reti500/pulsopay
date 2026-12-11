import base64
import json
import logging
import os
import time
from typing import Any

from pey_client import PeyApiError, PeyClient
from security import (
    AuthError,
    resolve_store_shared_secret,
    validate_callback_url,
    verify_store_hmac,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CHARGE_EXPIRATION_SECONDS = 600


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

    table_name = os.environ["TABLE_NAME"]
    return boto3.resource("dynamodb").Table(table_name)


def _extract_raw_body(event: dict[str, Any]) -> str:
    """Extract raw body string exactly as sent for HMAC verification and JSON parsing."""
    raw_body = event.get("body")
    if raw_body is None:
        raise ValueError("Request body is required")
    if isinstance(raw_body, dict):
        return json.dumps(raw_body, separators=(",", ":"))
    if event.get("isBase64Encoded"):
        return base64.b64decode(raw_body).decode("utf-8")
    return str(raw_body)


def _parse_body(raw_body: str) -> dict[str, Any]:
    """Parse JSON object from raw request body."""
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("Request body must be a JSON object")
    return parsed


def _validate_payload(
    body: dict[str, Any], allowed_hosts_csv: str = ""
) -> dict[str, Any]:
    """Validate and normalize inputs for POST /charges."""
    store_id = str(body.get("store_id", "")).strip()
    order_id = str(body.get("order_id", "")).strip()
    wc_callback_url = str(body.get("wc_callback_url", "")).strip()
    pey_api_key = str(body.get("pey_api_key", "")).strip()
    charge_type = str(body.get("type", "")).strip().lower()
    phone = str(body.get("phone", "")).strip() or None
    concept = str(body.get("concept", "")).strip() or f"Pedido #{order_id}"
    bank_account_id = str(body.get("bank_account_id", "")).strip() or None

    if not store_id:
        raise ValueError("store_id is required")
    if not order_id:
        raise ValueError("order_id is required")
    wc_callback_url = validate_callback_url(wc_callback_url, allowed_hosts_csv)
    if not pey_api_key:
        raise ValueError("pey_api_key is required")
    if charge_type not in ("qr", "push"):
        raise ValueError("type must be 'qr' or 'push'")

    raw_amount = body.get("amount_cents")
    if isinstance(raw_amount, bool) or not isinstance(raw_amount, int) or raw_amount <= 0:
        raise ValueError("amount_cents must be a positive integer")

    if charge_type == "push" and not phone:
        raise ValueError("phone is required when type is 'push'")

    return {
        "store_id": store_id,
        "order_id": order_id,
        "amount_cents": raw_amount,
        "charge_type": charge_type,
        "phone": phone,
        "wc_callback_url": wc_callback_url,
        "pey_api_key": pey_api_key,
        "concept": concept,
        "bank_account_id": bank_account_id,
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Create a CoDi charge in PEY and persist it in DynamoDB with 10-minute expiration."""
    try:
        raw_body = _extract_raw_body(event)
    except ValueError as exc:
        return _json_response(400, {"error": str(exc)})

    try:
        body = _parse_body(raw_body)
    except (ValueError, json.JSONDecodeError) as exc:
        logger.warning(json.dumps({"event": "create_charge_validation_error", "error": str(exc)}))
        return _json_response(400, {"error": str(exc)})

    store_id = str(body.get("store_id", "")).strip()
    try:
        shared_secret, allowed_hosts = resolve_store_shared_secret(store_id)
        verify_store_hmac(
            headers=event.get("headers") or {},
            message=raw_body,
            shared_secret=shared_secret,
        )
    except RuntimeError as exc:
        logger.error(json.dumps({"event": "create_charge_config_error", "error": str(exc)}))
        return _json_response(500, {"error": "Server authentication not configured"})
    except AuthError as exc:
        logger.warning(json.dumps({"event": "create_charge_unauthorized", "error": str(exc)}))
        return _json_response(401, {"error": str(exc)})

    try:
        params = _validate_payload(body, allowed_hosts_csv=allowed_hosts)
    except ValueError as exc:
        logger.warning(json.dumps({"event": "create_charge_validation_error", "error": str(exc)}))
        return _json_response(400, {"error": str(exc)})

    amount_mxn = params["amount_cents"] / 100.0
    metadata = {
        "store_id": params["store_id"],
        "order_id": params["order_id"],
    }

    try:
        client = PeyClient(api_key=params["pey_api_key"])
        if params["charge_type"] == "qr":
            pey_result = client.create_qr_charge(
                amount_mxn=amount_mxn,
                concept=params["concept"],
                expiration_seconds=CHARGE_EXPIRATION_SECONDS,
                num_ref=params["order_id"],
                bank_account_id=params["bank_account_id"],
                metadata=metadata,
            )
        else:
            pey_result = client.create_push_charge(
                amount_mxn=amount_mxn,
                phone=params["phone"],
                concept=params["concept"],
                expiration_seconds=CHARGE_EXPIRATION_SECONDS,
                num_ref=params["order_id"],
                bank_account_id=params["bank_account_id"],
                metadata=metadata,
            )
    except ValueError as exc:
        logger.warning(json.dumps({"event": "create_charge_client_validation", "error": str(exc)}))
        return _json_response(400, {"error": str(exc)})
    except PeyApiError as exc:
        logger.error(
            json.dumps(
                {
                    "event": "create_charge_pey_error",
                    "status_code": exc.status_code,
                    "message": exc.message,
                }
            )
        )
        upstream_status = exc.status_code if 400 <= exc.status_code < 500 else 502
        return _json_response(
            upstream_status,
            {"error": exc.message, "details": exc.response_body},
        )

    pey_reference = pey_result.get("pey_reference")
    if not pey_reference:
        logger.error(
            json.dumps(
                {
                    "event": "create_charge_missing_reference",
                    "raw_keys": sorted(list((pey_result.get("raw") or {}).keys())),
                }
            )
        )
        return _json_response(
            502,
            {
                "error": "PEY API response did not include a recognized charge reference",
                "pey_raw": pey_result.get("raw"),
            },
        )

    now_ts = int(time.time())
    expires_at = now_ts + CHARGE_EXPIRATION_SECONDS

    item: dict[str, Any] = {
        "pey_reference": str(pey_reference),
        "store_id": params["store_id"],
        "order_id": params["order_id"],
        "amount_cents": params["amount_cents"],
        "charge_type": params["charge_type"],
        "status": "PENDING",
        "created_at": now_ts,
        "expires_at": expires_at,
        "wc_callback_url": params["wc_callback_url"],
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
        logger.error(
            json.dumps(
                {
                    "event": "create_charge_ddb_error",
                    "pey_reference": str(pey_reference),
                    "error": str(exc),
                }
            )
        )
        return _json_response(500, {"error": "Failed to persist transaction"})

    logger.info(
        json.dumps(
            {
                "event": "create_charge_success",
                "pey_reference": str(pey_reference),
                "store_id": params["store_id"],
                "order_id": params["order_id"],
                "charge_type": params["charge_type"],
                "amount_cents": params["amount_cents"],
            }
        )
    )

    return _json_response(
        201,
        {
            "pey_reference": str(pey_reference),
            "status": "PENDING",
            "amount_cents": params["amount_cents"],
            "charge_type": params["charge_type"],
            "qr_data": pey_result.get("qr_data"),
            "deep_link": pey_result.get("deep_link"),
            "created_at": now_ts,
            "expires_at": expires_at,
            "pey_raw": pey_result.get("raw"),
        },
    )
