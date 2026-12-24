import unittest
from unittest.mock import patch
import test_payment_execution as fixtures
import category_codes as codes

class CodePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls): fixtures.Payments.setUpClass()
    @classmethod
    def tearDownClass(cls): fixtures.Payments.tearDownClass()
    def setUp(self):
        self.p = fixtures.Payments('test_unauthorized_callback')
        self.p.setUp()
        self.s, self.api, self.bot, self.admin = self.p.s, self.p.api, self.p.bot, self.p.admin
    def tearDown(self): self.p.tearDown()
    def test_live_brand_catalog_lists_five_brands_and_zero_stock(self):
        import merchant_catalog
        with self.s.db() as c:
            c.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (7,'en','USD')")
        merchant_catalog.setup()
        self.assertEqual(list(merchant_catalog.catalog()), ['chatgpt','claude','youtube','capcut','canva'])
        self.bot.action(self.api,7,'merchant:section:chatgpt')
        data=next(d for m,d in self.api.calls if m=='sendMessage' and 'Choose a product to see details.' in d.get('text',''))
        self.assertIn('ChatGPT',data['text'])
        self.assertIn('ChatGPT API 500M tokens',str(data['reply_markup']))
        self.assertIn('Stock: 0',str(data['reply_markup']))
        self.bot.action(self.api,7,'merchant:section:claude')
        data=next(d for m,d in reversed(self.api.calls) if m=='sendMessage' and 'Choose a product to see details.' in d.get('text',''))
        self.assertIn('Claude API 500M tokens',str(data['reply_markup']))

    def test_start_has_store_actions_and_owner_only_editors(self):
        import merchant_catalog
        merchant_catalog.setup()
        with self.s.db() as c:
            c.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (?,'en','USD')", (7,))
            c.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (?,'en','USD')", (self.admin,))
        self.s.start(self.api,7)
        guest = next(d for m,d in self.api.calls if m=='sendMessage' and 'Your balance:' in d.get('text',''))
        guest_buttons = str(guest['reply_markup'])
        self.assertIn('merchant:shop',guest_buttons)
        self.assertNotIn('merchant:section:ai_accounts',guest_buttons)
        self.assertNotIn('merchant:section:api_keys',guest_buttons)
        self.bot.action(self.api,7,'merchant:shop')
        shop_buttons = str(next(d for m,d in reversed(self.api.calls) if m=='sendMessage' and 'reply_markup' in d)['reply_markup'])
        self.assertIn('merchant:section:chatgpt',shop_buttons); self.assertNotIn('all_products',shop_buttons); self.assertNotIn('جميع المنتجات',shop_buttons)
        self.assertIn('merchant:section:api_keys',shop_buttons)
        self.assertIn("'callback_data': 'wallet'",guest_buttons)
        self.assertNotIn('wallet:topup',guest_buttons)
        self.assertNotIn("'callback_data': 'admin'",guest_buttons)
        self.assertNotIn('ob:',guest_buttons)
        self.api.calls.clear()
        self.s.start(self.api,self.admin)
        owner = next(d for m,d in self.api.calls if m=='sendMessage' and 'Your balance:' in d.get('text',''))
        actions = [b.get('callback_data') for row in owner['reply_markup']['inline_keyboard'] for b in row]
        self.assertNotIn('admin', actions)
        self.assertEqual([v for v in actions if v and v.startswith('ob:')], ['ob:i:h:0','ob:n:h:0'])
    def test_failed_translation_never_caches_arabic_as_english(self):
        import catalog_language
        source='تعليمات مختلفة لا توجد في القاموس'
        with patch('chatgpt_extension.translate_text',return_value=source):
            self.assertEqual(self.s.auto_translate(source,'en'),'')
            with self.s.db() as c:
                c.execute('INSERT OR REPLACE INTO product_text VALUES (?,?,?,?)',('chatgpt','category_description','ar',source))
            self.assertTrue(catalog_language.english(self.s.category_description_html('chatgpt',7,'en')))
        with self.s.db() as c:
            self.assertIsNone(c.execute("SELECT 1 FROM product_text WHERE pid='chatgpt' AND field='category_description' AND lang='en'").fetchone())
    def test_retired_dashboard_and_owner_code_editor(self):
        self.bot.action(self.api,self.admin,'admin')
        rows=[row for method,data in self.api.calls if method=='sendMessage' for row in data.get('reply_markup',{}).get('inline_keyboard',[])]
        actions = [b.get('callback_data') for row in rows for b in row]
        self.assertNotIn('codeui:panel', actions)
        self.assertIn('ob:n:h:0', actions)
        self.bot.action(self.api,self.admin,'codeui:panel')
        self.assertIn('codeui:text_ar',str(self.api.calls[-1][1]['reply_markup']))
    def test_button_under_products_before_back_and_other_categories_unchanged(self):
        with self.s.db() as c:
            c.execute('INSERT OR REPLACE INTO category_icons VALUES (?,?)', ('ui_category_codes','987654321'))
        rows = [[self.s.btn('product','item:pc_1')], self.s.nav(7)]
        markup = self.s.product_keyboard(7, rows, 'c:chatgpt')['inline_keyboard']
        self.assertEqual(markup[1][0]['callback_data'],'codepage:chatgpt')
        self.assertNotIn('style',markup[1][0])
        self.assertEqual(markup[1][0]['icon_custom_emoji_id'],'987654321')
        self.assertEqual(markup[2][0]['callback_data'],'products')
        self.assertEqual(codes.add_rows(self.s,7,rows,'c:youtube'),rows)
    def test_edit_emoji_entities_preview_persistence_and_unauthorized(self):
        self.bot.action(self.api,8,'codeui:text_ar')
        self.assertEqual(self.p.query("SELECT * FROM admin_state WHERE cid=8"),[])
        self.bot.action(self.api,self.admin,'codeui:text_ar')
        text='🔐 شرح طلب الكود'
        entities=[{'type':'custom_emoji','offset':0,'length':2,'custom_emoji_id':'123456'}]
        self.assertTrue(self.bot.handle_receipt(self.api,{'chat':{'id':self.admin},'text':text,'entities':entities}))
        self.bot.action(self.api,7,'codepage:chatgpt')
        data=self.api.calls[-1][1]
        self.assertEqual(data['text'],text)
        self.assertEqual(data['entities'],entities)
        self.assertNotIn('parse_mode',data)
        self.assertIn('https://t.me/SOQ_IDbot',str(data))
        self.assertEqual(codes.get(self.s,'text_ar'),text)
    def test_only_customer_eligible_orders_including_products_named_plus(self):
        with self.s.db() as c:
            c.execute("UPDATE admin_products SET category_id='chatgpt' WHERE pid='pc_2'")
        own=self.p.order('pc_2',status='delivered')
        other=self.p.order('pc_2',status='delivered')
        unpaid=self.p.order('pc_2',status='paid')
        with self.s.db() as c: c.execute('UPDATE orders SET cid=8 WHERE id=?',(other,))
        self.bot.action(self.api,self.admin,'emailcodetoggle:pc_2')
        self.bot.action(self.api,7,'codepage:chatgpt')
        buttons=str(self.api.calls[-1][1]['reply_markup'])
        self.assertIn('emailcode:'+own,buttons)
        self.assertNotIn(other,buttons)
        self.assertNotIn(unpaid,buttons)

if __name__=='__main__': unittest.main()
