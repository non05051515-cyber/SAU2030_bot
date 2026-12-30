import unittest
from unittest.mock import patch
import test_payment_execution as fixtures
import category_codes as codes

class CodePage(unittest.TestCase):
    def test_telegram_listing_uses_usd_and_public_quantity(self):
        import merchant_catalog as mc, owner_stock as inv, owner_buttons as ob
        mc.setup()
        pid = 'custom_soqid_chatgpt_4'
        api = self.bot.API('offline')
        def rendered():
            markup = self.api.calls[-1][1]['reply_markup']
            rows = api.button_markup(markup, 7)['inline_keyboard']
            self.assertNotIn('_edit_key', str(rows))
            return {b['callback_data']: b for row in rows for b in row}
        with self.s.db() as db:
            db.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (7,'ar','SAR')")
            inv.prepare(db)
            inv.save(db, pid, True, 12)
            db.execute("INSERT OR REPLACE INTO product_prices VALUES (?,?,?)", (pid,'9.90','USD'))
        self.bot.action(self.api, 7, 'merchant:section:chatgpt:0')
        buttons = rendered()
        product = buttons['item:' + pid]
        self.assertIn('500M', product['text'])
        self.assertIn(' | $9.90 | 📦 12', product['text'])
        self.assertEqual(product['style'], 'success')
        missing = buttons['item:custom_soqid_chatgpt_3']
        self.assertIn('100$', missing['text'])
        self.assertIn(' | — | 📦 0', missing['text'])
        self.assertNotIn(' | ', buttons['merchant:search:chatgpt']['text'])
        with self.s.db() as db:
            db.execute("INSERT OR REPLACE INTO product_prices VALUES (?,?,?)", (pid,'37.50','SAR'))
        with patch.dict(ob._overrides, {'prod:' + pid: ('اشتراك خاص','54321')}):
            self.bot.action(self.api, 7, 'merchant:available:chatgpt')
            button = rendered()['item:' + pid]
            self.assertIn('اشتراك خاص', button['text'])
            self.assertIn(' | $10.00 | 📦 12', button['text'])
            self.assertEqual(button['icon_custom_emoji_id'], '54321')
        self.assertEqual(self.s.prefs(7)[1], 'SAR')
        with self.s.db() as db:
            inv.save(db, pid, False, 12)
            db.execute("UPDATE preferences SET lang='en',currency='USD' WHERE cid=7")
        self.bot.action(self.api, 7, 'merchant:search:chatgpt')
        self.assertTrue(self.s.catalog_search_input(self.api, {'chat': {'id':7}, 'text':'500M'}))
        button = rendered()['item:' + pid]
        self.assertEqual(button['style'], 'danger')
        self.assertIn(' | $10.00 | 📦 0', button['text'])
        buy = self.s.kb([[self.s.btn('Buy Now', 'item:' + pid, style='success')]])
        self.assertEqual(api.button_markup(buy, 7)['inline_keyboard'][0][0]['text'], 'Buy Now')

    def test_preview_listing_after_icon_cleanup(self):
        import merchant_catalog as mc, owner_stock as inv, owner_buttons as ob
        mc.setup()
        pid = mc.preview_description_id(0)
        with self.s.db() as db:
            inv.prepare(db)
            inv.save(db, pid, True, 12)
            db.execute("INSERT OR REPLACE INTO product_prices VALUES (?,?,?)", (pid,'5.05','USD'))
        self.bot.action(self.api, 7, 'merchant:available')
        markup = self.api.calls[-1][1]['reply_markup']
        with patch.dict(ob._overrides, {'mini:0': ('Test Plan', '')}):
            rows = ob.render(self.s, 7, markup, {'sparkles':'54321'})['inline_keyboard']
            button = next(b for row in rows for b in row if b['callback_data']=='miniinfo:0:available:0')
        self.assertNotIn('icon_custom_emoji_id', button)
        self.assertEqual(button['text'].replace('\u2066','').replace('\u2068','').replace('\u2069',''),
                         'Test Plan | $5.05 | 📦 12')

    def test_product_back_page_and_animated_icon(self):
        import merchant_catalog as mc,owner_buttons as ob,payment_execution as pe
        mc.setup()
        def buttons():
            return [b for row in self.api.calls[-1][1]['reply_markup']['inline_keyboard'] for b in row]
        def back():
            return next(b for b in buttons() if b.get('_edit_key')=='nav_back')
        self.bot.action(self.api,self.admin,'dash:home')
        route='ob:e:v:0:'+ob.token('nav_back')
        self.assertIn(route,[b.get('callback_data') for b in buttons()])
        self.assertTrue(ob.action(self.s,self.api,self.admin,route))
        self.assertIn('ob:i:v:0:'+ob.token('nav_back'),[b.get('callback_data') for b in buttons()])
        self.bot.action(self.api,7,'products')
        self.assertEqual(back()['callback_data'],'home')
        origin='merchant:section:all_products:1'
        self.bot.action(self.api,7,origin)
        mid=len(self.api.calls)
        self.assertEqual(back()['callback_data'],'merchant:folders')
        live=next(b['callback_data'] for b in buttons() if b.get('callback_data','').startswith('item:'))
        preview=next(b['callback_data'] for b in buttons() if b.get('callback_data','').startswith('miniinfo:'))
        with patch.object(pe.EVENT,'message_id',mid,create=True):
            self.assertEqual(mc.return_route(87),'merchant:folders')
            for route in [preview,live]:
                self.bot.action(self.api,7,route)
                b=back()
                self.assertEqual(b['callback_data'],origin)
                with patch.dict(ob._overrides,{'nav_back':(None,'5432109876543210000')}):
                    rendered=ob.render(self.s,7,{'inline_keyboard':[[b]]},{})['inline_keyboard'][0][0]
                    self.assertEqual(rendered['icon_custom_emoji_id'],'5432109876543210000')
                    self.assertEqual(rendered['callback_data'],origin)

    def test_bulk_hide_restore_across_pages(self):
        import merchant_catalog as mc, owner_stock as inv, owner_buttons as ob
        mc.setup()
        def click(data):
            self.bot.action(self.api,self.admin,data)
            return [b['callback_data'] for row in self.api.calls[-1][1]['reply_markup']['inline_keyboard'] for b in row]
        items=mc.mixed_items(mc.folder_items())
        i=next(i for i,x in enumerate(items) if not isinstance(x,int))
        j=next(i for i,x in enumerate(items) if isinstance(x,int) and i>=inv.PAGE)
        pid=items[i]
        with self.s.db() as c:
            inv.prepare(c)
            inv.save(c,pid,True,6)
        prefix=click('inv:hide')[0].split('toggle:')[0]
        click(prefix+'toggle:'+str(i))
        click(prefix+'page:'+str(j//inv.PAGE))
        click(prefix+'toggle:'+str(j))
        self.bot.action(self.api,7,prefix+'apply:0')
        self.assertTrue(self.s.product_visible(pid))
        click(prefix+'apply:0')
        remaining=mc.mixed_items(mc.folder_items())
        self.assertNotIn(pid,remaining)
        self.assertNotIn(items[j],remaining)
        self.assertFalse(self.s.can_order(pid))
        self.assertNotIn(pid,mc.all_visible_product_ids())
        self.assertEqual(inv.public(self.s,pid),6)
        folders=click('inv:restore')
        self.assertIn('inv:restore:chatgpt',folders)
        self.assertIn('inv:restore:all',folders)
        self.assertFalse(any('toggle:' in x for x in folders))
        for key,ids in mc.folder_items().items():
            self.assertNotIn(pid,ids)
        commands=click('inv:restore:all')
        self.assertEqual(len([x for x in commands if 'toggle:' in x]),2)
        for x in commands[:2]:click(x)
        click(commands[0].split('toggle:')[0]+'apply:0')
        self.assertEqual(items,mc.mixed_items(mc.folder_items()))
        self.assertEqual(mc.product_style(pid),'success')
        click(prefix+'apply:0')
        self.assertTrue(self.s.product_visible(pid))

    def test_hidden_folder_membership(self):
        import merchant_catalog as mc,owner_stock as inv
        mc.setup()
        def click(data):
            self.bot.action(self.api,self.admin,data)
            return [b['callback_data'] for row in self.api.calls[-1][1]['reply_markup']['inline_keyboard'] for b in row]
        groups=mc.folder_items()
        items=mc.mixed_items(groups)
        choices=[next(p for p in groups[k] if isinstance(p,str)) for k in ['chatgpt','canva']]
        preview=next(p for p in items if isinstance(p,int))
        choices.append(preview)
        prefix=click('inv:hide')[0].split('toggle:')[0]
        for p in choices:click(prefix+'toggle:'+str(items.index(p)))
        click(prefix+'apply:0')
        click('inv:restore')
        for k in mc.FOLDER_KEYS:
            links=click('inv:restore:'+k)
            self.assertIn('inv:restore',links)
            self.assertEqual(sum('toggle:' in x for x in links),sum(p in groups.get(k,[]) for p in choices))
        buttons=click('inv:restore:canva')
        pick=next(x for x in buttons if 'toggle:' in x)
        click(pick)
        click(pick.split('toggle:')[0]+'apply:0')
        self.assertIn(choices[1],mc.folder_items()['canva'])
        self.assertNotIn(choices[0],mc.folder_items()['chatgpt'])
        self.assertEqual(sum('toggle:' in x for x in click('inv:restore:all')),2)

    def test_owner_stock_controls(self):
        import merchant_catalog as mc, owner_stock as inv, owner_buttons as ob
        mc.setup()
        pid=mc.catalog()['chatgpt'][0]
        def click(op):
            self.bot.action(self.api,self.admin,'inv:'+op+':'+ob.token(pid)+':all:0')
        def enter(raw):
            self.assertTrue(inv.message(self.s,self.api,{'chat':{'id':self.admin},'text':raw}))
        self.bot.action(self.api,self.admin,'inv:menu')
        self.assertIn('inv:list:',str(self.api.calls[-1]))
        self.bot.action(self.api,self.admin,'item:'+pid)
        self.assertIn('inv:add:',str(self.api.calls[-1]))
        self.assertEqual(mc.product_style(pid),'danger')
        click('qty')
        enter('١٠')
        self.assertEqual(inv.public(self.s,pid),10)
        self.assertEqual(mc.product_style(pid),'success')
        self.bot.action(self.api,7,'inv:off:'+ob.token(pid)+':all:0')
        self.assertEqual(inv.public(self.s,pid),10)
        click('off')
        self.assertFalse(self.s.can_order(pid))
        click('on')
        self.assertEqual(self.s.product_stock(pid),10)
        click('add')
        enter('example@test.invalid | demo\nexample@test.invalid | demo\nsecond@test.invalid | demo')
        self.assertEqual(inv.public(self.s,pid),2)
        self.assertNotIn('example@test.invalid',str(self.api.calls))
        with self.s.db() as c:
            c.execute("UPDATE local_delivery_stock SET order_id='sample'||id WHERE pid=?",(pid,))
        self.assertEqual(mc.product_style(pid),'danger')

    def test_preview_stock(self):
        import merchant_catalog as mc, owner_stock as inv, owner_buttons as ob
        mc.setup()
        i=next(x for x in mc.mixed_items(mc.folder_items()) if isinstance(x,int))
        pid=mc.preview_description_id(i)
        self.assertEqual(mc.display_row(i)[0]['style'],'danger')
        self.bot.action(self.api,self.admin,'inv:add:'+ob.token(pid)+':all:0')
        self.assertTrue(inv.message(self.s,self.api,{'chat':{'id':self.admin},'text':'3'}))
        self.assertEqual(mc.display_row(i)[0]['style'],'success')
        self.assertEqual(inv.public(self.s,pid),3)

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
        data=next(d for m,d in self.api.calls if m=='sendMessage' and 'products)' in d.get('text',''))
        self.assertIn('ChatGPT',data['text'])
        self.assertIn('ChatGPT API 500M tokens',str(data['reply_markup']))
        self.assertEqual(merchant_catalog.stock('custom_soqid_chatgpt_4'), 0)
        self.assertNotIn('Stock:',str(data['reply_markup']))
        self.assertIn('danger',str(data['reply_markup']))
        self.bot.action(self.api,7,'merchant:section:claude')
        data=next(d for m,d in reversed(self.api.calls) if m=='sendMessage' and 'products)' in d.get('text',''))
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
        for entry in ('merchant:shop', 'products', 'merchant:folders'):
            self.bot.action(self.api, 7, entry)
            folders = self.api.calls[-1][1]['reply_markup']['inline_keyboard']
            keys = ['chatgpt', 'youtube', 'canva', 'capcut', 'claude', 'other', 'shahid', 'osn']
            self.assertEqual([b['callback_data'] for row in folders[:-2] for b in row],
                             ['merchant:section:' + key + ':0' for key in keys])
            self.assertEqual([len(row) for row in folders], [2,2,2,2,1,1])
            self.assertEqual(folders[-2][0]['callback_data'], 'merchant:section:all_products:0')
            self.assertEqual(folders[-1][0]['callback_data'], 'home')
        self.bot.action(self.api,7,folders[-2][0]['callback_data'])
        page = self.api.calls[-1][1]['reply_markup']['inline_keyboard']
        self.assertEqual([row[0]['callback_data'] for row in page[:3]], ['merchant:folders', 'merchant:search', 'merchant:available'])
        self.assertEqual(len([row for row in page if row[0]['callback_data'].startswith(('item:', 'miniinfo:')) and row[0].get('style') == 'danger']), 15)
        self.assertEqual(page[-1][0]['style'],'danger')
        self.assertEqual(page[-2][-1]['callback_data'],'merchant:section:all_products:1')
        self.bot.action(self.api,7,'merchant:section:all_products:1')
        next_page = self.api.calls[-1][1]['reply_markup']['inline_keyboard']
        self.assertEqual(next_page[-2][0]['callback_data'], 'merchant:section:all_products:0')
        self.bot.action(self.api,7,'merchant:folders')
        shop_buttons = str(next(d for m,d in reversed(self.api.calls) if m=='sendMessage' and 'reply_markup' in d)['reply_markup'])
        self.assertIn('merchant:section:chatgpt',shop_buttons); self.assertIn('merchant:section:all_products:0',shop_buttons); self.assertNotIn('جميع المنتجات',shop_buttons)
        self.assertNotIn('merchant:section:api_keys', shop_buttons)
        self.assertNotIn('merchant:section:ai_accounts', shop_buttons)
        self.assertIn("'callback_data': 'wallet'",guest_buttons)
        self.assertNotIn('wallet:topup',guest_buttons)
        self.assertNotIn("'callback_data': 'admin'",guest_buttons)
        self.assertNotIn('ob:',guest_buttons)
        self.api.calls.clear()
        self.s.start(self.api,self.admin)
        owner = next(d for m,d in self.api.calls if m=='sendMessage' and 'Your balance:' in d.get('text',''))
        actions = [b.get('callback_data') for row in owner['reply_markup']['inline_keyboard'] for b in row]
        self.assertNotIn('admin', actions)
        self.assertEqual([v for v in actions if v and v.startswith('ob:')], ['ob:menu'])
    def test_streaming_folders_open_their_own_products_and_return(self):
        import merchant_catalog as mc
        mc.setup()
        def click(route):
            self.bot.action(self.api, 7, route)
            return self.api.calls[-1][1]['reply_markup']['inline_keyboard']

        for lang, labels in [('ar', ['شاهد', 'OSN']), ('en', ['Shahid', 'OSN'])]:
            with self.s.db() as db:
                db.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (7,?,'USD')", (lang,))
            row = click('products')[-3]
            self.assertEqual([b['text'] for b in row], labels)
            for button, brand in zip(row, ('Shahid VIP', 'Osn+')):
                route = button['callback_data']
                page = click(route)
                products = [b for line in page for b in line if b['callback_data'].startswith('miniinfo:')]
                self.assertTrue(products)
                self.assertTrue(all(brand in b['text'] for b in products))
                back = click(products[0]['callback_data'])[-1][0]
                self.assertEqual(back['callback_data'], route)

        groups = mc.folder_items()
        self.assertTrue(set(groups['shahid'] + groups['osn']).isdisjoint(groups['other']))
        self.assertTrue(set(groups['ai_accounts'] + groups['api_keys']).issubset(mc.mixed_items(groups)))

    def test_reply_keyboard_products_opens_folders_even_during_search(self):
        import merchant_catalog as mc
        mc.setup()
        for lang, caption in [('ar', '🛍️ المنتجات'), ('en', '🛍️ Products')]:
            with self.s.db() as db:
                db.execute("INSERT OR REPLACE INTO preferences(cid,lang,currency) VALUES (7,?,'USD')", (lang,))
            self.assertEqual(self.bot.MENU[caption], 'products')
            row = self.s.menu(7)['keyboard'][0]
            self.assertEqual(self.bot.MENU[row[0]['text']], 'start')
            self.assertEqual(self.bot.MENU[row[1]['text']], 'products')
            self.bot.action(self.api, 7, 'merchant:search')
            self.assertTrue(self.s.catalog_search_input(self.api, {'chat': {'id':7}, 'text': caption}))
            self.assertEqual(self.api.calls[-1][1]['reply_markup']['inline_keyboard'][0][0]['callback_data'],
                             'merchant:section:chatgpt:0')

    def test_mixed_catalog_and_scoped_filters(self):
        import merchant_catalog as mc
        mc.setup()
        groups = mc.folder_items()
        mixed = mc.mixed_items(groups)
        self.assertEqual(set(mixed), set(mc.all_visible_product_ids()) | set(range(len(mc.MINI_PRODUCTS))))
        self.assertEqual(len(mixed), len(set(mixed)))
        self.assertEqual(mixed[:5], [groups[k][0] for k in ('chatgpt','youtube','canva','capcut','claude')])

        def callbacks(action):
            self.bot.action(self.api, 7, action)
            return [b['callback_data'] for row in self.api.calls[-1][1]['reply_markup']['inline_keyboard'] for b in row]

        for key, items in groups.items():
            found = []
            for page in range((len(items) + mc.PAGE_SIZE - 1) // mc.PAGE_SIZE):
                links = callbacks(f'merchant:section:{key}:{page}')
                self.assertEqual(links[:3], ['merchant:folders', 'merchant:search:'+key, 'merchant:available:'+key])
                found.extend(int(x.split(':')[1]) if x.startswith('miniinfo:') else x[5:]
                             for x in links if x.startswith(('item:', 'miniinfo:')))
            self.assertEqual(found, items)
        with patch.object(mc,'stock',return_value=2), patch.object(self.s,'can_order',return_value=True):
            visible = callbacks('merchant:available:youtube')
            self.assertEqual([x[5:] for x in visible if x.startswith('item:')], groups['youtube'])
            self.assertFalse(any(x.startswith('miniinfo:') for x in visible))
        callbacks('merchant:search:canva')
        self.assertTrue(self.s.catalog_search_input(self.api, {'chat':{'id':7}, 'text':'ChatGPT'}))
        self.assertNotIn('item:',str(self.api.calls[-1][1]['reply_markup']))
        self.assertNotIn('miniinfo:',str(self.api.calls[-1][1]['reply_markup']))
        callbacks('merchant:search:chatgpt')
        callbacks('products')
        self.assertFalse(self.s.catalog_search_input(self.api, {'chat':{'id':7}, 'text':'Canva'}))

    def test_product_search_and_in_stock_filters(self):
        import merchant_catalog as mc
        mc.setup()
        self.bot.action(self.api, 7, 'merchant:search')
        self.assertTrue(self.s.catalog_search_input(self.api, {'chat': {'id': 7}, 'text': 'CODEX'}))
        result = self.api.calls[-1][1]
        self.assertIn('CODEX', result['text'])
        self.assertIn('miniinfo:', str(result['reply_markup']))
        with patch.object(mc,'stock', return_value=0):
            self.bot.action(self.api, 7, 'merchant:available')
            empty = self.api.calls[-1][1]
            self.assertIn('(0 ', empty['text'])
            self.assertNotIn('miniinfo:', str(empty['reply_markup']))
            self.assertNotIn('item:', str(empty['reply_markup']))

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
        self.assertIn('ob:menu', actions)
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
