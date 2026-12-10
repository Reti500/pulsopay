import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

import create_charge  # noqa: E402
from pey_client import PeyApiError  # noqa: E402


def _signed_headers(raw_body: str, secret: str) -> dict[str, str]:
    ts = str(int(time.time()))
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{ts}.{raw_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        "X-PulsoPay-Timestamp": ts,
        "X-PulsoPay-Signature": sig,
    }


class TestCreateChargeLambda(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = "wc_shared_secret_test"
        os.environ["TABLE_NAME"] = "PeyCodiTransactions"
        os.environ["WC_SHARED_SECRET"] = self.secret
        os.environ["ALLOWED_CALLBACK_HOSTS"] = ""

    @patch("create_charge._get_table")
    @patch("create_charge.PeyClient")
    def test_create_qr_charge_success(
        self, mock_client_cls: MagicMock, mock_get_table: MagicMock
    ) -> None:
        mock_client = mock_client_cls.return_value
        mock_client.create_qr_charge.return_value = {
            "pey_reference": "01QRREF999",
            "qr_data": "data:image/png;base64,QR",
            "deep_link": "codi://pay/01QRREF999",
            "charge_type": "qr",
            "raw": {"codiQrId": "01QRREF999", "qrCode": "data:image/png;base64,QR"},
        }
        mock_table = MagicMock()
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "store_id": "tienda-1",
                "order_id": "105",
                "amount_cents": 25050,
                "type": "qr",
                "wc_callback_url": "https://mitienda.mx/wc-api/pey_codi_webhook",
                "pey_api_key": "pey_live_secret",
            }
        )

        resp = create_charge.handler(
            {"body": raw_body, "headers": _signed_headers(raw_body, self.secret)}, None
        )
        self.assertEqual(resp["statusCode"], 201)

        body = json.loads(resp["body"])
        self.assertEqual(body["pey_reference"], "01QRREF999")
        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(body["amount_cents"], 25050)
        self.assertEqual(body["expires_at"] - body["created_at"], 600)

        mock_client.create_qr_charge.assert_called_once()
        self.assertEqual(mock_client.create_qr_charge.call_args.kwargs["amount_mxn"], 250.5)
        mock_table.put_item.assert_called_once()
        saved_item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(saved_item["status"], "PENDING")
        self.assertEqual(saved_item["store_id"], "tienda-1")
        self.assertEqual(saved_item["order_id"], "105")
        self.assertNotIn("pey_api_key", saved_item)

    @patch("create_charge._get_table")
    @patch("create_charge.PeyClient")
    def test_create_push_charge_success(
        self, mock_client_cls: MagicMock, mock_get_table: MagicMock
    ) -> None:
        mock_client = mock_client_cls.return_value
        mock_client.create_push_charge.return_value = {
            "pey_reference": "01PNREF888",
            "qr_data": None,
            "deep_link": None,
            "charge_type": "push",
            "raw": {"transactionId": "01PNREF888", "status": "pending"},
        }
        mock_table = MagicMock()
        mock_get_table.return_value = mock_table

        raw_body = json.dumps(
            {
                "store_id": "tienda-1",
                "order_id": "106",
                "amount_cents": 10000,
                "type": "push",
                "phone": "5512345678",
                "wc_callback_url": "https://mitienda.mx/wc-api/pey_codi_webhook",
                "pey_api_key": "pey_live_secret",
            }
        )

        resp = create_charge.handler(
            {"body": raw_body, "headers": _signed_headers(raw_body, self.secret)}, None
        )
        self.assertEqual(resp["statusCode"], 201)
        mock_client.create_push_charge.assert_called_once()
        self.assertEqual(mock_client.create_push_charge.call_args.kwargs["phone"], "5512345678")

    def test_missing_hmac_returns_401(self) -> None:
        raw_body = json.dumps({"store_id": "tienda-1"})
        resp = create_charge.handler({"body": raw_body, "headers": {}}, None)
        self.assertEqual(resp["statusCode"], 401)

    def test_ssrf_callback_url_returns_400(self) -> None:
        raw_body = json.dumps(
            {
                "store_id": "tienda-1",
                "order_id": "107",
                "amount_cents": 5000,
                "type": "qr",
                "wc_callback_url": "https://169.254.169.254/latest/meta-data/",
                "pey_api_key": "pey_live_secret",
            }
        )
        resp = create_charge.handler(
            {"body": raw_body, "headers": _signed_headers(raw_body, self.secret)}, None
        )
        self.assertEqual(resp["statusCode"], 400)

    def test_validation_error_missing_phone_for_push(self) -> None:
        raw_body = json.dumps(
            {
                "store_id": "tienda-1",
                "order_id": "107",
                "amount_cents": 5000,
                "type": "push",
                "wc_callback_url": "https://mitienda.mx/wc-api/pey_codi_webhook",
                "pey_api_key": "pey_live_secret",
            }
        )

        resp = create_charge.handler(
            {"body": raw_body, "headers": _signed_headers(raw_body, self.secret)}, None
        )
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("phone", json.loads(resp["body"])["error"])

    @patch("create_charge.PeyClient")
    def test_pey_api_error_returns_upstream_status(self, mock_client_cls: MagicMock) -> None:
        mock_client = mock_client_cls.return_value
        mock_client.create_qr_charge.side_effect = PeyApiError(
            status_code=401,
            message="PEY API returned HTTP 401",
            response_body='{"error":"unauthorized"}',
        )

        raw_body = json.dumps(
            {
                "store_id": "tienda-1",
                "order_id": "108",
                "amount_cents": 5000,
                "type": "qr",
                "wc_callback_url": "https://mitienda.mx/wc-api/pey_codi_webhook",
                "pey_api_key": "bad_key",
            }
        )

        resp = create_charge.handler(
            {"body": raw_body, "headers": _signed_headers(raw_body, self.secret)}, None
        )
        self.assertEqual(resp["statusCode"], 401)


if __name__ == "__main__":
    unittest.main()
