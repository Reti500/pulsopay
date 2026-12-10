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

        mock_table.update_item.assert_called_once()
        mock_notify_wc.assert_called_once()
        wc_call = mock_notify_wc.call_args.kwargs
        self.assertEqual(wc_call["callback_url"], "https://tienda.mx/wc-api/pey_codi_webhook")
        self.assertEqual(wc_call["payload"]["amount_cents"], 15000)
        self.assertEqual(wc_call["shared_secret"], "wc_hmac_secret")

    def test_invalid_signature_returns_401(self) -> None:
        raw_body = json.dumps({"type": "codi.qr.payment_received", "codiQrId": "01QR123"})
        headers = {
            "webhook-id": "msg_002",
            "webhook-timestamp": str(int(time.time())),
            "webhook-signature": "v1,invalidSignature==",
        }

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 401)

    @patch("pey_webhook.notify_woocommerce")
    @patch("pey_webhook._get_table")
    def test_idempotent_when_already_paid(
        self, mock_get_table: MagicMock, mock_notify_wc: MagicMock
    ) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR123",
                "status": "PAID",
            }
        }
        mock_get_table.return_value = mock_table

        raw_body = json.dumps({"type": "codi.pn.payment_received", "transactionId": "01QR123"})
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

        raw_body = json.dumps({"type": "codi.qr.payment_received", "codiQrId": "01MISSING"})
        headers = _sign_standard_webhook(
            raw_body, self.secret, "msg_004", str(int(time.time()))
        )

        resp = pey_webhook.handler({"body": raw_body, "headers": headers}, None)
        self.assertEqual(resp["statusCode"], 404)


if __name__ == "__main__":
    unittest.main()
