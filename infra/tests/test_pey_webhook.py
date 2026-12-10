import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

import pey_webhook  # noqa: E402


def _sign_standard_webhook(
    raw_body: str, secret: str, webhook_id: str, timestamp: str
) -> dict[str, str]:
    raw_secret = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    key_bytes = base64.b64decode(raw_secret)
    signed = f"{webhook_id}.{timestamp}.{raw_body}".encode("utf-8")
    sig = base64.b64encode(hmac.new(key_bytes, signed, hashlib.sha256).digest()).decode("utf-8")
    return {
        "webhook-id": webhook_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": f"v1,{sig}",
    }


class TestPeyWebhookLambda(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = "whsec_" + base64.b64encode(b"super_secret_key_32bytes!").decode("utf-8")
        os.environ["TABLE_NAME"] = "PeyCodiTransactions"
        os.environ["PEY_WEBHOOK_SECRET"] = self.secret
        os.environ["WC_SHARED_SECRET"] = "wc_hmac_secret"

    @patch("pey_webhook.notify_woocommerce", return_value=True)
    @patch("pey_webhook._get_table")
    def test_valid_webhook_marks_paid_and_notifies_wc(
        self, mock_get_table: MagicMock, mock_notify_wc: MagicMock
    ) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR123",
                "store_id": "tienda-1",
                "order_id": "201",
                "amount_cents": Decimal("15000"),
                "status": "PENDING",
                "wc_callback_url": "https://tienda.mx/wc-api/pey_codi_webhook",
            }
        }
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "type": "codi.qr.payment_received",
                "codiQrId": "01QR123",
                "amount": 150,
                "datePaid": 1790724818,
            }
        )
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_001", str(int(time.time()))
        )

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "PAID")
        self.assertTrue(body["wc_notified"])

        self.assertEqual(mock_table.update_item.call_count, 2)
        mock_notify_wc.assert_called_once()

    @patch("pey_webhook.notify_woocommerce", return_value=False)
    @patch("pey_webhook._get_table")
    def test_failed_wc_callback_returns_502_and_allows_retry(
        self, mock_get_table: MagicMock, mock_notify_wc: MagicMock
    ) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR123",
                "store_id": "tienda-1",
                "order_id": "201",
                "amount_cents": Decimal("15000"),
                "status": "PAID",
                "wc_notified": False,
                "wc_callback_url": "https://tienda.mx/wc-api/pey_codi_webhook",
            }
        }
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "type": "codi.qr.payment_received",
                "id": "01QR123",
                "amount": 150,
            }
        )
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_retry", str(int(time.time()))
        )

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 502)
        mock_notify_wc.assert_called_once()

    def test_invalid_signature_returns_401(self) -> None:
        raw_body = json.dumps({"type": "codi.qr.payment_received", "codiQrId": "01QR123"})
        headers = {
            "webhook-id": "msg_002",
            "webhook-timestamp": str(int(time.time())),
            "webhook-signature": "v1,invalidSignature==",
        }

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 401)

    def test_missing_type_returns_400(self) -> None:
        raw_body = json.dumps({"codiQrId": "01QR123", "amount": 150})
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_notype", str(int(time.time()))
        )
        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 400)

    @patch("pey_webhook._get_table")
    def test_amount_mismatch_returns_400(self, mock_get_table: MagicMock) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR123",
                "amount_cents": Decimal("15000"),
                "status": "PENDING",
            }
        }
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "type": "codi.qr.payment_received",
                "codiQrId": "01QR123",
                "amount": 1,
            }
        )
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_mismatch", str(int(time.time()))
        )
        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 400)
        mock_table.update_item.assert_not_called()

    @patch("pey_webhook.notify_woocommerce")
    @patch("pey_webhook._get_table")
    def test_idempotent_when_already_paid_and_notified(
        self, mock_get_table: MagicMock, mock_notify_wc: MagicMock
    ) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR123",
                "amount_cents": Decimal("10000"),
                "status": "PAID",
                "wc_notified": True,
            }
        }
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "type": "codi.pn.payment_received",
                "data": {"transactionId": "01QR123", "amount": 100},
            }
        )
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_003", str(int(time.time()))
        )

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "already_paid")
        self.assertTrue(body["idempotent"])
        mock_table.update_item.assert_not_called()
        mock_notify_wc.assert_not_called()

    @patch("pey_webhook._get_table")
    def test_unknown_reference_returns_404(self, mock_get_table: MagicMock) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {}
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {"type": "codi.qr.payment_received", "codiQrId": "01MISSING", "amount": 10}
        )
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_004", str(int(time.time()))
        )

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 404)


if __name__ == "__main__":
    unittest.main()
