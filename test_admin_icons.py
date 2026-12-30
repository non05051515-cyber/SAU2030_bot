import importlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_button_names import API


class AdminIconTests(unittest.TestCase):
    def setUp(self):
        self.bot = importlib.import_module('bot')
        self.store = importlib.import_module('storefront')
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(self.store, 'DB_PATH', Path(temp) / 'state.sqlite3'))
        self.enterContext(patch.dict(self.store.G['CONFIG']))
        self.admin = self.store.G['ADMIN_ID']
        self.api = API()

    def entries(self):
        entries = {}
        action = 'admin:icons'
        pages = set()
        while action:
            self.assertNotIn(action, pages)
            pages.add(action)
            self.bot.action(self.api, self.admin, action)
            action = None
            for button in self.api.buttons():
                callback = button['callback_data']
                if callback.startswith('seticon:') or callback == 'pm:transfer_icon':
                    self.assertNotIn(callback, entries)
                    self.assertLessEqual(len(callback.encode()), 64)
                    entries[callback] = button
                elif button['text'] == 'التالي ➡️':
                    action = callback
        return entries

    def test_lists_current_and_new_buttons_without_duplicates(self):
        entries = self.entries()
        for callback in ('seticon:ui_category_description', 'seticon:route_admin:stats',
                         'seticon:route_subadmin', 'seticon:iptvact_tv', 'pm:transfer_icon'):
            self.assertIn(callback, entries)

        with self.store.db() as connection:
            connection.execute("INSERT INTO admin_categories VALUES ('cat_new','قسم جديد','now')")
            connection.execute(
                """INSERT INTO admin_products(pid,name,description,price_sar,created_at,category_id,price_usd,stock)
                   VALUES ('custom_new','منتج جديد','','15','now','cat_new','4',2)"""
            )
            self.store.payment_methods.prepare(connection)
            connection.execute(
                "INSERT INTO payment_methods(name,holder,account) VALUES ('طريقة دفع جديدة','Test','Test')"
            )

        entries = self.entries()
        self.assertEqual(entries['seticon:cat_new']['text'], 'قسم جديد')
        self.assertEqual(entries['seticon:custom_new']['text'], 'منتج جديد')
        self.assertEqual(entries['seticon:pay_custom_1']['text'], 'طريقة دفع جديدة')

    def test_saved_icon_appears_on_the_actual_admin_button(self):
        callback = 'seticon:route_admin:stats'
        message = {'chat': {'id': self.admin}, 'text': '⭐',
                   'entities': [{'type': 'custom_emoji', 'custom_emoji_id': '12345'}]}
        self.bot.action(self.api, self.admin, callback)
        self.assertTrue(self.bot.handle_receipt(self.api, message))
        self.assertEqual(self.entries()[callback]['icon_custom_emoji_id'], '12345')

        self.api.calls.clear()
        # The panel was retired. The statistics page still has a refresh button.
        self.bot.action(self.api, self.admin, 'admin:stats')
        keyboards = [payload.get('reply_markup') or {} for _, payload in self.api.calls]
        buttons = [button for keyboard in keyboards
                   for row in keyboard.get('inline_keyboard', []) for button in row]
        stats = next(button for button in buttons if button['callback_data'] == 'admin:stats')
        self.assertEqual(stats['icon_custom_emoji_id'], '12345')

    def test_owner_shortcuts_replace_panel_and_edit_without_changing_routes(self):
        import owner_buttons as editor
        import welcome_editor

        owner = int(self.admin)
        customer = owner + 1
        store = self.store
        self.enterContext(patch.object(editor, '_overrides', {}))
        editor.install(store)
        # Both current and historical entry points should return the new home.
        with patch.object(store, 'card', side_effect=lambda a,c,path,title,text,kb: store.send(a,c,text,kb)):
            self.bot.action(self.api, owner, 'admin')
            callbacks = [b.get('callback_data') for b in self.api.buttons()]
            self.assertNotIn('admin', callbacks)
            self.assertEqual([v for v in callbacks if v and v.startswith('ob:')], ['ob:menu'])
            self.assertEqual(self.api.buttons()[0]['web_app']['url'], 'https://soqid-store.vercel.app/?hl=ar')
            self.assertNotIn('url', self.api.buttons()[0])
            self.api.calls.clear()
            store.start(self.api, customer)
            self.assertFalse(any(b.get('callback_data','').startswith('ob:') for b in self.api.buttons()))

        for mode, msg in [('n', {'text': 'سعر اليوم'}),
                          ('i', {'text': '⭐', 'entities': [
                              {'type':'custom_emoji', 'custom_emoji_id':'12345'}]})]:
            editor.action(store, self.api, owner, 'ob:menu')
            route = next(b['callback_data'] for b in self.api.buttons()
                         if b['callback_data'].endswith(':' + editor.token('ui_store_premium')))
            editor.action(store, self.api, owner, route)
            route = next(b['callback_data'] for b in self.api.buttons()
                         if b['callback_data'].startswith('ob:' + mode + ':'))
            editor.action(store, self.api, customer, route)
            self.assertFalse(editor.message(store, self.api, {'chat':{'id':customer}, **msg}))
            editor.action(store, self.api, owner, route)
            self.assertTrue(editor.message(store, self.api, {'chat':{'id':owner}, **msg}))

        editor.install(store)
        markup = store.kb(welcome_editor.home_rows(customer))
        rendered = editor.render(store, customer, markup, {})['inline_keyboard']
        self.assertEqual(rendered[1][0]['text'], 'سعر اليوم')
        self.assertEqual(rendered[1][0]['icon_custom_emoji_id'], '12345')
        self.assertEqual(rendered[1][0]['callback_data'], 'merchant:shop')
        self.assertEqual(rendered[0][0]['text'], 'فتح الموقع')
        self.assertEqual(rendered[1][1]['callback_data'], 'wallet')
        self.assertEqual(rendered[1][0]['style'], 'primary')
        self.assertEqual(rendered[2][1]['style'], 'danger')
        self.assertNotIn('_edit_key', rendered[1][0])
        target = ':h:0:' + editor.token('ui_store_premium')
        editor.action(store, self.api, owner, 'ob:d' + target)
        confirm = self.api.buttons()[0]['callback_data']
        self.assertEqual(confirm, 'ob:a' + target)
        editor.action(store, self.api, customer, confirm)
        self.assertEqual(editor.render(store, customer, markup, {})['inline_keyboard'][1][0]['icon_custom_emoji_id'], '12345')
        editor.action(store, self.api, owner, confirm)
        editor.install(store)
        defaults = {'shop': '56789', 'sparkles': '56789'}
        edited = editor.render(store, customer, markup, defaults)['inline_keyboard'][1][0]
        self.assertNotIn('icon_custom_emoji_id', edited)
        self.assertEqual(edited['text'], 'سعر اليوم')
        editor.action(store, self.api, owner, 'ob:r' + target)
        restored = editor.render(store, customer, markup, defaults)['inline_keyboard'][1][0]
        self.assertIn('icon_custom_emoji_id', restored)
        self.assertEqual(restored['text'], 'سعر اليوم')

    def test_business_offer_uses_support_without_checkout(self):
        import welcome_editor
        from urllib.parse import unquote
        uid = self.admin + 1
        rows = welcome_editor.home_rows(uid)
        offer = next(btn for row in rows for btn in row if btn.get('callback_data') == 'store:business5')
        self.assertIn('$10.99', offer['text'])
        self.bot.action(self.api, uid, 'store:business5')
        order, back = self.api.buttons()
        self.assertTrue(order['url'].startswith('https://t.me/SOQIDai?text='))
        self.assertIn('$10.99', unquote(order['url']))
        self.assertEqual(back['callback_data'], 'home')

    def test_mini_app_stays_in_welcome_but_not_in_command_menu(self):
        import welcome_editor
        import pandora_home

        for uid in (int(self.admin), self.admin + 1):
            site = welcome_editor.home_rows(uid)[0][0]
            self.assertEqual(site['web_app'], {'url': 'https://soqid-store.vercel.app/?hl=ar'})
            self.assertNotIn('url', site)
            self.assertNotIn('callback_data', site)
            self.assertEqual(site['_edit_key'], 'ui_open_store')
            self.assertEqual(welcome_editor.chat_menu_button(), {'type': 'commands'})
            self.assertEqual(pandora_home.home_button(self.store, uid, 'home_website')['web_app'], site['web_app'])
            with patch.object(self.store, 'prefs', return_value=('en', 'USD')):
                self.assertEqual(welcome_editor.site_button(uid)['web_app']['url'],
                                 'https://soqid-store.vercel.app/?hl=en')
        self.bot.action(self.api, self.admin, 'store:guide')
        self.assertEqual(self.api.buttons()[0]['web_app'], site['web_app'])

    def test_menu_sync_updates_legacy_menu_and_verifies_without_rewriting(self):
        import welcome_editor
        from unittest.mock import Mock
        expected = welcome_editor.chat_menu_button()
        for cid in (None, self.admin):
            scope = {'chat_id': int(cid)} if cid else {}
            api = Mock()
            legacy = {'type': 'web_app', 'text': 'Store', 'web_app': {'url': 'https://soqid-store.vercel.app/?hl=ar'}}
            api.call.side_effect = [legacy, True, legacy, expected]
            with patch.object(self.bot.time, 'sleep'):
                self.assertTrue(self.bot.sync_store_menu(api, cid))
            self.assertEqual(api.call.call_args_list[1].kwargs, dict(scope, menu_button=expected))
            api = Mock()
            api.call.return_value = expected
            self.assertTrue(self.bot.sync_store_menu(api, cid))
            api.call.assert_called_once_with('getChatMenuButton', **scope)

    def test_start_and_store_commands_for_customers_and_owner(self):
        from unittest.mock import Mock, call
        api = Mock()
        commands = self.bot.STORE_COMMANDS
        self.assertEqual([item['command'] for item in commands],
                         ['start', 'products', 'wallet', 'orders', 'referrals', 'support', 'language'])
        owner = {'scope': {'type': 'chat', 'chat_id': int(self.admin)}}
        api.call.side_effect = [[], True, commands, [], True, commands]
        with patch.object(self.bot, 'sync_store_menu', return_value=True) as sync:
            self.bot.configure_store_menus(api)
        self.assertEqual(api.call.call_args_list, [
            call('getMyCommands'), call('setMyCommands', commands=commands), call('getMyCommands'),
            call('getMyCommands', **owner), call('setMyCommands', commands=commands, **owner),
            call('getMyCommands', **owner),
        ])
        self.assertEqual(sync.call_args_list, [call(api, None), call(api, self.admin)])

    def test_stale_default_menu_retries_only_the_unconfirmed_scope(self):
        from unittest.mock import Mock, call
        import threading
        api = Mock()
        api.call.return_value = self.bot.STORE_COMMANDS
        with patch.object(self.bot, '_default_menu_ready', threading.Event()), \
             patch.object(self.bot.time, 'sleep') as sleep, \
             patch.object(self.bot, 'sync_store_menu', side_effect=[False, True, True]) as sync:
            self.bot.configure_store_menus(api)
            self.assertTrue(self.bot._default_menu_ready.is_set())
        sleep.assert_called_once_with(30)
        self.assertEqual(sync.call_args_list, [call(api, None), call(api, self.admin), call(api, None)])
        self.assertEqual([c.args[0] for c in api.call.call_args_list], ['getMyCommands', 'getMyCommands'])

    def test_channel_settings_buttons_are_listed_and_decorated(self):
        import merchant_catalog

        entries = self.entries()
        add = 'seticon:route_merchant:channel_set'
        stop = 'seticon:route_merchant:channel_off'
        self.assertEqual(entries[add]['text'], '➕ إضافة أو تغيير القناة')
        self.assertEqual(entries[stop]['text'], 'إيقاف النشر في القناة')
        self.bot.action(self.api, self.admin, add)
        self.assertTrue(self.bot.handle_receipt(self.api, {
            'chat': {'id': self.admin}, 'text': '⭐',
            'entities': [{'type': 'custom_emoji', 'custom_emoji_id': '91234'}],
        }))

        with patch.object(merchant_catalog, 'channel_target', return_value=None):
            merchant_catalog.channel_settings(self.api, self.admin)
        button = next(button for button in self.api.buttons()
                      if button['callback_data'] == 'merchant:channel_set')
        self.assertEqual(button['icon_custom_emoji_id'], '91234')
        self.assertEqual(button['style'], 'primary')

    def test_new_fixed_buttons_are_discovered_without_a_registration_list(self):
        import button_icons

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'new_panel.py'
            source.write_text(
                "store.btn(store.tr(cid, 'زر جديد', 'New button'), 'admin:new_action')\n"
                "store.btn(customer_name, 'order:' + order_id)\n",
                encoding='utf-8',
            )
            self.assertEqual(button_icons.button_routes([source]), {'admin:new_action': 'زر جديد'})

    def test_customer_cannot_open_or_edit_the_icon_list(self):
        customer = self.admin + 1
        for action in ('admin:icons', 'iconroutes:1', 'seticon:route_admin:stats'):
            self.api.calls.clear()
            self.bot.action(self.api, customer, action)
            self.assertNotIn('seticon:', str(self.api.calls))
            self.assertFalse(self.store.handle_admin_icon(self.api, {'chat': {'id': customer}}))

    def test_bulk_descriptions_owner_preview_and_confirm(self):
        import owner_buttons as ob
        import merchant_catalog as mc
        mc.setup()
        owner, guest = int(self.admin), int(self.admin)+1
        def click(data, uid=owner):
            return ob.action(self.store, self.api, uid, data)
        def submit(text):
            return ob.message(self.store, self.api, {'chat':{'id': owner},'text':text})
        click('ob:menu')
        self.assertIn('ob:desc', [b['callback_data'] for b in self.api.buttons()])
        click('ob:desc:ar:all:one',guest)
        self.assertFalse(ob.message(self.store,self.api,{'chat':{'id':guest},'text':'ممنوع'}))
        for route in ('ob:desc','ob:desc:ar','ob:desc:ar:all','ob:desc:ar:all:one'):
            click(route)
        pid = mc.catalog()['chatgpt'][0]
        original = self.store.product_description(pid, 7)
        with self.store.db() as db:
            en = db.execute("SELECT value FROM product_text WHERE field='description' AND pid=? AND lang='en'",(pid,)).fetchone()
        self.assertTrue(submit('تفاصيل {المنتج}'))
        old = self.api.buttons()[0]['callback_data']
        self.assertTrue(submit('عرض <خاص> · {المنتج}'))
        save = self.api.buttons()[0]['callback_data']
        self.assertNotEqual(old,save)
        click(old)
        click(save,guest)
        self.assertEqual(self.store.product_description(pid,7),original)
        click(save)
        self.assertIn('عرض <خاص>',self.store.product_description(pid,7))
        self.assertIn('&lt;خاص&gt;',self.store.product_description_html(pid,7))
        self.assertIn(self.store.name(pid,owner),self.store.product_description(pid,7))
        mc.display_details(self.api,7,'miniinfo:0:all_products:0')
        self.assertIn('&lt;خاص&gt;',self.api.calls[-1][1]['text'])
        with self.store.db() as db:
            self.assertEqual(en,db.execute("SELECT value FROM product_text WHERE field='description' AND pid=? AND lang='en'",(pid,)).fetchone())
        self.assertIsNone(ob._draft(self.store,owner))
        click(save)
        self.assertIn('انتهت',self.api.calls[-1][1]['text'])

    def test_numbered_descriptions_merge_validate_scope_and_cancel(self):
        import owner_buttons as ob
        import merchant_catalog as mc
        mc.setup()
        uid = int(self.admin)
        def click(data):
            return ob.action(self.store, self.api, uid, data)
        def submit(text):
            self.assertTrue(ob.message(self.store,self.api,{'chat':{'id':uid},'text':text}))
        click('ob:desc:ar:chatgpt:many')
        items = mc.folder_items()['chatgpt']
        first,second,third = items[:3]
        before = self.store.product_description(third,7)
        submit('1 | وصف أول\n999 | خطأ')
        self.assertNotIn('changes',ob._draft(self.store,uid))
        submit('١ | وصف أول\nسطر ثان')
        submit('2 | وصف آخر')
        save = self.api.buttons()[0]['callback_data']
        click(save)
        self.assertEqual(self.store.product_description(first,7),'وصف أول\nسطر ثان')
        self.assertEqual(self.store.product_description(second,7),'وصف آخر')
        self.assertEqual(self.store.product_description(third,7),before)
        click('ob:desc:ar:chatgpt:one')
        submit('تغيير ملغى')
        cancelled = self.api.buttons()[0]['callback_data']
        click('ob:menu')
        click(cancelled)
        self.assertEqual(self.store.product_description(third,7),before)

    def test_owner_dashboard_counts_and_access(self):
        import owner_dashboard as dash
        import owner_buttons
        admin,guest = int(self.admin),int(self.admin)+1
        self.assertFalse(owner_buttons.controls(self.store, guest))
        self.assertIn('dash:home', str(owner_buttons.controls(self.store, admin)))
        for val in ['dash:home','dash:wallet','dash:new','dash:hide:crypto','dash:visits:0']:
            self.bot.action(self.api,guest,val)
        self.assertEqual(self.api.calls, [])
        with patch.object(self.store,'now_saudi',return_value='2026-12-24 23:59'):
            dash.observe(self.store, guest+1, 'merchant:shop')
        with patch.object(self.store,'now_saudi',return_value='2026-12-25 00:01'):
            for action in ('/start','item:one','miniinfo:11:other:0','wallet'):
                dash.observe(self.store,guest,action)
            dash.observe(self.store,admin,'home')
            self.bot.action(self.api,admin,'dash:home')
            body = self.api.calls[-1][1]['text']
            self.assertIn('زوار اليوم  <b>1</b>',body)
            self.assertIn('آخر ٧ أيام  <b>2</b>',body)
            self.assertIn('تفاعلات اليوم  <b>4</b>',body)
            self.assertIn('مشاهدات المنتجات  <b>2</b>',body)
            self.assertIn('tg://user?id='+str(guest), body)
            self.assertNotIn('tg://user?id='+str(admin),body)
            self.assertIn('المحفظة',body)

    def test_wallet_dashboard_add_hide_restore_and_receipt(self):
        import owner_dashboard as dash
        import payment_methods as pm
        import os
        self.enterContext(patch.dict(os.environ, PAYMENT_MODE='current'))
        s = self.store
        admin,guest = int(self.admin),int(self.admin)+1
        def press(route,who=admin):
            self.bot.action(self.api,who,route)
            return [b.get('callback_data') for b in self.api.buttons()]
        def submit(text):
            return dash.message(s,self.api,{'chat':{'id':admin},'text':text})
        self.assertIn('dash:new',press('dash:wallet'))
        press('dash:new')
        self.assertTrue(submit('ناقص'))
        self.assertTrue(submit('تحويل تجريبي\nمستفيد\nTEST-001'))
        save = self.api.buttons()[0]['callback_data']
        self.assertNotIn('topupowner:1:20.00',press('topup:20',guest))
        self.assertIn('dash:remove:w1',press(save))
        self.assertFalse(pm.methods(s, True))
        self.assertIn('topupowner:1:20.00',press('topup:20',guest))
        receipt = press('topupowner:1:20.00',guest)[0]
        self.assertIn('TEST-001',self.api.calls[-1][1]['text'])
        self.assertIn('dash:hide:w1',press('dash:remove:w1'))
        self.assertIn('dash:show:w1',press('dash:hide:w1'))
        self.assertNotIn('topupowner:1:20.00',press('topupowner:1:20.00',guest))
        self.assertNotIn('TEST-001',self.api.calls[-1][1]['text'])
        self.bot.action(self.api,guest,receipt)
        with s.db() as db:
            self.assertEqual(db.execute('SELECT cid,status FROM wallet_topups').fetchall(),[(guest,'receipt_pending')])
            self.assertEqual(db.execute('SELECT count(*) FROM wallets').fetchone()[0],0)
        self.assertIn('dash:remove:w1',press('dash:show:w1'))
        press('dash:hide:crypto')
        self.assertNotIn('topupcrypto:20.00',press('topupcrypto:20.00',guest))
        self.assertIn('topupdeposit:bybitid:20.00',press('topup:20',guest))
        self.assertIn('topupowner:1:20.00',press('topup:20',guest))
        with s.db() as db:
            db.execute("INSERT INTO payment_methods(name,holder,account) VALUES ('test','name','id')")
        press('dash:hide:m1')
        self.assertNotIn('topupmanual:1:20.00',press('topup:20',guest))
        self.assertTrue(pm.valid(s,'custom_1'))
        press('dash:new')
        submit('طريقة ملغاة\nاسم\nTEST-002')
        old=self.api.buttons()[0]['callback_data']
        press('dash:wallet')
        self.bot.action(self.api,admin,old)
        self.assertNotIn('w2',dash.methods(s)[0])

    def test_dashboard_recent_and_stars_only(self):
        import os
        import owner_dashboard as dash
        uid = int(self.admin)
        self.store.log_activity(uid+1,'item','hidden-id')
        self.bot.action(self.api,uid,'dash:recent')
        body=self.api.calls[-1][1]['text']
        self.assertIn(str(uid+1),body)
        self.assertNotIn('hidden-id',body)
        with patch.dict(os.environ, PAYMENT_MODE='stars_only'):
            self.bot.action(self.api,uid,'dash:new')
            self.assertNotIn('dash:new',str(self.api.buttons()))
            self.assertFalse(dash.message(self.store,self.api,{'chat':{'id':uid},'text':'الطريقة'}))
            self.bot.action(self.api,uid+1,'topupowner:1:20')
            self.assertNotIn('topupreceipt:',str(self.api.calls[-1]))
