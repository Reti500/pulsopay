import hashlib
import hmac
import ipaddress
import time
from urllib.parse import urlparse


class AuthError(Exception):
    """Raised when HMAC authentication fails."""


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
