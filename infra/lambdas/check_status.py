import json
import logging
import os
import time
from typing import Any

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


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


def _serialize_transaction(item: dict[str, Any], now_ts: int) -> dict[str, Any]:
    """Convert DynamoDB item types into a clean JSON-serializable response dict."""
    expires_at = int(item.get("expires_at", 0))
    status = str(item.get("status", "PENDING"))
    remaining_seconds = max(0, expires_at - now_ts) if status == "PENDING" else 0

    payload: dict[str, Any] = {
        "pey_reference": str(item.get("pey_reference", "")),
        "store_id": item.get("store_id"),
        "order_id": item.get("order_id"),
        "amount_cents": int(item.get("amount_cents", 0)),
        "charge_type": item.get("charge_type"),
        "status": status,
        "created_at": int(item.get("created_at", 0)),
        "expires_at": expires_at,
        "remaining_seconds": remaining_seconds,
    }
    if item.get("paid_at") is not None:
        payload["paid_at"] = int(item["paid_at"])
    return payload


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Return charge status and expire PENDING charges once expires_at has elapsed."""
    path_params = event.get("pathParameters") or {}
    reference = str(path_params.get("reference", "")).strip()
    if not reference:
        return _json_response(400, {"error": "reference path parameter is required"})

    try:
        table = _get_table()
        response = table.get_item(Key={"pey_reference": reference})
        item = response.get("Item")
        if not item:
            return _json_response(404, {"error": "Transaction not found", "pey_reference": reference})

        now_ts = int(time.time())
        expires_at = int(item.get("expires_at", 0))

        if item.get("status") == "PENDING" and expires_at > 0 and now_ts >= expires_at:
            try:
                table.update_item(
                    Key={"pey_reference": reference},
                    UpdateExpression="SET #s = :expired",
                    ConditionExpression="#s = :pending",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":expired": "EXPIRED", ":pending": "PENDING"},
                )
                item["status"] = "EXPIRED"
                logger.info(
                    json.dumps(
                        {
                            "event": "charge_expired",
                            "pey_reference": reference,
                            "expires_at": expires_at,
                        }
                    )
                )
            except Exception as exc:
                if (
                    getattr(exc, "response", {}).get("Error", {}).get("Code")
                    == "ConditionalCheckFailedException"
                ):
                    refetched = table.get_item(Key={"pey_reference": reference}).get("Item")
                    if refetched:
                        item = refetched
                else:
                    raise

        return _json_response(200, _serialize_transaction(item, now_ts))
    except Exception as exc:
        logger.error(
            json.dumps(
                {
                    "event": "check_status_error",
                    "pey_reference": reference,
                    "error": str(exc),
                }
            )
        )
        return _json_response(500, {"error": "Failed to check charge status"})
