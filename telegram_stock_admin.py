"""Collect and commit a private batch without storing its account data in bot state."""
import uuid

PREFIX = "stock:"
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def request(bot, cid, draft, operation, **fields):
    return bot.store_request("/internal/inventory", {
        "operation": operation, "admin_id": str(cid), "batch_id": draft["id"],
        "product_id": draft["product"], **fields,
    })


def action(bot, cid, args):
    draft = bot.read_state(f"stock:{cid}")
    back = [bot.button("↩️ لوحة التحكم", callback_data="admin")]
    if args == ["cancel"]:
        if draft and "quantity" in draft:
            status, _ = request(bot, cid, draft, "cancel")
            if status not in (200, 409):
                return bot.send_menu(cid, "تعذر إلغاء الدفعة. حاول مرة ثانية.", [back])
        bot.write_state(f"stock:{cid}", None)
        return bot.send_menu(cid, "أُغلقت إضافة المخزون.", [back])
    if args == ["finish"] and draft and draft.get("step") == "finish":
        status, result = request(bot, cid, draft, "finish", expected_count=draft["quantity"])
        if status == 200:
            bot.write_state(f"stock:{cid}", None)
            return bot.send_menu(cid, f"تم حفظ {result['batch_count']} في المخزون ✅\n"
                                 f"المتوفر الآن {result['product_count']}. الإعلان في طابور الإرسال.", [back])
        return prompt(bot, cid, draft, "تعذر حفظ الدفعة. حاول مرة ثانية.")
    if draft:
        if len(args) == 2 and args[0] == "mode" and args[1] in ("bulk", "single") and draft["step"] == "mode":
            draft.update(step="accounts", mode=args[1], count=0)
        return prompt(bot, cid, draft)
    if len(args) == 2 and args[0] == "pick":
        draft = {"id": str(uuid.uuid4()), "product": args[1], "step": "quantity"}
        return prompt(bot, cid, draft)
    status, catalog = bot.store_request("/api/catalog")
    if status != 200:
        return bot.send_menu(cid, "تعذر تحميل المنتجات. حاول مرة ثانية.", [back])
    if len(args) == 2 and args[0] == "category":
        rows = [[bot.button(f"{item['name'][0]} · {item['checkout_stock']}", callback_data=PREFIX + "pick:" + key)]
                for key, item in catalog["products"].items()
                if item["category"] == args[1] and len((PREFIX + "pick:" + key).encode()) <= 64]
        return bot.send_menu(cid, "اختر المنتج لإضافة مخزون." if rows else "هذا القسم ما فيه منتجات.",
                             rows + [[bot.button("↩️ الأقسام", callback_data=PREFIX + "open")], back])
    rows = [[bot.button(item.get("ar") or item["name"], callback_data=PREFIX + "category:" + item["id"])]
            for item in catalog["categories"]]
    return bot.send_menu(cid, "اختر قسم المنتج.", rows + [back])


def prompt(bot, cid, draft, error=""):
    step = draft["step"]
    cancel = [bot.button("إلغاء", callback_data=PREFIX + "cancel")]
    if step == "mode":
        rows = [[bot.button("إرسال الحسابات دفعة واحدة", callback_data=PREFIX + "mode:bulk")],
                [bot.button("إرسال حساب واحد في كل رسالة", callback_data=PREFIX + "mode:single")], cancel]
        bot.write_state(f"stock:{cid}", draft)
        return bot.send_menu(cid, f"الكمية المطلوبة {draft['quantity']}. كيف تبي تضيف بيانات التسليم؟", rows)
    if step == "finish":
        bot.write_state(f"stock:{cid}", draft)
        return bot.send_menu(cid, (error + "\n" if error else "") + f"الدفعة جاهزة وفيها {draft['quantity']} حساب. بعد الحفظ ينرسل الإعلان تلقائيًا.", [
            [bot.button("حفظ المخزون ✅", callback_data=PREFIX + "finish")], cancel])
    if step == "quantity":
        wording = "أرسل الكمية اللي تبي تضيفها من 1 إلى 100. أرسل /cancel للإلغاء."
    else:
        remaining = draft["quantity"] - draft["count"]
        instruction = ("أرسل بيانات الحسابات، كل حساب في سطر. إذا البيانات طويلة قسمها على رسائل."
                       if draft["mode"] == "bulk" else "أرسل بيانات حساب واحد في هذه الرسالة.")
        wording = f"{instruction}\nالمتبقي {remaining}. أرسل /cancel للإلغاء."
    message = bot.telegram("sendMessage", chat_id=cid, text=(error + "\n" if error else "") + wording,
                           reply_markup={"force_reply": True}, protect_content=True)
    draft["prompt_id"] = message["message_id"]
    bot.write_state(f"stock:{cid}", draft)


def reply(bot, cid, message, text):
    draft = bot.read_state(f"stock:{cid}")
    if not draft:
        return False
    if text == "/cancel":
        action(bot, cid, ["cancel"])
        return True
    reply_to = message.get("reply_to_message", {})
    if draft["step"] not in ("quantity", "accounts") or reply_to.get("message_id") != draft.get("prompt_id"):
        return False
    error = ""
    if draft["step"] == "quantity":
        value = text.translate(DIGITS)
        if not value.isascii() or not value.isdecimal() or len(value) > 3 or not 1 <= int(value) <= 100:
            error = "أرسل كمية صحيحة."
        else:
            status, _ = request(bot, cid, draft, "begin")
            if status == 200:
                draft.update(step="mode", quantity=int(value))
            else:
                error = "تعذر فتح دفعة لهذا المنتج."
    else:
        units = [line.strip() for line in text.splitlines() if line.strip()]
        if draft["mode"] == "single" and units:
            units = [" | ".join(units)]
        if not units or len(units) > draft["quantity"] - draft["count"] or any(len(unit) > 2000 for unit in units):
            error = "تحقق من عدد الحسابات وطول كل سجل."
        else:
            status, result = request(bot, cid, draft, "append", units=units)
            if status != 200:
                error = "تعذر حفظ البيانات. حاول مرة ثانية."
            else:
                draft["count"] = result["batch_count"]
                if draft["count"] == draft["quantity"]:
                    draft["step"] = "finish"
                elif result["added"] < len(units):
                    error = "تم تجاهل البيانات المكررة. أرسل حسابات مختلفة للكمية المتبقية."
    prompt(bot, cid, draft, error)
    return True
