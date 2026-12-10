import json
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

LAMBDAS_DIR = Path(__file__).resolve().parent.parent / "lambdas"
if str(LAMBDAS_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDAS_DIR))

import get_savings  # noqa: E402


class TestGetSavingsLambda(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["TABLE_NAME"] = "PeyCodiTransactions"

    def test_missing_store_id_returns_400(self) -> None:
        resp = get_savings.handler({"queryStringParameters": {}}, None)
        self.assertEqual(resp["statusCode"], 400)

    @patch("get_savings._get_table")
    def test_aggregates_paid_transactions_across_pages(self, mock_get_table: MagicMock) -> None:
        mock_table = MagicMock()
        mock_table.query.side_effect = [
            {
                "Items": [
                    {"pey_reference": "1", "status": "PAID", "amount_cents": Decimal("100000")},
                    {"pey_reference": "2", "status": "PENDING", "amount_cents": Decimal("50000")},
                ],
                "LastEvaluatedKey": {"pey_reference": "2"},
            },
            {
                "Items": [
                    {"pey_reference": "3", "status": "PAID", "amount_cents": Decimal("200000")},
                    {"pey_reference": "4", "status": "EXPIRED", "amount_cents": Decimal("30000")},
                ],
            },
        ]
        mock_get_table.return_value = mock_table

        resp = get_savings.handler({"queryStringParameters": {"store_id": "tienda-1"}}, None)
        self.assertEqual(resp["statusCode"], 200)

        body = json.loads(resp["body"])
        self.assertEqual(body["store_id"], "tienda-1")
        self.assertEqual(body["paid_transactions_count"], 2)
        self.assertEqual(body["total_collected_cents"], 300000)
        self.assertEqual(body["total_collected_mxn"], 3000.0)
        self.assertEqual(body["estimated_savings_cents"], 10500)
        self.assertEqual(body["estimated_savings_mxn"], 105.0)
        self.assertEqual(body["comparison_fee_rate"], 0.035)
        self.assertEqual(body["currency"], "MXN")
        self.assertEqual(mock_table.query.call_count, 2)

    @patch("get_savings._get_table")
    def test_empty_store_returns_zero_totals(self, mock_get_table: MagicMock) -> None:
        mock_table = MagicMock()
        mock_table.query.return_value = {"Items": []}
        mock_get_table.return_value = mock_table

        resp = get_savings.handler({"queryStringParameters": {"store_id": "nueva"}}, None)
        self.assertEqual(resp["statusCode"], 200)
        body = json.loads(resp["body"])
        self.assertEqual(body["paid_transactions_count"], 0)
        self.assertEqual(body["total_collected_cents"], 0)
        self.assertEqual(body["estimated_savings_mxn"], 0.0)


if __name__ == "__main__":
    unittest.main()
