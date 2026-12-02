"""Add catalog products from the private Telegram owner panel."""
import base64
import json
import os
import re
import urllib.request
import uuid
from decimal import Decimal

ACTION = "owner:add-product"
FIELDS = {
    "title": "أرسل اسم المنتج (حتى 80 حرفًا).",
    "price": "أرسل السعر بالدولار، مثال 5.49.",
    "description": "أرسل وصف المنتج (حتى 1000 حرف).",
    "image": "أرسل صورة المنتج، أو رد بكلمة «تخطي».",
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


def draft_key(cid):
    return f"add-product:{cid}"


def load(bot, cid):
    with bot.db() as connection:
        row = connection.execute("SELECT value FROM bot_state WHERE key=?", (draft_key(cid),)).fetchone()
    return json.loads(row["value"]) if row else None


def save(bot, cid, draft):
    with bot.db() as connection:
        if draft is None:
            connection.execute("DELETE FROM bot_state WHERE key=?", (draft_key(cid),))
        else:
            connection.execute("""INSERT INTO bot_state(key,value) VALUES (?,?)
              ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (draft_key(cid), json.dumps(draft)))


def prompt(bot, cid, draft, text=None):
    message = bot.telegram("sendMessage", chat_id=cid, text=text or FIELDS[draft["step"]],
                           reply_markup={"force_reply": True})
    draft["prompt_id"] = message["message_id"]
    save(bot, cid, draft)


def confirm_menu(bot, cid, draft, error=""):
    body = (f"{draft['title']}\nالقسم: {draft['category_name']}\n"
            f"السعر: {bot.usd_amount(draft['price_cents'])}\n\n{draft['description']}")
    return bot.send_menu(cid, (error + "\n\n" if error else "") + body, [
        [bot.button("✅ حفظ المنتج", callback_data=f"{ACTION}:save:{draft['id']}", style="success")],
        [bot.button("إلغاء", callback_data=ACTION + ":cancel")],
    ])


def action(bot, cid, args):
    back = [bot.button("↩️ لوحة التحكم", callback_data="admin")]
    draft = load(bot, cid)
    if args == ["cancel"]:
        save(bot, cid, None)
        return bot.send_menu(cid, "أُلغيت إضافة المنتج.", [back])
    if draft:
        if args == ["save", draft["id"]] and draft["step"] == "confirm":
            status, result = bot.store_request("/internal/catalog/products", {
                key: draft[key] for key in ("id", "category", "title", "price_cents", "description", "image")
            } | {"admin_id": str(cid)})
            if status != 200 or result.get("id") != draft["id"]:
                return confirm_menu(bot, cid, draft, "تعذر حفظ المنتج. حاول مرة ثانية.")
            save(bot, cid, None)
            token = bot.inventory_product_token(result["id"])
            return bot.send_menu(cid, "تمت إضافة المنتج ✅\nأضف بيانات التسليم ليصبح متاحًا للشراء.", [
                [bot.button("📦 إضافة مخزون لهذا المنتج", callback_data="owner:inventory-pick:" + token, style="success")],
                back,
            ])
        if draft["step"] == "confirm":
            return confirm_menu(bot, cid, draft)
        bot.send_menu(cid, "عندك منتج قيد الإضافة. رد على الرسالة التالية أو اضغط إلغاء.",
                      [[bot.button("إلغاء", callback_data=ACTION + ":cancel")]])
        return prompt(bot, cid, draft)
    if args and (len(args) != 2 or args[0] != "category"):
        return
    status, catalog = bot.store_request("/api/catalog")
    if status != 200:
        return bot.send_menu(cid, "تعذر تحميل أقسام المتجر. حاول مرة ثانية.", [back])
    categories = {item["id"]: item.get("ar") or item.get("name") or item["id"] for item in catalog["categories"]}
    if not args:
        rows = [[bot.button(name, callback_data=f"{ACTION}:category:{key}")] for key, name in categories.items()]
        return bot.send_menu(cid, "اختر قسم المنتج الجديد.", rows + [back])
    category = args[1]
    if category in categories:
        return prompt(bot, cid, {"id": "tg-" + uuid.uuid4().hex, "category": category,
                                 "category_name": categories[category], "step": "title"})


def product_image(bot, photos):
    for photo in reversed(photos):
        if not 0 < photo.get("file_size", 0) <= 250000:
            continue
        info = bot.telegram("getFile", file_id=photo["file_id"])
        path = info.get("file_path", "")
        if not re.fullmatch(r"photos/[A-Za-z0-9_.-]+", path):
            continue
        url = "https://api.telegram.org/file/bot" + os.environ["BOT_TOKEN"] + "/" + path
        with urllib.request.urlopen(url, timeout=8) as response:
            data = response.read(250001)
        if len(data) <= 250000 and data.startswith(b"\xff\xd8\xff"):
            return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    return None


def reply(bot, cid, message, text):
    reply_to = message.get("reply_to_message", {})
    if not reply_to or not reply_to.get("from", {}).get("is_bot"):
        return False
    draft = load(bot, cid)
    if not draft or draft["step"] == "confirm" or reply_to.get("message_id") != draft["prompt_id"]:
        return False
    step = draft["step"]
    if text == "/cancel":
        action(bot, cid, ["cancel"])
    elif step == "title" and 0 < len(text) <= 80 and "\n" not in text:
        draft.update(title=text, step="price")
        prompt(bot, cid, draft)
    elif step == "price":
        amount = text.translate(DIGITS).replace(",", ".")
        cents = int(Decimal(amount) * 100) if re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?", amount) else 0
        if 0 < cents <= 10000000:
            draft.update(price_cents=cents, step="description")
        prompt(bot, cid, draft)
    elif step == "description" and 0 < len(text) <= 1000:
        draft.update(description=text, step="image")
        prompt(bot, cid, draft)
    elif step == "image":
        try:
            image = "" if text == "تخطي" else product_image(bot, message.get("photo", []))
        except (OSError, bot.TelegramError):
            image = None
        if image is None:
            prompt(bot, cid, draft, "تعذر استخدام الصورة. أرسل صورة أصغر أو رد بكلمة «تخطي».")
        else:
            draft.update(image=image, step="confirm")
            save(bot, cid, draft)
            confirm_menu(bot, cid, draft)
    else:
        prompt(bot, cid, draft)
    return True
