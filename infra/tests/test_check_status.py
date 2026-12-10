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

import check_status  # noqa: E402


class TestCheckStatusLambda(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["TABLE_NAME"] = "PeyCodiTransactions"

    @patch("check_status._get_table")
    def test_pending_active_returns_remaining_seconds(self, mock_get_table: MagicMock) -> None:
        now_ts = int(time.time())
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR100",
                "store_id": "tienda-1",
                "order_id": "301",
                "amount_cents": Decimal("19900"),
                "charge_type": "qr",
                "status": "PENDING",
                "created_at": Decimal(now_ts - 60),
                "expires_at": Decimal(now_ts + 540),
            }
        }
        mock_get_table.return_value = mock_table

        resp = check_status.handler({"pathParameters": {"reference": "01QR100"}}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(body["amount_cents"], 19900)
        self.assertGreater(body["remaining_seconds"], 500)
        mock_table.update_item.assert_not_called()

    @patch("check_status._get_table")
    def test_pending_past_expiration_marks_expired(self, mock_get_table: MagicMock) -> None:
        now_ts = int(time.time())
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR101",
                "store_id": "tienda-1",
                "order_id": "302",
                "amount_cents": Decimal("5000"),
                "charge_type": "qr",
                "status": "PENDING",
                "created_at": Decimal(now_ts - 700),
                "expires_at": Decimal(now_ts - 100),
            }
        }
        mock_get_table.return_value = mock_table

        resp = check_status.handler({"pathParameters": {"reference": "01QR101"}}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "EXPIRED")
        self.assertEqual(body["remaining_seconds"], 0)
        mock_table.update_item.assert_called_once()

    @patch("check_status._get_table")
    def test_paid_transaction_returns_paid_at(self, mock_get_table: MagicMock) -> None:
        now_ts = int(time.time())
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "pey_reference": "01QR102",
                "store_id": "tienda-1",
                "order_id": "303",
                "amount_cents": Decimal("7500"),
                "charge_type": "push",
                "status": "PAID",
                "created_at": Decimal(now_ts - 120),
                "expires_at": Decimal(now_ts + 480),
                "paid_at": Decimal(now_ts - 30),
            }
        }
        mock_get_table.return_value = mock_table

        resp = check_status.handler({"pathParameters": {"reference": "01QR102"}}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["status"], "PAID")
        self.assertEqual(body["paid_at"], now_ts - 30)
        self.assertEqual(body["remaining_seconds"], 0)

    @patch("check_status._get_table")
    def test_missing_transaction_returns_404(self, mock_get_table: MagicMock) -> None:
        mock_table = MagicMock()
        mock_table.get_item.return_value = {}
        mock_get_table.return_value = mock_table

        resp = check_status.handler({"pathParameters": {"reference": "NOPE"}}, None)
        self.assertEqual(resp["statusCode"], 404)

    def test_missing_reference_param_returns_400(self) -> None:
        resp = check_status.handler({"pathParameters": {}}, None)
        self.assertEqual(resp["statusCode"], 400)


if __name__ == "__main__":
    unittest.main()
