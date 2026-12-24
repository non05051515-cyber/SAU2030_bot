import sqlite3, button_layout as bl
class Fake:
    UI_ICON_LABELS={}
    def __init__(self): self.labels={"nav_back":"رجوع مخصص"}; self.icons={"nav_back":"123","p1":"456"}
    def lang(self,cid): return "ar"
    def ui_label(self,k,d): return self.labels.get(k,d)
    def ui_icon(self,k): return self.icons.get(k)
    def btn(self,label,action=None,icon=None,style=None,url=None,web_app=None):
        b={"text":label,"callback_data":action,"style":style}
        if icon: b["icon_custom_emoji_id"]=icon
        return b
def test_navigation_payload():
    s=Fake(); b=bl.nav_btn(s,1,"nav_back","home")
    assert b=={"text":"رجوع مخصص","callback_data":"home","style":"danger","icon_custom_emoji_id":"123"}
    assert bl.nav_btn(s,1,"nav_main","home")["style"]=="danger"
    assert bl.nav_btn(s,1,"nav_next","x")["text"]=="التالي"
    assert bl.nav_btn(s,1,"nav_buy","buy:1")["style"]=="success"
    assert bl.nav_btn(s,1,"nav_folders","merchant:folders")["text"]=="عرض بالمجلدات"
def test_product_payload():
    s=Fake(); b=bl.product_btn(s,1,"p1","ChatGPT","merchant:product:p1")
    assert b["style"]=="success" and b["icon_custom_emoji_id"]=="456" and b["callback_data"]=="merchant:product:p1"
def test_reset_once_keeps_products(tmp_path):
    db=tmp_path/"t.db"; c=sqlite3.connect(db)
    c.executescript("CREATE TABLE ui_button_labels(k TEXT,v TEXT);CREATE TABLE category_icons(k TEXT,v TEXT);CREATE TABLE products(id TEXT,price INT);INSERT INTO ui_button_labels VALUES('a','b');INSERT INTO category_icons VALUES('a','1');INSERT INTO products VALUES('p',10);"); c.commit(); c.close()
    class S:
        def db(self): return sqlite3.connect(db)
    assert bl.reset_overrides_once(S()) is True
    assert bl.reset_overrides_once(S()) is False
    c=sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM ui_button_labels").fetchone()[0]==0
    assert c.execute("SELECT COUNT(*) FROM category_icons").fetchone()[0]==0
    assert c.execute("SELECT price FROM products").fetchone()[0]==10
def test_source_layout():
    mc=open("merchant_catalog.py").read(); ph=open("pandora_home.py").read()
    assert 'section(api, cid, "all_products", page)' in mc
    assert "merchant:folders" in mc and "nav_folders" in mc and "{page+1}/{pages}" in mc
    assert "nav_back" in mc and "nav_main" in mc
    assert "home_referrals" in ph and "home_support" in ph and "danger" in ph
    assert "ownerbuttons:list:navigation" in ph and "ownerbuttons:list:sections" in ph


def test_animated_only_no_static_fallback():
    import animated_button_icons as abi
    for text in ["\U0001f916 ChatGPT", "\u25b6\ufe0f YouTube", "\U0001f3a8 Canva"]:
        b = abi.decorate({"inline_keyboard": [[{"text": text, "callback_data": "merchant:section:chatgpt:0"}]]}, {"sparkles": "999"})["inline_keyboard"][0][0]
        assert b["icon_custom_emoji_id"] == "999"
        assert b["text"] and not b["text"][0].isspace()
        assert abi.clean_label(b["text"]) == b["text"]
