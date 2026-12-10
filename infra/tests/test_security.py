import hashlib
import hmac
import sys
import time
import unittest
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from security import AuthError, validate_callback_url, verify_store_hmac  # noqa: E402


class TestSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = "wc_secret_test_123"

    def _sign(self, message: str, ts: str | None = None) -> dict[str, str]:
        timestamp = ts or str(int(time.time()))
        sig = hmac.new(
            self.secret.encode("utf-8"),
            f"{timestamp}.{message}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return {
            "X-PulsoPay-Timestamp": timestamp,
            "X-PulsoPay-Signature": sig,
        }

    def test_verify_store_hmac_accepts_valid_headers(self) -> None:
        headers = self._sign('{"amount_cents":1000}')
        verify_store_hmac(headers, '{"amount_cents":1000}', self.secret)

    def test_verify_store_hmac_rejects_expired_timestamp(self) -> None:
        old_ts = str(int(time.time()) - 400)
        headers = self._sign("payload", ts=old_ts)
        with self.assertRaises(AuthError):
            verify_store_hmac(headers, "payload", self.secret)

    def test_verify_store_hmac_rejects_tampered_message(self) -> None:
        headers = self._sign("payload-a")
        with self.assertRaises(AuthError):
            verify_store_hmac(headers, "payload-b", self.secret)

    def test_validate_callback_url_allows_public_https(self) -> None:
        url = validate_callback_url("https://buildershop.softwaregambit.com/wc-api/pey_codi_webhook")
        self.assertTrue(url.startswith("https://"))

    def test_validate_callback_url_blocks_http_and_ssrf_targets(self) -> None:
        for bad_url in (
            "http://buildershop.softwaregambit.com/wc-api/pey_codi_webhook",
            "https://169.254.169.254/latest/meta-data/",
            "https://127.0.0.1/admin",
            "https://10.0.0.1/internal",
            "https://localhost/hook",
            "https://service.internal/hook",
        ):
            with self.assertRaises(ValueError):
                validate_callback_url(bad_url)

    def test_validate_callback_url_enforces_allowlist(self) -> None:
        url = validate_callback_url(
            "https://buildershop.softwaregambit.com/wc-api/pey_codi_webhook",
            allowed_hosts_csv="buildershop.softwaregambit.com",
        )
        self.assertIn("buildershop.softwaregambit.com", url)

        with self.assertRaises(ValueError):
            validate_callback_url(
                "https://evil.example.com/hook",
                allowed_hosts_csv="buildershop.softwaregambit.com",
            )


if __name__ == "__main__":
    unittest.main()
