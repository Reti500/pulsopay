import hashlib
import hmac
import ipaddress
import os
import time
from typing import Any
from urllib.parse import urlparse


class AuthError(Exception):
    """Raised when HMAC authentication or tenant license validation fails."""


def _get_tenants_table():
    """Return the PulsoPayTenants DynamoDB Table resource lazily when configured."""
    table_name = os.environ.get("TENANTS_TABLE_NAME", "").strip()
    if not table_name:
        return None
    import boto3

    return boto3.resource("dynamodb").Table(table_name)


def resolve_tenant_config(store_id: str) -> dict[str, Any] | None:
    """Look up a tenant record in PulsoPayTenants by store_id, or return None if absent."""
    clean_store_id = (store_id or "").strip()
    if not clean_store_id:
        return None

    table = _get_tenants_table()
    if table is None:
        return None

    response = table.get_item(Key={"store_id": clean_store_id})
    item = response.get("Item")
    return item if isinstance(item, dict) else None


def resolve_store_shared_secret(
    store_id: str, check_expiry: bool = True
) -> tuple[str, str]:
    """Resolve (wc_shared_secret, allowed_callback_hosts) for a store_id.

    If a tenant record exists in PulsoPayTenants, enforce its isolated secret and
    license validity; otherwise fall back to global WC_SHARED_SECRET / ALLOWED_CALLBACK_HOSTS.
    """
    tenant = resolve_tenant_config(store_id)
    if tenant is not None:
        if check_expiry:
            status = str(tenant.get("status", "")).upper()
            expires_at = int(tenant.get("expires_at", 0) or 0)
            if status != "ACTIVE":
                raise AuthError("Store license is not active")
            if expires_at > 0 and int(time.time()) >= expires_at:
                raise AuthError("Store license has expired")

        tenant_secret = str(tenant.get("wc_shared_secret", "")).strip()
        if not tenant_secret:
            raise RuntimeError("Tenant wc_shared_secret is not configured")

        allowed_host = str(tenant.get("allowed_callback_host", "")).strip()
        return tenant_secret, allowed_host or os.environ.get("ALLOWED_CALLBACK_HOSTS", "")

    return (
        os.environ.get("WC_SHARED_SECRET", ""),
        os.environ.get("ALLOWED_CALLBACK_HOSTS", ""),
    )


def verify_store_hmac(
    headers: dict[str, str] | None,
    message: str,
    shared_secret: str,
    tolerance_seconds: int = 300,
) -> None:
    """Verify X-PulsoPay-Timestamp and X-PulsoPay-Signature HMAC-SHA256 headers."""
    if not shared_secret:
        raise RuntimeError("WC_SHARED_SECRET is not configured")

    lowered = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    timestamp = lowered.get("x-pulsopay-timestamp", "").strip()
    signature = lowered.get("x-pulsopay-signature", "").strip().lower()

    if not timestamp or not signature:
        raise AuthError("Missing X-PulsoPay authentication headers")

    try:
        ts_int = int(timestamp)
    except ValueError as exc:
        raise AuthError("Invalid X-PulsoPay-Timestamp header") from exc

    if abs(int(time.time()) - ts_int) > tolerance_seconds:
        raise AuthError("Request timestamp outside tolerance window")

    signing_input = f"{timestamp}.{message}".encode("utf-8")
    expected = hmac.new(
        shared_secret.encode("utf-8"), signing_input, hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        raise AuthError("Invalid X-PulsoPay-Signature")


def validate_callback_url(url: str, allowed_hosts_csv: str = "") -> str:
    """Validate callback URL against SSRF vectors and optional host allowlist."""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise ValueError("wc_callback_url must use https://")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ValueError("wc_callback_url must include a valid hostname")

    if hostname in ("localhost", "metadata.google.internal") or hostname.endswith(
        (".local", ".internal", ".localhost")
    ):
        raise ValueError("wc_callback_url hostname is not permitted")

    try:
        ip_obj = ipaddress.ip_address(hostname)
    except ValueError:
        ip_obj = None

    if ip_obj is not None and (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    ):
        raise ValueError("wc_callback_url must not target private or internal IP addresses")

    allowed_hosts = [
        h.strip().lower().rstrip(".")
        for h in (allowed_hosts_csv or "").split(",")
        if h.strip()
    ]
    if allowed_hosts and hostname not in allowed_hosts:
        raise ValueError("wc_callback_url host is not in ALLOWED_CALLBACK_HOSTS")

    return cleaned
