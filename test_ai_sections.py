"""حسابات AI / مفاتيح API split, stock colours, and /start escape."""
import pathlib
import merchant_catalog as mc

# Explicit editable category wins (owner moves products in the panel).
assert mc.classify_ai_product('ai_accounts', 'OpenAI API credit') == 'ai_accounts'
assert mc.classify_ai_product('api_keys', 'ChatGPT Plus') == 'api_keys'
# Brand AI products are accounts; key/credit/token names are keys.
assert mc.classify_ai_product('chatgpt', 'ChatGPT Plus 1 Month') == 'ai_accounts'
assert mc.classify_ai_product('claude', 'Claude Pro account') == 'ai_accounts'
assert mc.classify_ai_product('chatgpt', 'ChatGPT API 500M tokens') == 'api_keys'
assert mc.classify_ai_product('openai', 'OpenAI API credit $10') == 'api_keys'
assert mc.classify_ai_product('', 'مفتاح API جاهز') == 'api_keys'
assert mc.classify_ai_product('', 'حساب ChatGPT جاهز') == 'ai_accounts'
# Non-AI products stay out of both buttons (still in shop/featured).
assert mc.classify_ai_product('youtube', 'YouTube Premium') is None
assert mc.classify_ai_product('capcut', 'CapCut Pro 1M') is None
assert mc.classify_ai_product('canva', 'Canva Pro') is None

# Green in stock, red out of stock.
orig_stock, orig_can, orig_in = mc.stock, mc.s.can_order, mc.s.in_stock
try:
    mc.stock = lambda pid: 3; mc.s.can_order = lambda pid: True
    assert mc.product_style('custom_x') == 'success'
    mc.stock = lambda pid: 0
    assert mc.product_style('custom_x') == 'danger'
    # Category button: transparent/default (no success) while in stock,
    # red only when every product in the category is sold out.
    mc.stock = lambda pid: 3
    assert mc.category_style(['custom_x']) is None
    assert mc.category_style(['custom_x']) != 'success'
    mc.stock = lambda pid: 0
    mc.s.in_stock = lambda pid: False; assert mc.category_style(['custom_x', 'custom_y']) == 'danger'; mc.s.in_stock = lambda pid: True; assert mc.category_style(['custom_x']) is None
    assert mc.category_style([]) == 'danger'
finally:
    mc.stock, mc.s.can_order, mc.s.in_stock = orig_stock, orig_can, orig_in

# Section routing + welcome buttons are wired to the AI sections.
src = pathlib.Path('merchant_catalog.py').read_text(encoding='utf-8')
assert 'candidates = ai_catalog()[category]' in src
assert 'style=product_style(pid)' in src
welcome = pathlib.Path('welcome_editor.py').read_text(encoding='utf-8')
assert 'merchant:section:ai_accounts' in welcome
assert 'merchant:section:api_keys' in welcome

# /start clears stuck input state before any input handler can intercept it.
bot = pathlib.Path('bot.py').read_text(encoding='utf-8')
assert "DELETE FROM admin_state WHERE cid=?" in bot
assert bot.index("if txt.startswith('/start'):") < bot.index('handle_private_message')
order = pathlib.Path('product_order.py').read_text(encoding='utf-8')
assert "raw.startswith('/')" in order
print('AI_SECTIONS_OK')
