import importlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_button_names import API
import wallet_deposits as deposits


class WalletDeposits(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.destinations = {
            'PAYMENT_BYBIT_PAY_ID': '123456789',
            'PAYMENT_USDT_BEP20': '0x' + 'a' * 40,
            'PAYMENT_USDT_TRC20': 'T' + 'B' * 33,
        }
        self.enterContext(patch.dict(os.environ, STORE_STATE_PATH=temp+'/test.db',
                                    PAYMENT_MODE='current', **self.destinations))
        self.bot = importlib.import_module('bot')
        self.s = self.bot.storefront
        self.enterContext(patch.object(self.s, 'DB_PATH', Path(temp)/'test.db'))
        self.enterContext(patch('sync_client.configured', return_value=False))
        self.api = API()
        self.admin = int(self.s.G['ADMIN_ID'])
        self.cid = self.admin + 2

    def tap(self, data, who=None):
        self.api.calls.clear()
        self.bot.action(self.api, who or self.cid, data)
        return self.api.calls[-1][1]

    def query(self, sql):
        with self.s.db() as db:
            return db.execute(sql).fetchall()

    def test_exact_deposit_menu_and_destinations(self):
        self.tap('wallet:topup')
        self.assertIn('topup:20', [b.get('callback_data') for b in self.api.buttons()])
        menu = self.tap('topup:20')
        self.assertIn('اختر طريقة الإيداع', menu['text'])
        rows = menu['reply_markup']['inline_keyboard']
        self.assertEqual([len(row) for row in rows], [1,1,1,1])
        self.assertEqual([r[0]['style'] for r in rows], ['success']*3 + ['danger'])
        self.assertEqual([r[0]['text'] for r in rows], ['Bybit Pay','USDT-BEP20','USDT-TRON','🏠 الرئيسية'])
        self.assertEqual(rows[-1][0]['callback_data'],'home')
        for row, dest, title in zip(rows, self.destinations.values(), ('Bybit Pay','BSC (BEP20)','TRON (TRC20)')):
            message = self.tap(row[0]['callback_data'])
            self.assertIn(title, message['text'])
            self.assertIn('5.33 USDT',message['text'])
            self.assertIn('<code>'+dest+'</code>',message['text'])
            self.assertEqual(self.api.buttons()[0]['copy_text'],{'text':dest})
            self.assertNotIn('callback_data', self.api.buttons()[0])
            self.assertEqual(self.api.buttons()[2]['callback_data'], 'topup:20.00')
        self.assertEqual(self.query('SELECT method,status FROM wallet_topups ORDER BY rowid'),
                         [('bybitid','pending'),('bep20','pending'),('trc20','pending')])

    def test_visibility_and_old_buttons(self):
        import owner_dashboard
        with self.s.db() as db:
            owner_dashboard.prepare(db)
            db.execute("INSERT INTO dashboard_methods(name,holder,account) VALUES('Old','X','old-number')")
        self.assertNotIn('Old', str(self.tap('topup:20')))
        self.tap('dash:show:w1', self.admin)
        self.assertIn('Old', str(self.tap('topup:20')))
        self.tap('dash:hide:trc20', self.admin)
        self.api.calls.clear()
        self.bot.action(self.api, self.cid, 'dash:show:trc20')
        self.assertFalse(self.api.calls)
        for route in ('topupdeposit:trc20:20','topupbybit:20','topupcrypto:20'):
            self.assertNotIn('USDT-TRON',str(self.tap(route)))
        self.assertEqual(self.query('SELECT id FROM wallet_topups'), [])
        self.tap('dash:show:trc20', self.admin)
        self.assertIn('USDT-TRON',str(self.tap('topup:20')))
        self.assertEqual(self.query('SELECT name FROM dashboard_methods'), [('Old',)])

    def test_invalid_setup_and_stars_mode_create_no_request(self):
        for route in ('topupdeposit:bybitid:0', 'topupdeposit:trc20:NaN',
                      'topupdeposit:bep20:5000.01','topupdeposit:other:20'):
            self.tap(route)
        with patch.dict(os.environ, PAYMENT_USDT_TRC20=self.destinations['PAYMENT_USDT_BEP20']):
            self.assertNotIn('copy_text', str(self.tap('topupdeposit:trc20:20')))
        with patch.dict(os.environ, PAYMENT_MODE='stars_only'):
            self.assertNotIn('copy_text', str(self.tap('topupdeposit:bybitid:20')))
        self.assertEqual(self.query('SELECT id FROM wallet_topups'), [])

    def test_selected_receipt_only_and_one_manual_approval(self):
        self.tap('topupdeposit:bep20:20')
        button = self.api.buttons()[1]['callback_data']
        self.tap(button,self.cid+1)
        self.assertEqual(self.query('SELECT status FROM wallet_topups'), [('pending',)])
        self.tap('topupdeposit:trc20:50')
        self.tap(self.api.buttons()[1]['callback_data'])
        self.tap(button)
        self.assertTrue(self.bot.handle_receipt(self.api, {'chat':{'id':self.cid},
                        'message_id':24,'photo':[{'file_id':'receipt'}]}))
        self.assertEqual(self.query('SELECT method,status FROM wallet_topups ORDER BY rowid'),
                         [('bep20','review'),('trc20','pending')])
        self.assertEqual(self.query('SELECT * FROM wallets'), [])
        approve = button.replace('topupreceipt:', 'approvetopup:')
        self.tap(approve,self.admin)
        self.tap(approve,self.admin)
        self.assertEqual(self.query('SELECT cid, balance_sar FROM wallets'),[(self.cid,'20.00')])

    def test_qr_binding_and_photo_fallback(self):
        dest = self.destinations['PAYMENT_BYBIT_PAY_ID']
        with patch.dict(os.environ, PAYMENT_BYBIT_PAY_ID_QR=dest+':iVBORw0KGgo='):
            self.assertIsNone(deposits.qr_image('PAYMENT_BYBIT_PAY_ID','234567890'))
            self.assertIsNotNone(deposits.qr_image('PAYMENT_BYBIT_PAY_ID', dest))
            self.api.u = 'https://example.invalid/'
            self.api.button_markup = lambda markup,cid: markup
            with patch('wallet_deposits.urllib.request.urlopen', return_value=io.BytesIO(b'{"ok":false}')) as post:
                card = self.tap('topupdeposit:bybitid:20')
                self.assertEqual(post.call_args.args[0].full_url, self.api.u + 'sendPhoto')
                self.assertIn(dest, card['text'])
                self.assertEqual(self.api.buttons()[0]['copy_text']['text'],dest)
