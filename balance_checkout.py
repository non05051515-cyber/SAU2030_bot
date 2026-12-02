"""Telegram balance checkout for the existing store wallet."""
import re
import time

PREFIX = "ramzoon:buy:"
RETURN = "ramzoon:return-product:"
ITEM = "ramzoon:catalog-item:"
ENDPOINT = "/internal/wallet/checkout"


def setup(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS checkout_returns (
        cid INTEGER PRIMARY KEY, token TEXT NOT NULL, order_id TEXT NOT NULL
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS checkout_topup_alerts (
        receipt_id INTEGER PRIMARY KEY, cid INTEGER NOT NULL, balance_cents INTEGER NOT NULL,
        token TEXT, order_id TEXT, sent INTEGER NOT NULL DEFAULT 0, retry_at INTEGER NOT NULL DEFAULT 0
    )""")


def request(bot, operation, cid=None, **data):
    if cid is not None:
        data["telegram_id"] = str(cid)
    return bot.store_request(ENDPOINT, {"operation": operation, **data})


def buy_button(bot, language, token):
    return bot.button(bot.localized(language, "شراء الآن 🛒", "Buy now 🛒"),
                      callback_data=PREFIX + "open:" + token, style="success")


def back_button(bot, language, token):
    return bot.button(bot.localized(language, "العودة للمنتج ↩️", "Back to product ↩️"),
                      callback_data=RETURN + token)


def show_quote(bot, cid, language, token, quote, *, changed=False):
    tr = lambda ar, en: bot.localized(language, ar, en)
    money = bot.usd_amount
    back = [back_button(bot, language, token)]
    if not quote.get("stock"):
        return bot.send_menu(cid, tr("غير متوفر 🔴", "Out of stock 🔴"), [back])
    price, balance = quote["price_cents"], quote["balance_cents"]
    title = quote["name"][language == "en"]
    heading = tr("تغيّر السعر. راجع السعر الجديد.", "The price changed. Review the new price.") + "\n\n" if changed else ""
    price_line = tr(f"سعر المنتج: {money(price)}", f"Product price: {money(price)}")
    balance_line = tr(f"رصيدك الحالي: {money(balance)}", f"Current balance: {money(balance)}")
    if quote["missing_cents"]:
        with bot.db() as connection:
            connection.execute("""INSERT INTO checkout_returns VALUES (?,?,?)
              ON CONFLICT(cid) DO UPDATE SET token=excluded.token,order_id=excluded.order_id""",
                               (cid, token, quote["id"]))
        text = tr("رصيدك الحالي لا يكفي لشراء هذا المنتج.", "Your balance is too low for this product.")
        missing = money(quote["missing_cents"])
        amount = tr(f"المبلغ المطلوب: {missing}", f"Amount needed: {missing}")
        rows = [[bot.button(tr("شحن الرصيد 💳", "Top up 💳"), callback_data=bot.EXTERNAL_PAYMENT_MENU,
                            style="success")], back]
        return bot.send_menu(cid, heading + f"{text}\n\n{title}\n{price_line}\n{balance_line}\n{amount}", rows)
    oid = quote["id"]
    remaining = money(balance - price)
    after = tr(f"الرصيد بعد الشراء: {remaining}", f"Balance after purchase: {remaining}")
    return bot.send_menu(cid, heading + f"{title}\n{price_line}\n{balance_line}\n{after}", [
        [bot.button(tr("تأكيد الشراء ✅", "Confirm purchase ✅"), callback_data=PREFIX + "confirm:" + oid, style="success"),
         bot.button(tr("إلغاء ❌", "Cancel ❌"), callback_data=PREFIX + "cancel:" + oid, style="danger")],
    ])


def open_checkout(bot, cid, language, token, *, changed=False):
    status, catalog = bot.store_request("/api/catalog")
    pid = next((pid for pid in catalog.get("products", {}) if bot.inventory_product_token(pid) == token), None) if status == 200 else None
    if pid:
        status, quote = request(bot, "prepare", cid, product_id=pid)
        if status == 200:
            return show_quote(bot, cid, language, token, quote, changed=changed)
    bot.send_menu(cid, bot.localized(language, "تعذر تحميل الشراء الآن. حاول مرة ثانية.",
                                      "Checkout is currently unavailable. Try again."),
                  [[back_button(bot, language, token)]])


def clear_return(bot, cid, order_id):
    with bot.db() as connection:
        connection.execute("DELETE FROM checkout_returns WHERE cid=? AND order_id=?", (cid, order_id))


def fulfill(bot, order):
    cid = int(order["telegram_id"])
    clear_return(bot, cid, order["id"])
    if order.get("status") == "delivered":
        return True
    if not order.get("delivery"):
        return False
    language, _ = bot.preference(cid)
    text = bot.localized(language, f"تم الشراء بنجاح ✅\nرقم الطلب: #{order['id']}",
                         f"Purchase successful ✅\nOrder number: #{order['id']}")
    # Repeating the same edit after an ambiguous Telegram response cannot deliver a second message.
    try:
        bot.telegram("editMessageText", chat_id=cid, message_id=order["message_id"],
                     text=f"{text}\n\n{order['delivery']}", reply_markup={"inline_keyboard": []},
                     link_preview_options={"is_disabled": True})
    except bot.TelegramError as error:
        if not error.not_modified:
            return False
    request(bot, "delivered", cid, id=order["id"])
    return True


def handle(bot, cid, language, callback, value):
    message = callback.get("message", {})
    chat = message.get("chat", {})
    if chat.get("id") != cid or chat.get("type") != "private":
        return
    action, _, arg = value.removeprefix(PREFIX).partition(":")
    tr = lambda ar, en: bot.localized(language, ar, en)
    if action == "open" and re.fullmatch(r"[0-9a-f]{24}", arg):
        return open_checkout(bot, cid, language, arg)
    if action not in ("confirm", "cancel") or not re.fullmatch(r"[0-9a-f-]{36}", arg):
        return
    if action == "confirm" and type(message.get("message_id")) is not int:
        return
    status, result = request(bot, action, cid, id=arg, message_id=message.get("message_id"))
    if status == 200:
        if action == "cancel":
            clear_return(bot, cid, arg)
            token = bot.inventory_product_token(result["product_id"])
            text = (tr("ألغي تأكيد الشراء.", "Purchase canceled.") if result["status"] == "cancelled"
                    else tr("سبق تحديث حالة الطلب. راجع «طلباتي».", "This order was already updated. Check My orders."))
            return bot.send_menu(cid, text, [[back_button(bot, language, token)]])
        if not fulfill(bot, result):
            return bot.send_menu(cid, tr(f"تم الدفع للطلب #{arg}. تعذّر التسليم مؤقتًا وستُعاد المحاولة.",
                                         f"Order #{arg} was paid. Delivery will be retried."), [])
        return
    error = result.get("error")
    if error == "checkout_closed" or status == 404:
        return bot.send_menu(cid, tr("انتهت صلاحية التأكيد. افتح المنتج للشراء من جديد.",
                                     "This confirmation is closed. Reopen the product to buy."),
                             [[bot.button(tr("القائمة الرئيسية", "Main menu"), callback_data="ramzoon:home")]])
    pid = result.get("product_id")
    if pid:
        token = bot.inventory_product_token(pid)
        if error in ("price_changed", "product_changed"):
            return open_checkout(bot, cid, language, token, changed=error == "price_changed")
        if error in ("insufficient_balance", "out_of_stock"):
            return show_quote(bot, cid, language, token, result)
    return bot.send_menu(cid, tr("تعذر التحقق من الطلب. أعد المحاولة من رسالة التأكيد.",
                                 "Could not verify the order. Retry from the confirmation message."), [])


def queue_topup(connection, receipt_id, cid, balance):
    connection.execute("""INSERT OR IGNORE INTO checkout_topup_alerts(receipt_id,cid,balance_cents,token,order_id)
      SELECT ?,?,?,token,order_id FROM (SELECT 1)
      LEFT JOIN checkout_returns ON cid=?""", (receipt_id, cid, balance, cid))


def send_topup_alert(bot, receipt_id=None):
    now = int(time.time())
    with bot.db() as connection:
        row = connection.execute("""UPDATE checkout_topup_alerts SET retry_at=?
          WHERE receipt_id=(SELECT receipt_id FROM checkout_topup_alerts
            WHERE sent=0 AND retry_at<=? AND (? IS NULL OR receipt_id=?)
            ORDER BY receipt_id LIMIT 1) RETURNING *""", (now+60, now, receipt_id, receipt_id)).fetchone()
    if row is None:
        return
    cid, token = row["cid"], row["token"]
    language, _ = bot.preference(cid)
    balance = bot.usd_amount(row["balance_cents"])
    text = bot.localized(language,
        f"تمت إضافة الرصيد إلى حسابك بنجاح.\nرصيدك الحالي: {balance}",
        f"Your balance was credited successfully.\nCurrent balance: {balance}")
    rows = []
    if token:
        text += bot.localized(language, "\n\nيمكنك العودة للمنتج وإتمام الشراء.",
                             "\n\nYou can return to the product to complete your purchase.")
        rows = [[bot.button(bot.localized(language, "العودة إلى المنتج 🛒", "Return to product 🛒"),
                            callback_data=RETURN + token)]]
        order = row["order_id"][:8]
        rows.append([bot.button(bot.localized(language, f"إكمال شراء الطلب #{order}", f"Continue order #{order}"),
                                callback_data=PREFIX + "open:" + token)])
    try:
        bot.send_menu(cid, text, rows)
    except bot.TelegramError:
        return
    with bot.db() as connection:
        connection.execute("UPDATE checkout_topup_alerts SET sent=1 WHERE receipt_id=?", (row["receipt_id"],))


def delivery_tick(bot):
    send_topup_alert(bot)
    status, result = request(bot, "pending")
    if status != 200:
        return
    for order in result.get("jobs", []):
        if not order["admin_notified"]:
            outcome = "تم التسليم" if fulfill(bot, order) else "التسليم قيد المحاولة"
            title = order["name"][0]
            try:
                bot.send_menu(bot.ADMIN_ID, f"طلب مدفوع #{order['id']}\n{title}\n"
                              f"العميل: {order['telegram_id']}\nالمبلغ: {bot.usd_amount(order['unit_cents'])}\n{outcome}", [])
            except bot.TelegramError:
                continue
            request(bot, "admin_notified", int(order["telegram_id"]), id=order["id"])
        else:
            fulfill(bot, order)


def delivery_loop(bot):
    while True:
        try:
            delivery_tick(bot)
        except Exception as error:
            print("Wallet delivery retry:", type(error).__name__, flush=True)
        time.sleep(15)
