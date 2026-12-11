import json
import logging
import os
from typing import Any

from security import AuthError, resolve_store_shared_secret, verify_store_hmac

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

ORDER_ID_INDEX_NAME = "OrderIdIndex"
TRADITIONAL_FEE_RATE = 0.035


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


def _query_store_transactions(table: Any, store_id: str) -> list[dict[str, Any]]:
    """Query all transactions for a store_id from OrderIdIndex with pagination."""
    items: list[dict[str, Any]] = []
    query_kwargs: dict[str, Any] = {
        "IndexName": ORDER_ID_INDEX_NAME,
        "KeyConditionExpression": "store_id = :sid",
        "ExpressionAttributeValues": {":sid": store_id},
    }

    while True:
        response = table.query(**query_kwargs)
        items.extend(response.get("Items") or [])
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key

    return items


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Calculate total PAID CoDi volume and 3.5% fee savings for a store_id."""
    query_params = event.get("queryStringParameters") or {}
    store_id = str(query_params.get("store_id", "")).strip()
    if not store_id:
        return _json_response(400, {"error": "store_id query parameter is required"})

    try:
        shared_secret, _ = resolve_store_shared_secret(store_id)
        verify_store_hmac(
            headers=event.get("headers") or {},
            message=f"GET:/metrics/savings:{store_id}",
            shared_secret=shared_secret,
        )
    except RuntimeError as exc:
        logger.error(json.dumps({"event": "get_savings_config_error", "error": str(exc)}))
        return _json_response(500, {"error": "Server authentication not configured"})
    except AuthError as exc:
        logger.warning(json.dumps({"event": "get_savings_unauthorized", "error": str(exc)}))
        return _json_response(401, {"error": str(exc)})

    try:
        table = _get_table()
        items = _query_store_transactions(table, store_id)
    except Exception as exc:
        logger.error(
            json.dumps(
                {
                    "event": "get_savings_error",
                    "store_id": store_id,
                    "error": str(exc),
                }
            )
        )
        return _json_response(500, {"error": "Failed to query savings metrics"})

    paid_items = [item for item in items if item.get("status") == "PAID"]
    total_collected_cents = sum(int(item.get("amount_cents", 0)) for item in paid_items)
    total_collected_mxn = round(total_collected_cents / 100.0, 2)
    estimated_savings_cents = int(round(total_collected_cents * TRADITIONAL_FEE_RATE))
    estimated_savings_mxn = round(total_collected_mxn * TRADITIONAL_FEE_RATE, 2)

    logger.info(
        json.dumps(
            {
                "event": "get_savings_success",
                "store_id": store_id,
                "paid_transactions_count": len(paid_items),
                "total_collected_cents": total_collected_cents,
            }
        )
    )

    return _json_response(
        200,
        {
            "store_id": store_id,
            "paid_transactions_count": len(paid_items),
            "total_collected_cents": total_collected_cents,
            "total_collected_mxn": total_collected_mxn,
            "estimated_savings_cents": estimated_savings_cents,
            "estimated_savings_mxn": estimated_savings_mxn,
            "comparison_fee_rate": TRADITIONAL_FEE_RATE,
            "currency": "MXN",
        },
    )
