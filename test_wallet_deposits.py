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

    def test_owner_payment_icon_picker_and_customer_buttons(self):
        import owner_buttons as editor
        self.enterContext(patch.object(editor, '_overrides', {}))
        editor.install(self.s)
        api = self.bot.API('offline')
        api._animated_button_icons = {'sparkles': '99000', 'payment': '99001'}

        def click(route, uid=None):
            self.api.calls.clear()
            self.assertTrue(editor.action(self.s, self.api, uid or self.admin, route))

        def route_for(label):
            return next(b['callback_data'] for b in self.api.buttons() if b['text']==label)

        def rendered(markup, uid):
            panel = api.button_markup(markup,uid)
            self.assertNotIn('_edit_key',str(panel))
            self.assertNotIn('_preview_key',str(panel))
            return [b for row in panel['inline_keyboard'] for b in row]

        click('ob:menu')
        tab = route_for('أزرار الدفع')
        click(tab, self.cid)
        self.assertFalse(self.api.calls)
        click(tab)
        routes = {key:route_for(label) for key,label in deposits.ICON_LABELS.items()}
        self.assertEqual(len(set(routes.values())),8)
        self.assertTrue(all(len(r.encode()) <= 64 for r in routes.values()))
        for dest in self.destinations.values():
            self.assertNotIn(dest, str(self.api.calls))
        icons = {}
        for i,(key,route) in enumerate(routes.items()):
            click(route)
            self.assertNotIn('تعديل الاسم',str(self.api.buttons()))
            edit = route_for('إضافة أو تغيير أيقونة')
            click(edit, self.cid)
            self.assertFalse(editor.message(self.s,self.api,{'chat':{'id':self.cid},'text':'⭐'}))
            click(edit)
            icons[key] = str(10000+i)
            msg = {'chat':{'id':self.admin}, 'text':'⭐',
                   'entities':[{'type':'custom_emoji','custom_emoji_id':icons[key]}]}
            self.assertTrue(editor.message(self.s,self.api,msg))
            self.assertEqual(route_for('تعديل زر آخر'),tab)

        # Reload the persisted settings and render the real Telegram markup.
        editor.install(self.s)
        click(tab)
        preview = rendered(self.api.calls[-1][1]['reply_markup'],self.admin)
        for key,route in routes.items():
            self.assertEqual(next(b for b in preview if b['callback_data']==route)['icon_custom_emoji_id'],icons[key])
        for lang,amount in [('ar','20.00'),('en','37.50')]:
            with self.s.db() as db:
                db.execute('INSERT OR REPLACE INTO preferences(cid,lang) VALUES(?,?)',(self.cid,lang))
            buttons = rendered(self.tap('topup:'+amount)['reply_markup'],self.cid)
            for button,method,dest in zip(buttons,deposits.METHODS,self.destinations.values()):
                self.assertEqual(button['icon_custom_emoji_id'],icons['deposit:'+method])
                self.assertEqual(button['text'],deposits.METHODS[method][0])
                self.assertEqual(button['style'],'success')
                self.assertEqual(button['callback_data'],f'topupdeposit:{method}:{amount}')
                card = rendered(self.tap(button['callback_data'])['reply_markup'],self.cid)
                keys = ['copy_id' if method=='bybitid' else 'copy_address','sent','back','home']
                self.assertEqual([b['icon_custom_emoji_id'] for b in card],[icons['deposit:'+k] for k in keys])
                self.assertEqual(card[0]['copy_text']['text'],dest)
                self.assertTrue(card[1]['callback_data'].startswith('topupreceipt:'))
                self.assertEqual(card[2]['callback_data'],'topup:'+amount)
                self.assertEqual(card[3]['callback_data'],'home')
            self.assertEqual(buttons[3]['icon_custom_emoji_id'],icons['deposit:home'])
            self.assertEqual(buttons[3]['style'],'danger')
        click(routes['deposit:bep20'])
        click(route_for('إضافة أو تغيير أيقونة'))
        self.assertTrue(editor.message(self.s,self.api,{'chat':{'id':self.admin},'text':'🟡'}))
        edited = rendered(self.tap('topup:100')['reply_markup'],self.cid)
        self.assertEqual(edited[1]['text'],'🟡 USDT-BEP20')
        self.assertNotIn('icon_custom_emoji_id',edited[1])
        self.assertEqual(edited[2]['icon_custom_emoji_id'],icons['deposit:trc20'])
        click(routes['deposit:bep20'])
        click(route_for('حذف الأيقونة'))
        click(route_for('تأكيد الحذف'))
        self.assertEqual(rendered(self.tap('topup:100')['reply_markup'],self.cid)[1]['text'],'USDT-BEP20')
        click(routes['deposit:bep20'])
        click(route_for('استعادة الأيقونة الأصلية'))
        self.assertEqual(editor._overrides['deposit:bep20'],(None,None))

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
