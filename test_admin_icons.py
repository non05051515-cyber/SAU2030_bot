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
        for callback in ('seticon:ui_category_description', 'seticon:panel_admin:stats',
                         'seticon:panel_subadmin', 'seticon:iptvact_tv', 'pm:transfer_icon'):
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

        existing_rows = self.store.admin_panel_buttons()
        added_row = [self.store.btn('زر جديد', 'admin:test_new')]
        with patch.object(self.store, 'admin_panel_buttons', return_value=existing_rows + [added_row]):
            entries = self.entries()
        self.assertEqual(entries['seticon:cat_new']['text'], 'قسم جديد')
        self.assertEqual(entries['seticon:custom_new']['text'], 'منتج جديد')
        self.assertEqual(entries['seticon:pay_custom_1']['text'], 'طريقة دفع جديدة')
        self.assertEqual(entries['seticon:panel_admin:test_new']['text'], 'زر جديد')

    def test_saved_icon_appears_on_the_actual_admin_button(self):
        callback = 'seticon:panel_admin:stats'
        message = {'chat': {'id': self.admin}, 'text': '⭐',
                   'entities': [{'type': 'custom_emoji', 'custom_emoji_id': '12345'}]}
        self.bot.action(self.api, self.admin, callback)
        self.assertTrue(self.bot.handle_receipt(self.api, message))
        self.assertEqual(self.entries()[callback]['icon_custom_emoji_id'], '12345')

        self.api.calls.clear()
        self.bot.action(self.api, self.admin, 'admin')
        keyboards = [payload.get('reply_markup') or {} for _, payload in self.api.calls]
        buttons = [button for keyboard in keyboards
                   for row in keyboard.get('inline_keyboard', []) for button in row]
        stats = next(button for button in buttons if button['callback_data'] == 'admin:stats')
        self.assertEqual(stats['icon_custom_emoji_id'], '12345')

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
        for action in ('admin:icons', 'iconmenu:all:1', 'seticon:panel_admin:stats'):
            self.api.calls.clear()
            self.bot.action(self.api, customer, action)
            self.assertNotIn('seticon:', str(self.api.calls))
            self.assertFalse(self.store.handle_admin_icon(self.api, {'chat': {'id': customer}}))
