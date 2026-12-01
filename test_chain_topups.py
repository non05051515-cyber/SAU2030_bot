import hashlib
import hmac
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import chain_topups as topups


BSC_ADDRESS = "0x" + "01" * 20
TRON_ADDRESS = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
TX = "a" * 64


class ChainTopupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "db.sqlite"
        env = patch.dict(topups.os.environ, {
            "AUTO_CHAIN_TOPUPS": "true",
            "BINANCE_API_KEY": "example-api-key",
            "BINANCE_API_SECRET": "example-api-secret",
            "STOCK_NOTIFICATIONS_SECRET": "test-secret-not-for-production",
            "PAYMENT_USDT_BEP20": BSC_ADDRESS,
            "PAYMENT_USDT_TRC20": TRON_ADDRESS,
        })
        env.start()
        self.addCleanup(env.stop)
        with self.db() as connection:
            topups.prepare(connection)

    def db(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def token(self, method=topups.BEP, cid=11):
        return topups.new_link("https://pay.example", cid, method, "en").rsplit("/", 1)[1]

    def quote(self, method=topups.BEP, cid=11):
        token = self.token(method, cid)
        self.assertEqual(topups.handle(self.db, token, {"amount": "3"})[0], 200)
        return token

    def rows(self):
        with self.db() as connection:
            return connection.execute("SELECT * FROM chain_topups ORDER BY id").fetchall()

    def test_signed_link_unique_quotes_and_verified_credit_retry(self):
        token = self.quote()
        self.quote(cid=12)
        rows = self.rows()
        self.assertEqual([row["units"] for row in rows], [3_000_001, 3_000_002])
        self.assertEqual(topups.handle(self.db, token.replace("11.", "12.", 1))[0], 403)
        self.assertEqual(topups.handle(self.db, token, {"txid": "0x" + TX.upper()})[0], 200)
        notify = Mock()
        receipt_id = str(topups.CREDIT_NAMESPACE + rows[0]["id"])
        response = {"receipt_id": receipt_id, "cents": 300, "balance_cents": 400}
        credit = Mock(side_effect=[(503, {}), (200, response)])
        with patch.object(topups, "verify", return_value="verified") as verify:
            self.assertTrue(topups.tick(self.db, credit, notify))
            self.assertEqual(self.rows()[0]["paid_ref"], TX)
            self.assertEqual(self.rows()[0]["credited"], 0)
            with self.db() as connection:
                connection.execute("UPDATE chain_topups SET retry_at=0")
            self.assertTrue(topups.tick(self.db, credit, notify))
            self.assertFalse(topups.tick(self.db, credit, notify))
            verify.assert_called_once()
        self.assertEqual(credit.call_args_list[0], credit.call_args_list[1])
        notify.assert_called_once_with(11, 300, 400)
        self.assertIn("has been credited", topups.handle(self.db, token)[1])

    def test_verified_reference_is_unique_per_network(self):
        for cid in (11, 12):
            topups.handle(self.db, self.quote(cid=cid), {"txid": TX})
        credit = Mock(return_value=(503, {}))
        with patch.object(topups, "verify", return_value="verified"):
            self.assertTrue(topups.tick(self.db, credit))
            self.assertTrue(topups.tick(self.db, credit))
        credit.assert_called_once()
        self.assertIsNone(self.rows()[1]["txid"])

    def test_bsc_requires_canonical_finalized_receipt_and_exact_token_payment(self):
        topups.handle(self.db, self.quote(), {"txid": TX})
        row = self.rows()[0]
        block = {"hash": "0xblock", "number": "0x10", "timestamp": hex(row["created_ms"] // 1000 + 1)}
        log = {
            "address": "0x" + topups.BSC_CONTRACT,
            "topics": ["0x" + topups.TRANSFER, "0x" + "0" * 64, "0x" + BSC_ADDRESS[2:].rjust(64, "0")],
            "data": "0x" + f'{row["units"] * 10**12:064x}',
        }
        receipt = {"transactionHash": "0x" + TX, "status": "0x1", "blockHash": block["hash"], "logs": [log]}
        with patch.object(topups, "rpc", side_effect=["0x38", receipt, block, {"number": "0x11"}, block]):
            self.assertEqual(topups.verify_chain(row), "verified")
        with patch.object(topups, "rpc", side_effect=["0x38", receipt, block, {"number": "0x0f"}]):
            self.assertEqual(topups.verify_chain(row), "pending")
        log["data"] = "0x" + "0" * 64
        with patch.object(topups, "rpc", side_effect=["0x38", receipt, block, {"number": "0x11"}, block]):
            self.assertEqual(topups.verify_chain(row), "rejected")

    def test_tron_requires_successful_solidified_usdt_transfer(self):
        topups.handle(self.db, self.quote(topups.TRON), {"txid": TX})
        row = self.rows()[0]
        self.assertEqual(topups.tron_hex(TRON_ADDRESS), topups.TRON_CONTRACT)
        receipt = {
            "id": TX, "blockTimeStamp": row["created_ms"] + 1000,
            "receipt": {"result": "SUCCESS"},
            "log": [{"address": topups.TRON_CONTRACT,
                     "topics": [topups.TRANSFER, "0" * 64, topups.tron_hex(TRON_ADDRESS).rjust(64, "0")],
                     "data": f'{row["units"]:064x}'}],
        }
        with patch.object(topups, "request_json", return_value=receipt) as call:
            self.assertEqual(topups.verify_chain(row), "verified")
            self.assertTrue(call.call_args.args[0].endswith("/walletsolidity/gettransactioninfobyid"))
            receipt["blockTimeStamp"] += topups.QUOTE_SECONDS * 1000
            self.assertEqual(topups.verify_chain(row), "rejected")

    def test_binance_must_credit_the_matching_network_address_and_exact_amount(self):
        topups.handle(self.db, self.quote(), {"txid": TX})
        row = self.rows()[0]
        deposit = {
            "txId": "0x" + TX.upper(), "coin": "USDT", "network": "BSC",
            "address": BSC_ADDRESS, "status": 1, "amount": "3.000001",
            "travelRuleStatus": 0,
        }
        with patch.object(topups, "verify_chain", return_value="verified"), patch.object(
            topups, "binance_deposit_history", return_value=[deposit],
        ):
            for change in (
                {"status": 0}, {"status": 6}, {"travelRuleStatus": 1},
                {"amount": "3.000000"}, {"network": "TRX"}, {"address": "0x" + "02" * 20},
            ):
                with self.subTest(change=change):
                    original = deposit.copy()
                    deposit.update(change)
                    self.assertEqual(topups.verify(row), "pending")
                    deposit.update(original)
            self.assertEqual(topups.verify(row), "verified")

    def test_binance_credentials_gate_availability_and_requests_are_read_only(self):
        with patch.dict(topups.os.environ, {"BINANCE_API_SECRET": ""}):
            self.assertEqual(topups.configured_address(topups.BEP), "")
        response = io.BytesIO(b"[]")
        response.status = 200
        with patch.object(topups.http.client, "HTTPSConnection") as factory:
            connection = factory.return_value
            connection.getresponse.return_value = response
            self.assertEqual(topups.binance_deposit_history(topups.BEP, TX, 1_700_000_000_000), [])
            factory.assert_called_once_with("api.binance.com", timeout=8)
            verb, path = connection.request.call_args.args
            self.assertEqual(verb, "GET")
            self.assertEqual(connection.request.call_args.kwargs["headers"]["X-MBX-APIKEY"], "example-api-key")
            endpoint, query = path.split("?", 1)
            self.assertEqual(endpoint, "/sapi/v1/capital/deposit/hisrec")
            params, signature = query.rsplit("&signature=", 1)
            self.assertIn("txId=0x" + TX, params)
            expected = hmac.new(b"example-api-secret", params.encode(), hashlib.sha256).hexdigest()
            self.assertEqual(signature, expected)
            connection.close.assert_called_once()
