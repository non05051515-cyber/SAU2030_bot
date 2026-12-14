import os, unittest
from unittest.mock import patch
import payment_mode as pm
class PaymentModeTests(unittest.TestCase):
 def test_default_current(self):
  self.assertEqual(pm.payment_mode({}),'current')
  self.assertFalse(pm.blocked_callback('paycrypto:x',{}))
 def test_stars_only_blocks_non_stars(self):
  env={'PAYMENT_MODE':'stars_only'}
  for cb in ('paywallet:x','paycrypto:x','paybybit:x','custompay:x','paygifts:x','walletmethod:x','topup:x'):
   self.assertTrue(pm.blocked_callback(cb,env),cb)
  self.assertFalse(pm.blocked_callback('paystars:x',env))
  self.assertFalse(pm.blocked_callback('home',env))
 def test_external_links(self):
  rows=pm.external_payment_buttons({})
  self.assertEqual(rows[0][0]['url'],'https://soqid.app')
  self.assertEqual(rows[1][0]['url'],'https://t.me/SOQ_IDbot')
  env={'SECOND_BOT_USERNAME':'@Other_bot','SOQID_WEBSITE_URL':'https://soqid.app/'}
  self.assertEqual(pm.second_bot_url(env),'https://t.me/Other_bot')
  self.assertEqual(pm.website_url(env),'https://soqid.app')
 def test_coming_soon(self):
  self.assertIn('قريباً',pm.COMING_SOON_TEXT);self.assertIn('Coming soon',pm.COMING_SOON_TEXT)
  self.assertTrue(os.path.exists(pm.COMING_SOON_ANIMATION))
  with open(pm.COMING_SOON_ANIMATION,'rb') as f: self.assertIn(f.read(6),(b'GIF87a',b'GIF89a'))
 def test_storefront_stars_only_rows(self):
  import storefront
  sent={}
  orig_send,orig_product,orig_totals,orig_name=storefront.send,storefront.can_order,storefront.checkout_totals,storefront.summary
  try:
   storefront.send=lambda api,cid,text,markup=None: sent.update(text=text,markup=markup)
   storefront.can_order=lambda pid:True
   storefront.checkout_totals=lambda cid,pid:(37.5,10.0,None)
   storefront.summary=lambda cid,pid:'منتج'
   with patch.dict(os.environ,{'PAYMENT_MODE':'stars_only'}): storefront.payments(object(),1,'p1')
  finally:
   storefront.send,storefront.can_order,storefront.checkout_totals,storefront.summary=orig_send,orig_product,orig_totals,orig_name
  flat=[b for row in sent['markup']['inline_keyboard'] for b in row]
  callbacks=[b.get('callback_data','') for b in flat];urls=[b.get('url','') for b in flat]
  self.assertIn('paystars:p1',callbacks)
  self.assertFalse(any(c.startswith(('paywallet','paycrypto','paybybit','custompay','paygifts')) for c in callbacks))
  self.assertIn('https://soqid.app',urls);self.assertIn('https://t.me/SOQ_IDbot',urls)
if __name__=='__main__': unittest.main()
