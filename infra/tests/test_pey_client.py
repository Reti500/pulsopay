import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

from pey_client import PeyApiError, PeyClient  # noqa: E402


class _FakeResponse:
    def __init__(self, status: int, body: dict) -> None:
        self._status = status
        self._body = json.dumps(body).encode("utf-8")

    def getcode(self) -> int:
        return self._status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class TestPeyClient(unittest.TestCase):
    def setUp(self) -> None:
        self.client = PeyClient(api_key="test_pey_key_123")

    @patch("urllib.request.urlopen")
    def test_create_qr_charge_posts_expected_request(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _FakeResponse(
            200,
            {
                "codiQrId": "01HXYZQR123",
                "qrCode": "data:image/png;base64,AAA",
                "deepLink": "codi://pay/01HXYZQR123",
            },
        )

        result = self.client.create_qr_charge(
            amount_mxn=150.5,
            concept="Pedido #101",
            expiration_seconds=600,
            num_ref="101",
        )

        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.pey.mx/codi/qr")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer test_pey_key_123")
        self.assertEqual(req.get_header("Content-type"), "application/json")

        sent_body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(
            sent_body,
            {
                "amount": 150.5,
                "concept": "Pedido #101",
                "expiration": 600,
                "numRef": "101",
            },
        )
        self.assertEqual(result["pey_reference"], "01HXYZQR123")
        self.assertEqual(result["qr_data"], "data:image/png;base64,AAA")
        self.assertEqual(result["deep_link"], "codi://pay/01HXYZQR123")
        self.assertEqual(result["charge_type"], "qr")

    @patch("urllib.request.urlopen")
    def test_create_push_charge_validates_and_posts_expected_request(
        self, mock_urlopen: MagicMock
    ) -> None:
        mock_urlopen.return_value = _FakeResponse(
            200,
            {
                "transactionId": "01M3QR5E7XHXMNZDEPFH3JAWS0",
                "status": "pending",
            },
        )

        result = self.client.create_push_charge(
            amount_mxn=100,
            phone="55-1234-5678",
            concept="Pedido #102",
            num_ref="102",
        )

        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.pey.mx/codi/pn")
        self.assertEqual(req.get_header("Authorization"), "Bearer test_pey_key_123")

        sent_body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent_body["phoneNumber"], "5512345678")
        self.assertEqual(sent_body["amount"], 100.0)
        self.assertEqual(result["pey_reference"], "01M3QR5E7XHXMNZDEPFH3JAWS0")
        self.assertEqual(result["charge_type"], "push")

    def test_create_push_charge_rejects_invalid_phone(self) -> None:
        with self.assertRaises(ValueError):
            self.client.create_push_charge(amount_mxn=100, phone="55123")

    @patch("urllib.request.urlopen")
    def test_sanitizes_long_alphanumeric_num_ref_to_7_digits(
        self, mock_urlopen: MagicMock
    ) -> None:
        mock_urlopen.return_value = _FakeResponse(200, {"codiQrId": "01QR777"})

        self.client.create_qr_charge(
            amount_mxn=10,
            concept="E2E",
            num_ref="e2e-1796889869",
        )

        req = mock_urlopen.call_args[0][0]
        sent_body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent_body["numRef"], "6889869")

    @patch("urllib.request.urlopen")
    def test_http_error_raises_pey_api_error(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.pey.mx/codi/qr",
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"invalid_api_key"}'),
        )

        with self.assertRaises(PeyApiError) as ctx:
            self.client.create_qr_charge(amount_mxn=50, concept="Test")

        self.assertEqual(ctx.exception.status_code, 401)
        self.assertIn("invalid_api_key", ctx.exception.response_body)


if __name__ == "__main__":
    unittest.main()
