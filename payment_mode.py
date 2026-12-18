"""Switchable Telegram payment policy.
PAYMENT_MODE=current (default) keeps today's in-Telegram methods.
PAYMENT_MODE=stars_only keeps Telegram Stars inside Telegram and sends
every other method to the external website / second bot. Nothing is
deleted: switching back restores current behaviour.
"""
import os, re
CURRENT='current'; STARS_ONLY='stars_only'
_ALIASES={'':CURRENT,'current':CURRENT,'legacy':CURRENT,'all':CURRENT,'stars_only':STARS_ONLY,'stars-only':STARS_ONLY,'stars':STARS_ONLY}
BLOCKED_CALLBACK_PREFIXES=('paywallet','paycrypto','paybybit','custompay','paygifts','giftclaim','walletmethod','walletcrypto','walletbybit','walletcustom','topup','bybitid','trc20','bep20','receipt')
COMING_SOON_TEXT='قريباً… انتظرونا ⭐\nComing soon… Stay tuned ⭐\nتحديث الدفع بنجوم تيليجرام قادم | Telegram Stars payment update is on its way'
COMING_SOON_ANIMATION='assets/coming_soon.gif'
def payment_mode(env=None):
 env=os.environ if env is None else env
 return _ALIASES.get(str(env.get('PAYMENT_MODE',CURRENT)).strip().lower(),CURRENT)
def stars_only(env=None): return payment_mode(env)==STARS_ONLY
def website_url(env=None):
 env=os.environ if env is None else env
 url=str(env.get('SOQID_WEBSITE_URL','https://soqid.app')).strip().rstrip('/')
 return url if re.match(r'^https://[^\s]+$',url) else 'https://soqid.app'
def _username(env,key,default):
 env=os.environ if env is None else env
 name=str(env.get(key,default)).strip().lstrip('@')
 return name if re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}',name) else default
def main_bot_username(env=None): return _username(env,'MAIN_BOT_USERNAME','SAU2030_bot')
def second_bot_username(env=None): return _username(env,'SECOND_BOT_USERNAME','SOQ_IDbot')
def main_bot_url(env=None): return 'https://t.me/'+main_bot_username(env)
def second_bot_url(env=None): return 'https://t.me/'+second_bot_username(env)
def external_payment_buttons(env=None):
 return [[{'text':'🌐 الدفع بطرق أخرى | Other payment methods','url':website_url(env)}],[{'text':'🤖 بوت طرق الدفع الأخرى @'+second_bot_username(env),'url':second_bot_url(env)}]]
def wallet_payment_buttons(env=None):
 return [[{'text':'⭐ الدفع بنجوم تيليجرام | Pay with Telegram Stars','callback_data':'walletstars','style':'success'}], [{'text':'💳 طرق دفع أخرى | Other payment methods','url':website_url(env)+'/topup','style':'success'}]]
def blocked_callback(data,env=None): return stars_only(env) and str(data or '').startswith(BLOCKED_CALLBACK_PREFIXES)
def coming_soon_enabled(env=None):
 env=os.environ if env is None else env
 return str(env.get('COMING_SOON_ANIMATION','1')).strip().lower() not in ('0','false','no','off')
def coming_soon_animation(env=None):
 env=os.environ if env is None else env
 return str(env.get('COMING_SOON_ANIMATION_URL','')).strip() or COMING_SOON_ANIMATION
