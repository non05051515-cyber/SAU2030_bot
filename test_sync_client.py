import contextlib
import importlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import payment_execution
import storefront
import sync_client


class Response:
    def __init__(self, status, payload):
        self.status = status
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class SyncClientTests(unittest.TestCase):
    def test_disabled_never_calls_transport(self):
        def forbidden(*_args, **_kwargs):
            raise AssertionError("disabled sync must not perform network I/O")

        client = sync_client.SyncClient(enabled=False, secret="", opener=forbidden)
        with self.assertRaises(sync_client.SyncError) as error:
            client.get_state(7)
        self.assertEqual(error.exception.code, "disabled")

    def test_short_secret_keeps_sync_disabled(self):
        def forbidden(*_args, **_kwargs):
            raise AssertionError("an invalid secret must not perform network I/O")

        client = sync_client.SyncClient(enabled=True, secret="short", opener=forbidden)
        self.assertFalse(client.enabled)
        with self.assertRaises(sync_client.SyncError) as error:
            client.get_state(7)
        self.assertEqual(error.exception.code, "disabled")

    def test_request_header_payload_and_timeout(self):
        calls = []

        def opener(request, timeout):
            calls.append((request, timeout, json.loads(request.data)))
            return Response(200, {"ok": True, "balance": "12.34", "currency": "USD", "orders": []})

        client = sync_client.SyncClient(
            enabled=True, secret="s" * 32, base_url="https://soqid.app/",
            opener=opener,
        )
        result = client.get_state(123, limit=8)
        request, timeout, payload = calls[0]
        self.assertEqual(request.full_url, "https://soqid.app/api/public/sync")
        self.assertEqual(request.get_header("X-soqid-sync-secret"), "s" * 32)
        self.assertEqual(timeout, 5)
        self.assertEqual(payload, {"action": "get_state", "tg_user_id": 123, "limit": 8})
        self.assertEqual(result["balance"], "12.34")

    def test_apply_wallet_duplicate_is_returned_without_reapplying(self):
        calls = []

        def opener(request, timeout):
            calls.append(json.loads(request.data))
            return Response(200, {"ok": True, "balance": "7.00", "duplicate": True})

        client = sync_client.SyncClient(enabled=True, secret="s" * 32, opener=opener)
        result = client.apply_wallet(
            7, Decimal("-2.5"), "purchase", "purchase:sau2030_bot:order-1",
            reference="order-1",
        )
        self.assertTrue(result["duplicate"])
        self.assertEqual(calls, [{
            "action": "apply_wallet",
            "tg_user_id": 7,
            "delta": "-2.50",
            "kind": "purchase",
            "source": "sau2030_bot",
            "idempotency_key": "purchase:sau2030_bot:order-1",
            "reference": "order-1",
        }])

    def test_insufficient_balance_409_is_classified(self):
        body = json.dumps({"ok": False, "error": "insufficient_balance"}).encode()

        def opener(_request, timeout):
            raise urllib.error.HTTPError(
                "https://soqid.app/api/public/sync", 409, "Conflict", {}, io.BytesIO(body)
            )

        client = sync_client.SyncClient(enabled=True, secret="s" * 32, opener=opener)
        with self.assertRaises(sync_client.SyncError) as error:
            client.apply_wallet(7, "-1", "purchase", "key")
        self.assertEqual(error.exception.code, "insufficient_balance")
        self.assertEqual(error.exception.status, 409)

    def test_order_upsert_maps_local_status_and_usd_amount(self):
        calls = []

        def opener(request, timeout):
            calls.append(json.loads(request.data))
            return Response(200, {"ok": True})

        client = sync_client.SyncClient(enabled=True, secret="s" * 32, opener=opener)
        client.upsert_order(9, "local-1", "Product", 2, "10.5", "review")
        self.assertEqual(calls[0], {
            "action": "upsert_order",
            "tg_user_id": 9,
            "source": "sau2030_bot",
            "external_id": "local-1",
            "product_name": "Product",
            "quantity": 2,
            "total_amount": "10.50",
            "status": "pending",
        })

    def test_order_merge_deduplicates_source_and_external_id(self):
        local = [("local-1", "pid", "wallet", "10", "37.50", "paid", "2026-01-02")]
        remote = [
            {"id": "remote-local-1", "source": "sau2030_bot", "external_id": "local-1",
             "product_name": "Central product", "quantity": 1, "total_amount": "10",
             "status": "paid", "created_at": "2026-01-02"},
            {"id": "website-1", "source": "website", "external_id": "website-1",
             "product_name": "Website product", "status": "delivered",
             "created_at": "2026-01-03"},
            {"id": "bot-two-1", "source": "other_bot", "external_id": "bot-two-1",
             "product_name": "Other bot product", "status": "pending",
             "created_at": "2026-01-01"},
        ]
        store = type("Store", (), {"name": lambda _self, _pid, _cid: "Local product"})()
        orders = sync_client.merge_orders(store, 7, local, remote)
        self.assertEqual(len(orders), 3)
        self.assertEqual(
            {(order["source"], order["external_id"]) for order in orders},
            {("sau2030_bot", "local-1"), ("website", "website-1"),
             ("other_bot", "bot-two-1")},
        )
        self.assertEqual(
            next(order["product_name"] for order in orders
                 if order["source"] == "sau2030_bot"),
            "Central product",
        )

    def test_wallet_purchase_network_failure_does_not_debit_or_create_order(self):
        self._wallet_purchase_test(network_error=True)

    def test_central_usd_balance_sets_local_sar_mirror(self):
        old_path, old_ready = storefront.DB_PATH, storefront._DB_SCHEMA_READY
        with tempfile.TemporaryDirectory() as temp:
            try:
                storefront.DB_PATH = Path(temp) / "store.sqlite3"
                storefront._DB_SCHEMA_READY = False
                with storefront.db() as conn:
                    conn.execute("INSERT INTO wallets VALUES (?,?)", (7, "99.00"))
                mirrored = sync_client._mirror_balance(storefront, 7, "10.00")
                with storefront.db() as conn:
                    balance = conn.execute(
                        "SELECT balance_sar FROM wallets WHERE cid=7"
                    ).fetchone()[0]
                self.assertEqual(mirrored, Decimal("37.50"))
                self.assertEqual(balance, "37.50")
            finally:
                storefront.DB_PATH = old_path
                storefront._DB_SCHEMA_READY = old_ready

    def test_wallet_purchase_sends_usd_delta_and_mirrors_server_balance(self):
        self._wallet_purchase_test(network_error=False)

    def _wallet_purchase_test(self, network_error):
        old_path, old_ready = storefront.DB_PATH, storefront._DB_SCHEMA_READY
        old = {
            "sync_enabled": getattr(storefront, "sync_enabled", None),
            "sync_apply_wallet": getattr(storefront, "sync_apply_wallet", None),
            "sync_order": getattr(storefront, "sync_order", None),
            "can_order": storefront.can_order,
            "checkout_totals": storefront.checkout_totals,
            "selected": storefront.product_options.selected,
            "fulfill": storefront.fulfill_paid_order,
            "notify": payment_execution.notify_order,
            "event": getattr(payment_execution.EVENT, "message_id", None),
            "g": storefront.G,
        }
        fulfilled = []
        with tempfile.TemporaryDirectory() as temp:
            try:
                storefront.DB_PATH = Path(temp) / "store.sqlite3"
                storefront._DB_SCHEMA_READY = False
                with storefront.db() as conn:
                    conn.execute("INSERT INTO wallets VALUES (?,?)", (7, "100"))
                storefront.sync_enabled = lambda: True
                storefront.can_order = lambda _pid: True
                storefront.checkout_totals = lambda *_args: (
                    Decimal("37.50"), Decimal("10.00"), None, None)
                storefront.product_options.selected = lambda *_args: 1
                storefront.fulfill_paid_order = lambda *_args: fulfilled.append(True) or True
                storefront.sync_order = lambda _oid: None
                storefront.G = {"ADMIN_ID": 99}
                payment_execution.EVENT.message_id = 123
                payment_execution.notify_order = lambda *_args: None
                calls = []

                def apply(_cid, delta, kind, key, reference=None):
                    calls.append((Decimal(str(delta)), kind, key, reference))
                    if network_error:
                        raise sync_client.SyncError("network_error")
                    return {"balance": "90.00", "balance_local": "337.50"}

                storefront.sync_apply_wallet = apply
                api = type("API", (), {"call": lambda *_args, **_kwargs: {"message_id": 1}})()
                payment_execution.wallet_pay(storefront, api, 7, "pid")
                with storefront.db() as conn:
                    balance = conn.execute(
                        "SELECT balance_sar FROM wallets WHERE cid=7"
                    ).fetchone()[0]
                    order_count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
                if network_error:
                    self.assertEqual(balance, "100")
                    self.assertEqual(order_count, 0)
                    self.assertEqual(fulfilled, [])
                else:
                    self.assertEqual(balance, "337.50")
                    self.assertEqual(order_count, 1)
                    self.assertEqual(calls[0][0:2], (Decimal("-10.00"), "purchase"))
                    self.assertTrue(calls[0][2].startswith("purchase:sau2030_bot:"))
                    self.assertEqual(fulfilled, [True])
            finally:
                storefront.DB_PATH = old_path
                storefront._DB_SCHEMA_READY = old_ready
                for name, value in old.items():
                    if name == "selected":
                        storefront.product_options.selected = value
                    elif name == "fulfill":
                        storefront.fulfill_paid_order = value
                    elif name == "notify":
                        payment_execution.notify_order = value
                    elif name == "event":
                        payment_execution.EVENT.message_id = value
                    elif name == "g":
                        storefront.G = value
                    elif value is not None:
                        setattr(storefront, name, value)
                    elif hasattr(storefront, name):
                        delattr(storefront, name)

    def test_migration_dry_run_reports_without_constructing_client(self):
        migration = importlib.import_module("scripts.import_opening_balances")
        with tempfile.TemporaryDirectory() as temp:
            db_path = Path(temp) / "store.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.execute("CREATE TABLE wallets(cid INTEGER PRIMARY KEY, balance_sar TEXT)")
                conn.executemany("INSERT INTO wallets VALUES (?,?)", [(7, "37.50"), (8, "0")])
            output = io.StringIO()
            with patch.dict(os.environ, {"STORE_STATE_PATH": str(db_path)}), \
                    patch.object(migration.sync_client, "SyncClient",
                                 side_effect=AssertionError("dry-run must not connect")), \
                    contextlib.redirect_stdout(output):
                result = migration.main([])
            self.assertEqual(result, 0)
            self.assertIn("Positive local wallets: 1", output.getvalue())
            self.assertIn("37.50 SAR = 10.00 USD", output.getvalue())
            self.assertIn("Dry-run only", output.getvalue())

    def test_existing_catalog_rate_converts_sar_to_usd(self):
        self.assertEqual(storefront.RATE, Decimal("3.75"))
        self.assertEqual(Decimal("37.50") / storefront.RATE, Decimal("10"))


if __name__ == "__main__":
    unittest.main()
