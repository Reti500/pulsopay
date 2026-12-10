import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

import simulate_webhook  # noqa: E402


class TestSimulateWebhookLambda(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["DEMO_SIMULATE_SECRET"] = "demo_secret_123"

    def test_disabled_when_secret_unset_returns_403(self) -> None:
        os.environ["DEMO_SIMULATE_SECRET"] = ""
        resp = simulate_webhook.handler({"headers": {}, "body": "{}"}, None)
        self.assertEqual(resp["statusCode"], 403)

    def test_invalid_header_returns_401(self) -> None:
        resp = simulate_webhook.handler(
            {
                "headers": {"X-Demo-Secret": "wrong"},
                "body": json.dumps({"pey_reference": "01QR100"}),
            },
            None,
        )
        self.assertEqual(resp["statusCode"], 401)

    def test_missing_reference_returns_400(self) -> None:
        resp = simulate_webhook.handler(
            {
                "headers": {"X-Demo-Secret": "demo_secret_123"},
                "body": json.dumps({}),
            },
            None,
        )
        self.assertEqual(resp["statusCode"], 400)

    @patch("simulate_webhook.reconcile_paid_transaction")
    def test_valid_simulation_calls_reconcile_flow(self, mock_reconcile: MagicMock) -> None:
        mock_reconcile.return_value = (
            200,
            {"status": "PAID", "pey_reference": "01QR100", "wc_notified": True},
        )

        resp = simulate_webhook.handler(
            {
                "headers": {"x-demo-secret": "demo_secret_123"},
                "body": json.dumps({"pey_reference": "01QR100"}),
            },
            None,
        )
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertTrue(body["simulated"])
        self.assertEqual(body["status"], "PAID")
        mock_reconcile.assert_called_once()


if __name__ == "__main__":
    unittest.main()
