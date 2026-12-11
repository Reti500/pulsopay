import hashlib
import hmac
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

MCP_DIR = Path(__file__).resolve().parent.parent
if str(MCP_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_DIR))

if "mcp.server.fastmcp" not in sys.modules:
    mcp_mod = types.ModuleType("mcp")
    mcp_server_mod = types.ModuleType("mcp.server")
    mcp_fastmcp_mod = types.ModuleType("mcp.server.fastmcp")

    class _DummyFastMCP:
        def __init__(self, name: str) -> None:
            self.name = name

        def tool(self):
            return lambda fn: fn

        def run(self) -> None:
            return None

    mcp_fastmcp_mod.FastMCP = _DummyFastMCP
    sys.modules["mcp"] = mcp_mod
    sys.modules["mcp.server"] = mcp_server_mod
    sys.modules["mcp.server.fastmcp"] = mcp_fastmcp_mod

import server  # noqa: E402


class _FakeHttpResponse:
    def __init__(self, body: dict) -> None:
        self._bytes = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class TestPulsoPayMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["AWS_API_URL"] = "https://api.example.com"
        os.environ["DEFAULT_STORE_ID"] = "tienda-mcp"
        os.environ["PEY_API_KEY"] = "pey_test_key"
        os.environ["WC_SHARED_SECRET"] = "wc_secret_test"
        os.environ["WC_CALLBACK_URL"] = "https://tienda.mx/wc-api/pey_codi_webhook"

    @patch("urllib.request.urlopen")
    def test_create_codi_charge_signs_hmac_and_posts(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _FakeHttpResponse(
            {"pey_reference": "01QR999", "status": "PENDING"}
        )

        result = server.create_codi_charge(order_id="401", amount_mxn=150.5, mode="qr")
        self.assertEqual(result["pey_reference"], "01QR999")

        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.example.com/charges")
        raw_body = req.data.decode("utf-8")
        ts = req.get_header("X-pulsopay-timestamp")
        sig = req.get_header("X-pulsopay-signature")
        expected_sig = hmac.new(
            b"wc_secret_test", f"{ts}.{raw_body}".encode("utf-8"), hashlib.sha256
        ).hexdigest()
        self.assertEqual(sig, expected_sig)

        sent = json.loads(raw_body)
        self.assertEqual(sent["amount_cents"], 15050)
        self.assertEqual(sent["store_id"], "tienda-mcp")

    def test_create_codi_charge_validates_push_phone(self) -> None:
        with self.assertRaises(ValueError):
            server.create_codi_charge(order_id="402", amount_mxn=50, mode="push", phone="123")

    @patch("urllib.request.urlopen")
    def test_check_codi_status_queries_api_gateway(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _FakeHttpResponse(
            {"pey_reference": "01QR999", "status": "PAID"}
        )

        result = server.check_codi_status("01QR999")
        self.assertEqual(result["status"], "PAID")
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.example.com/charges/01QR999")

    @patch("urllib.request.urlopen")
    def test_get_codi_savings_report_signs_hmac(self, mock_urlopen: MagicMock) -> None:
        mock_urlopen.return_value = _FakeHttpResponse(
            {"store_id": "tienda-mcp", "estimated_savings_mxn": 35.0}
        )

        result = server.get_codi_savings_report("tienda-mcp")
        self.assertEqual(result["estimated_savings_mxn"], 35.0)
        req = mock_urlopen.call_args[0][0]
        ts = req.get_header("X-pulsopay-timestamp")
        sig = req.get_header("X-pulsopay-signature")
        expected_sig = hmac.new(
            b"wc_secret_test",
            f"{ts}.GET:/metrics/savings:tienda-mcp".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        self.assertEqual(sig, expected_sig)

    @patch("server.create_codi_charge")
    @patch("server.check_codi_status")
    def test_reissue_blocks_paid_and_supports_push_reissue(
        self, mock_check: MagicMock, mock_create: MagicMock
    ) -> None:
        mock_check.return_value = {"status": "PAID"}
        blocked = server.reissue_expired_charge(
            order_id="403", amount_mxn=100, mode="push", phone="5512345678", previous_pey_reference="01PAID"
        )
        self.assertFalse(blocked["reissued"])
        mock_create.assert_not_called()

        mock_check.return_value = {"status": "EXPIRED", "remaining_seconds": 0}
        mock_create.return_value = {"pey_reference": "01NEWPUSH", "status": "PENDING"}
        reissued = server.reissue_expired_charge(
            order_id="403", amount_mxn=100, mode="push", phone="5512345678", previous_pey_reference="01EXP"
        )
        self.assertTrue(reissued["reissued"])
        mock_create.assert_called_once_with(
            order_id="403", amount_mxn=100, mode="push", phone="5512345678"
        )


if __name__ == "__main__":
    unittest.main()
