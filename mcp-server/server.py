import hashlib
import hmac
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from mcp.server.fastmcp import FastMCP

# MCP stdio servers must log to stderr so stdout remains reserved for JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pulsopay-mcp")

AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
TABLE_NAME = os.environ.get("TABLE_NAME", "PeyCodiTransactions")
ORDER_ID_INDEX_NAME = "OrderIdIndex"
TRADITIONAL_FEE_RATE = 0.035

mcp = FastMCP("pulsopay")


def get_table() -> Any:
    """Return the DynamoDB Table resource for PeyCodiTransactions."""
    return boto3.resource("dynamodb", region_name=AWS_REGION).Table(TABLE_NAME)


def _post_json(
    url: str, payload: dict[str, Any], shared_secret: str = ""
) -> dict[str, Any]:
    """Send a JSON POST request (optionally HMAC-signed) and return parsed JSON."""
    raw_body = json.dumps(payload, separators=(",", ":"))
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if shared_secret:
        timestamp = str(int(time.time()))
        signature = hmac.new(
            shared_secret.encode("utf-8"),
            f"{timestamp}.{raw_body}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        headers["X-PulsoPay-Timestamp"] = timestamp
        headers["X-PulsoPay-Signature"] = signature

    req = urllib.request.Request(
        url=url,
        data=raw_body.encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        raise RuntimeError(f"AWS API error HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to reach AWS API: {exc.reason}") from exc


def _serialize_tx(item: dict[str, Any], now_ts: int) -> dict[str, Any]:
    """Normalize a DynamoDB transaction item into JSON-friendly primitives."""
    amount_cents = int(item.get("amount_cents", 0))
    expires_at = int(item.get("expires_at", 0))
    status = str(item.get("status", "PENDING"))
    remaining_seconds = max(0, expires_at - now_ts) if status == "PENDING" else 0

    result: dict[str, Any] = {
        "pey_reference": str(item.get("pey_reference", "")),
        "store_id": item.get("store_id"),
        "order_id": item.get("order_id"),
        "amount_cents": amount_cents,
        "amount_mxn": round(amount_cents / 100.0, 2),
        "charge_type": item.get("charge_type"),
        "status": status,
        "created_at": int(item.get("created_at", 0)),
        "expires_at": expires_at,
        "remaining_seconds": remaining_seconds,
    }
    if item.get("paid_at") is not None:
        result["paid_at"] = int(item["paid_at"])
    if item.get("qr_data"):
        result["qr_data"] = item["qr_data"]
    if item.get("deep_link"):
        result["deep_link"] = item["deep_link"]
    return result


@mcp.tool()
def create_codi_charge(
    order_id: str,
    amount_mxn: float,
    mode: str = "qr",
    phone: str | None = None,
) -> dict[str, Any]:
    """Create a CoDi charge (QR or 10-digit Push) via AWS API Gateway + PEY."""
    aws_api_url = os.environ.get("AWS_API_URL", "").strip().rstrip("/")
    pey_api_key = os.environ.get("PEY_API_KEY", "").strip()
    store_id = os.environ.get("DEFAULT_STORE_ID", "default-store").strip()
    wc_callback_url = os.environ.get("WC_CALLBACK_URL", "").strip()
    wc_shared_secret = os.environ.get("WC_SHARED_SECRET", "").strip()

    if not aws_api_url:
        raise ValueError("AWS_API_URL environment variable is required")
    if not pey_api_key:
        raise ValueError("PEY_API_KEY environment variable is required")
    if not wc_callback_url:
        raise ValueError("WC_CALLBACK_URL environment variable is required")
    if not wc_shared_secret:
        raise ValueError("WC_SHARED_SECRET environment variable is required")

    clean_order_id = str(order_id).strip()
    if not clean_order_id:
        raise ValueError("order_id must not be empty")

    amount_cents = int(round(float(amount_mxn) * 100))
    if amount_cents <= 0:
        raise ValueError("amount_mxn must be greater than 0")

    clean_mode = mode.strip().lower()
    if clean_mode not in ("qr", "push"):
        raise ValueError("mode must be 'qr' or 'push'")

    payload: dict[str, Any] = {
        "store_id": store_id,
        "order_id": clean_order_id,
        "amount_cents": amount_cents,
        "type": clean_mode,
        "wc_callback_url": wc_callback_url,
        "pey_api_key": pey_api_key,
        "concept": f"Pedido #{clean_order_id}",
    }

    if clean_mode == "push":
        digits = re.sub(r"\D", "", phone or "")
        if len(digits) != 10:
            raise ValueError("phone must be a 10-digit number when mode is 'push'")
        payload["phone"] = digits

    return _post_json(f"{aws_api_url}/charges", payload, shared_secret=wc_shared_secret)


@mcp.tool()
def check_codi_status(pey_reference: str) -> dict[str, Any]:
    """Check the live status of a CoDi charge in DynamoDB and auto-expire if past expires_at."""
    clean_ref = str(pey_reference).strip()
    if not clean_ref:
        raise ValueError("pey_reference is required")

    table = get_table()
    response = table.get_item(Key={"pey_reference": clean_ref})
    item = response.get("Item")
    if not item:
        return {"found": False, "pey_reference": clean_ref, "error": "Transaction not found"}

    now_ts = int(time.time())
    expires_at = int(item.get("expires_at", 0))

    if item.get("status") == "PENDING" and expires_at > 0 and now_ts >= expires_at:
        try:
            table.update_item(
                Key={"pey_reference": clean_ref},
                UpdateExpression="SET #s = :expired",
                ConditionExpression="#s = :pending",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":expired": "EXPIRED", ":pending": "PENDING"},
            )
            item["status"] = "EXPIRED"
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                refetched = table.get_item(Key={"pey_reference": clean_ref}).get("Item")
                if refetched:
                    item = refetched
            else:
                raise

    serialized = _serialize_tx(item, now_ts)
    serialized["found"] = True
    return serialized


@mcp.tool()
def get_codi_savings_report(store_id: str) -> dict[str, Any]:
    """Return total CoDi volume collected and estimated 3.5% fee savings for a store_id."""
    clean_store_id = str(store_id).strip() or os.environ.get("DEFAULT_STORE_ID", "default-store")
    table = get_table()

    items: list[dict[str, Any]] = []
    query_kwargs: dict[str, Any] = {
        "IndexName": ORDER_ID_INDEX_NAME,
        "KeyConditionExpression": Key("store_id").eq(clean_store_id),
    }

    while True:
        response = table.query(**query_kwargs)
        items.extend(response.get("Items") or [])
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key

    paid_items = [item for item in items if item.get("status") == "PAID"]
    total_collected_cents = sum(int(item.get("amount_cents", 0)) for item in paid_items)
    total_collected_mxn = round(total_collected_cents / 100.0, 2)
    estimated_savings_cents = int(round(total_collected_cents * TRADITIONAL_FEE_RATE))
    estimated_savings_mxn = round(total_collected_mxn * TRADITIONAL_FEE_RATE, 2)

    return {
        "store_id": clean_store_id,
        "total_transactions_count": len(items),
        "paid_transactions_count": len(paid_items),
        "total_collected_cents": total_collected_cents,
        "total_collected_mxn": total_collected_mxn,
        "estimated_savings_cents": estimated_savings_cents,
        "estimated_savings_mxn": estimated_savings_mxn,
        "comparison_fee_rate": TRADITIONAL_FEE_RATE,
        "currency": "MXN",
    }


@mcp.tool()
def reissue_expired_charge(order_id: str) -> dict[str, Any]:
    """Reissue a new CoDi charge for an order whose previous charge expired."""
    clean_order_id = str(order_id).strip()
    if not clean_order_id:
        raise ValueError("order_id is required")

    store_id = os.environ.get("DEFAULT_STORE_ID", "default-store").strip()
    table = get_table()

    response = table.query(
        IndexName=ORDER_ID_INDEX_NAME,
        KeyConditionExpression=Key("store_id").eq(store_id) & Key("order_id").eq(clean_order_id),
    )
    items = response.get("Items") or []
    if not items:
        return {
            "reissued": False,
            "order_id": clean_order_id,
            "error": "No existing CoDi charges found for this order_id",
        }

    if any(item.get("status") == "PAID" for item in items):
        return {
            "reissued": False,
            "order_id": clean_order_id,
            "error": "Order already has a PAID CoDi transaction",
        }

    latest = max(items, key=lambda item: int(item.get("created_at", 0)))
    now_ts = int(time.time())
    expires_at = int(latest.get("expires_at", 0))

    if latest.get("status") == "PENDING" and now_ts < expires_at:
        return {
            "reissued": False,
            "order_id": clean_order_id,
            "reason": "Latest charge is still active",
            "active_charge": _serialize_tx(latest, now_ts),
        }

    amount_mxn = int(latest.get("amount_cents", 0)) / 100.0
    mode = str(latest.get("charge_type") or "qr")
    if mode == "push":
        return {
            "reissued": False,
            "order_id": clean_order_id,
            "error": "Cannot reissue push charge automatically because phone number is not stored in DynamoDB; call create_codi_charge with phone.",
        }

    new_charge = create_codi_charge(order_id=clean_order_id, amount_mxn=amount_mxn, mode=mode)
    return {
        "reissued": True,
        "previous_pey_reference": latest.get("pey_reference"),
        "new_charge": new_charge,
    }


if __name__ == "__main__":
    logger.info("Starting PulsoPay MCP server (table=%s, region=%s)", TABLE_NAME, AWS_REGION)
    mcp.run()
