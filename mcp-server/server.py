import hashlib
import hmac
import json
import logging
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

# MCP stdio servers must log to stderr so stdout remains reserved for JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pulsopay-mcp")

mcp = _MCPServer("pulsopay")


def _build_ssl_context() -> ssl.SSLContext:
    """Use certifi or macOS system CA bundle so TLS verification succeeds cleanly."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    system_ca = Path("/etc/ssl/cert.pem")
    if system_ca.is_file():
        return ssl.create_default_context(cafile=str(system_ca))
    return ssl.create_default_context()


def _sign_hmac(message: str, secret: str) -> dict[str, str]:
    """Build X-PulsoPay-Timestamp and X-PulsoPay-Signature HMAC-SHA256 headers."""
    timestamp = str(int(time.time()))
    signature = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.{message}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        "X-PulsoPay-Timestamp": timestamp,
        "X-PulsoPay-Signature": signature,
    }


def _request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    raw_body: str | None = None,
) -> dict[str, Any]:
    """Execute an HTTPS JSON request against AWS API Gateway."""
    req_headers: dict[str, str] = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data_bytes = None
    if raw_body is not None:
        req_headers["Content-Type"] = "application/json"
        data_bytes = raw_body.encode("utf-8")
    elif payload is not None:
        req_headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    req = urllib.request.Request(url=url, data=data_bytes, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=15, context=_build_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        raise RuntimeError(f"AWS API error HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to reach AWS API: {exc.reason}") from exc


def _require_config() -> dict[str, str]:
    """Read and validate required runtime environment variables."""
    aws_api_url = os.environ.get("AWS_API_URL", "").strip().rstrip("/")
    pey_api_key = os.environ.get("PEY_API_KEY", "").strip()
    store_id = os.environ.get("DEFAULT_STORE_ID", "default-store").strip()
    wc_callback_url = os.environ.get("WC_CALLBACK_URL", "").strip()
    wc_shared_secret = os.environ.get("WC_SHARED_SECRET", "").strip()

    if not aws_api_url:
        raise ValueError("AWS_API_URL environment variable is required")
    if not wc_shared_secret:
        raise ValueError("WC_SHARED_SECRET environment variable is required")

    return {
        "aws_api_url": aws_api_url,
        "pey_api_key": pey_api_key,
        "store_id": store_id,
        "wc_callback_url": wc_callback_url,
        "wc_shared_secret": wc_shared_secret,
    }


@mcp.tool()
def create_codi_charge(
    order_id: str,
    amount_mxn: float,
    mode: str = "qr",
    phone: str | None = None,
) -> dict[str, Any]:
    """Create a CoDi charge (QR or 10-digit Push) via the HMAC-authenticated AWS API Gateway."""
    cfg = _require_config()
    if not cfg["pey_api_key"]:
        raise ValueError("PEY_API_KEY environment variable is required")
    if not cfg["wc_callback_url"]:
        raise ValueError("WC_CALLBACK_URL environment variable is required")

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
        "store_id": cfg["store_id"],
        "order_id": clean_order_id,
        "amount_cents": amount_cents,
        "type": clean_mode,
        "wc_callback_url": cfg["wc_callback_url"],
        "pey_api_key": cfg["pey_api_key"],
        "concept": f"Pedido #{clean_order_id}",
    }

    if clean_mode == "push":
        digits = re.sub(r"\D", "", phone or "")
        if len(digits) != 10:
            raise ValueError("phone must be a 10-digit number when mode is 'push'")
        payload["phone"] = digits

    raw_body = json.dumps(payload, separators=(",", ":"))
    headers = _sign_hmac(raw_body, cfg["wc_shared_secret"])
    return _request_json("POST", f"{cfg['aws_api_url']}/charges", headers=headers, raw_body=raw_body)


@mcp.tool()
def check_codi_status(pey_reference: str) -> dict[str, Any]:
    """Check the live status of a CoDi charge via GET /charges/{reference}."""
    aws_api_url = os.environ.get("AWS_API_URL", "").strip().rstrip("/")
    if not aws_api_url:
        raise ValueError("AWS_API_URL environment variable is required")

    clean_ref = str(pey_reference).strip()
    if not clean_ref:
        raise ValueError("pey_reference is required")

    url = f"{aws_api_url}/charges/{urllib.parse.quote(clean_ref)}"
    return _request_json("GET", url)


@mcp.tool()
def get_codi_savings_report(store_id: str = "") -> dict[str, Any]:
    """Get total CoDi volume collected and 3.5% fee savings via HMAC-signed GET /metrics/savings."""
    cfg = _require_config()
    clean_store_id = str(store_id).strip() or cfg["store_id"]
    headers = _sign_hmac(f"GET:/metrics/savings:{clean_store_id}", cfg["wc_shared_secret"])
    url = f"{cfg['aws_api_url']}/metrics/savings?store_id={urllib.parse.quote(clean_store_id)}"
    return _request_json("GET", url, headers=headers)


@mcp.tool()
def reissue_expired_charge(
    order_id: str,
    amount_mxn: float,
    mode: str = "qr",
    phone: str | None = None,
    previous_pey_reference: str | None = None,
) -> dict[str, Any]:
    """Reissue a CoDi charge (QR or Push) after verifying an optional previous reference is not PAID or active."""
    if previous_pey_reference and previous_pey_reference.strip():
        prev_status = check_codi_status(previous_pey_reference.strip())
        state = prev_status.get("status")
        if state == "PAID":
            return {
                "reissued": False,
                "order_id": str(order_id).strip(),
                "error": "Previous charge is already PAID",
                "previous_charge": prev_status,
            }
        if state == "PENDING" and int(prev_status.get("remaining_seconds") or 0) > 0:
            return {
                "reissued": False,
                "order_id": str(order_id).strip(),
                "reason": "Previous charge is still active",
                "previous_charge": prev_status,
            }

    new_charge = create_codi_charge(
        order_id=order_id,
        amount_mxn=amount_mxn,
        mode=mode,
        phone=phone,
    )
    return {
        "reissued": True,
        "previous_pey_reference": previous_pey_reference,
        "new_charge": new_charge,
    }


if __name__ == "__main__":
    logger.info("Starting PulsoPay MCP server (API Gateway mode)")
    mcp.run()
