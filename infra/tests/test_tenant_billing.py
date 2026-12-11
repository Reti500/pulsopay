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
import tenant_billing  # noqa: E402


class TestTenantBilling(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["TABLE_NAME"] = "PeyCodiTransactions"
        os.environ["TENANTS_TABLE_NAME"] = "PulsoPayTenants"
        os.environ["PLATFORM_PEY_API_KEY"] = "sk_live_platform_test"
        os.environ.pop("CLOUD_MONTHLY_PRICE_CENTS", None)
        os.environ.pop("CLOUD_YEARLY_PRICE_CENTS", None)

    @patch("tenant_billing._get_table")
    @patch("tenant_billing.PeyClient")
    def test_subscribe_uses_1_cent_default_and_creates_charge(
        self, mock_client_cls: MagicMock, mock_get_table: MagicMock
    ) -> None:
        mock_client = mock_client_cls.return_value
        mock_client.create_qr_charge.return_value = {
            "pey_reference": "SUBQR001",
            "qr_data": '{"TYP":20}',
            "deep_link": None,
            "charge_type": "qr",
            "raw": {"id": "SUBQR001"},
        }
        mock_table = MagicMock()
        mock_get_table.return_value = mock_table

        event = {
            "body": json.dumps(
                {
                    "store_id": "nueva-tienda.mx",
                    "site_url": "https://nueva-tienda.mx",
                    "plan": "cloud_monthly",
                    "type": "qr",
                }
            )
        }
        resp = tenant_billing.subscribe_handler(event, None)
        self.assertEqual(resp["statusCode"], 201)

        body = json.loads(resp["body"])
        self.assertEqual(body["amount_cents"], 1)
        self.assertEqual(body["pey_reference"], "SUBQR001")
        mock_client.create_qr_charge.assert_called_once()
        self.assertEqual(mock_client.create_qr_charge.call_args.kwargs["amount_mxn"], 0.01)

        saved_item = mock_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(saved_item["tx_kind"], "SUBSCRIPTION")
        self.assertEqual(saved_item["tenant_store_id"], "nueva-tienda.mx")
        self.assertEqual(saved_item["allowed_callback_host"], "nueva-tienda.mx")
        self.assertTrue(len(saved_item["pending_wc_shared_secret"]) == 64)

    @patch("tenant_billing._get_table")
    @patch("tenant_billing.PeyClient")
    def test_subscribe_respects_hidden_price_env_override(
        self, mock_client_cls: MagicMock, mock_get_table: MagicMock
    ) -> None:
        os.environ["CLOUD_MONTHLY_PRICE_CENTS"] = "2900"
        mock_client = mock_client_cls.return_value
        mock_client.create_qr_charge.return_value = {
            "pey_reference": "SUBQR002",
            "qr_data": '{"TYP":20}',
            "deep_link": None,
            "charge_type": "qr",
            "raw": {"id": "SUBQR002"},
        }
        mock_get_table.return_value = MagicMock()

        resp = tenant_billing.subscribe_handler(
            {
                "body": json.dumps(
                    {
                        "store_id": "tienda-pro.mx",
                        "site_url": "https://tienda-pro.mx",
                        "plan": "cloud_monthly",
                        "type": "qr",
                    }
                )
            },
            None,
        )
        self.assertEqual(resp["statusCode"], 201)
        self.assertEqual(json.loads(resp["body"])["amount_cents"], 2900)
        self.assertEqual(mock_client.create_qr_charge.call_args.kwargs["amount_mxn"], 29.0)

    @patch("pey_webhook._get_tenants_table")
    @patch("pey_webhook._get_table")
    def test_webhook_activates_tenant_subscription(
        self, mock_get_table: MagicMock, mock_get_tenants_table: MagicMock
    ) -> None:
        mock_tx_table = MagicMock()
        mock_tx_table.get_item.return_value = {
            "Item": {
                "pey_reference": "SUBQR001",
                "store_id": "__platform__",
                "tenant_store_id": "nueva-tienda.mx",
                "amount_cents": Decimal("1"),
                "status": "PENDING",
                "tx_kind": "SUBSCRIPTION",
                "plan": "cloud_monthly",
                "duration_days": Decimal("30"),
                "allowed_callback_host": "nueva-tienda.mx",
                "pending_wc_shared_secret": "tenant_secret_abc",
            }
        }
        mock_tenants_table = MagicMock()
        mock_get_table.return_value = mock_tx_table
        mock_get_tenants_table.return_value = mock_tenants_table

        code, body = pey_webhook.reconcile_paid_transaction(
            "SUBQR001", {"amount": 0.01, "datePaid": 1796960000}, require_amount=True
        )
        self.assertEqual(code, 200)
        self.assertTrue(body["tenant_activated"])
        mock_tenants_table.put_item.assert_called_once()
        tenant_item = mock_tenants_table.put_item.call_args.kwargs["Item"]
        self.assertEqual(tenant_item["store_id"], "nueva-tienda.mx")
        self.assertEqual(tenant_item["status"], "ACTIVE")
        self.assertEqual(tenant_item["wc_shared_secret"], "tenant_secret_abc")

    @patch("tenant_billing._get_table")
    def test_activation_claims_secret_once(self, mock_get_table: MagicMock) -> None:
        now_ts = int(time.time())
        mock_table = MagicMock()
        mock_table.get_item.side_effect = [
            {
                "Item": {
                    "pey_reference": "SUBQR001",
                    "tx_kind": "SUBSCRIPTION",
                    "tenant_store_id": "nueva-tienda.mx",
                    "plan": "cloud_monthly",
                    "amount_cents": Decimal("1"),
                    "status": "PAID",
                    "paid_at": Decimal(now_ts),
                    "duration_days": Decimal("30"),
                    "expires_at": Decimal(now_ts + 500),
                    "pending_wc_shared_secret": "one_time_secret_123",
                    "credentials_claimed": False,
                }
            },
            {
                "Item": {
                    "pey_reference": "SUBQR001",
                    "tx_kind": "SUBSCRIPTION",
                    "tenant_store_id": "nueva-tienda.mx",
                    "plan": "cloud_monthly",
                    "amount_cents": Decimal("1"),
                    "status": "PAID",
                    "expires_at": Decimal(now_ts + 500),
                    "pending_wc_shared_secret": "one_time_secret_123",
                    "credentials_claimed": True,
                }
            },
        ]
        mock_get_table.return_value = mock_table

        first = tenant_billing.activation_status_handler(
            {"pathParameters": {"reference": "SUBQR001"}}, None
        )
        self.assertEqual(first["statusCode"], 200)
        first_body = json.loads(first["body"])
        self.assertEqual(first_body["wc_shared_secret"], "one_time_secret_123")
        self.assertFalse(first_body["credentials_claimed"])

        second = tenant_billing.activation_status_handler(
            {"pathParameters": {"reference": "SUBQR001"}}, None
        )
        self.assertEqual(second["statusCode"], 200)
        second_body = json.loads(second["body"])
        self.assertTrue(second_body["credentials_claimed"])
        self.assertNotIn("wc_shared_secret", second_body)


if __name__ == "__main__":
    unittest.main()
