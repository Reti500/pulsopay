import base64
import hmac
import json
import logging
import os
from typing import Any

from pey_webhook import reconcile_paid_transaction

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Build an HTTP API Gateway v2 JSON response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    """Decode and parse JSON request body from an HTTP API v2 event."""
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


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Simulate a PEY payment webhook when protected by X-Demo-Secret."""
    expected_secret = os.environ.get("DEMO_SIMULATE_SECRET", "").strip()
    if not expected_secret:
        return _json_response(403, {"error": "Demo webhook simulation is disabled"})

    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
    provided_secret = headers.get("x-demo-secret", "").strip()
    if not provided_secret or not hmac.compare_digest(expected_secret, provided_secret):
        logger.warning(json.dumps({"event": "simulate_webhook_unauthorized"}))
        return _json_response(401, {"error": "Invalid X-Demo-Secret header"})

    try:
        body = _parse_body(event)
    except (ValueError, json.JSONDecodeError) as exc:
        return _json_response(400, {"error": str(exc)})

    pey_reference = str(body.get("pey_reference", "")).strip()
    if not pey_reference:
        return _json_response(400, {"error": "pey_reference is required"})

    try:
        status_code, result = reconcile_paid_transaction(pey_reference, body)
        result["simulated"] = True
        logger.info(
            json.dumps(
                {
                    "event": "simulate_webhook_executed",
                    "pey_reference": pey_reference,
                    "status_code": status_code,
                }
            )
        )
        return _json_response(status_code, result)
    except Exception as exc:
        logger.error(
            json.dumps(
                {
                    "event": "simulate_webhook_error",
                    "pey_reference": pey_reference,
                    "error": str(exc),
                }
            )
        )
        return _json_response(500, {"error": "Failed to simulate webhook"})
