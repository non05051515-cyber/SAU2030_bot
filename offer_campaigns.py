"""Durable, explicitly opted-in offer campaigns for the native admin panel."""
import threading
import time
from datetime import datetime

LOCK = threading.RLock()
STATES = {"draft": "مسودة", "scheduled": "مجدولة", "running": "جارٍ الإرسال",
          "stopped": "متوقفة", "finished": "مكتملة"}


def setup(connection):
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS offer_consent (
            cid INTEGER PRIMARY KEY, allowed INTEGER NOT NULL, updated_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS offer_campaigns (
            id INTEGER PRIMARY KEY, body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'draft',
            scheduled_at INTEGER, queued INTEGER NOT NULL DEFAULT 0, created_by INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS offer_prompts (
            cid INTEGER NOT NULL, message_id INTEGER NOT NULL, campaign_id INTEGER,
            kind TEXT NOT NULL, PRIMARY KEY(cid,message_id)
        );
        CREATE TABLE IF NOT EXISTS offer_deliveries (
            campaign_id INTEGER NOT NULL, cid INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            retry_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(campaign_id,cid)
        );
    """)
    # An interrupted HTTP upload may already have reached Telegram. Do not resend it.
    connection.execute("UPDATE offer_deliveries SET status='uncertain' WHERE status='sending'")


def consent(api, cid, allowed):
    with LOCK, api.db() as connection:
        connection.execute("INSERT INTO offer_consent VALUES (?,?,?) ON CONFLICT(cid) DO UPDATE "
                           "SET allowed=excluded.allowed,updated_at=excluded.updated_at",
                           (cid, int(allowed), int(time.time())))


def consent_menu(api, cid):
    language, _ = api.preference(cid)
    api.send_menu(cid, api.localized(language,
        "هل توافق على استقبال إعلانات العروض وأكواد الخصم من Ai Digital؟ يمكنك الإلغاء في أي وقت.",
        "Would you like to receive Ai Digital offers and discount codes? You can unsubscribe at any time."), [
        [api.button(api.localized(language, "أوافق على استقبال العروض", "Subscribe to offers"), callback_data="offers:optin")],
        [api.button(api.localized(language, "إلغاء الاشتراك بالعروض", "Unsubscribe from offers"), callback_data="offers:optout")],
    ])


def public_callback(api, callback, cid):
    value = callback.get("data")
    if value not in ("offers:optin", "offers:optout"):
        return
    consent(api, cid, value == "offers:optin")
    api.telegram("answerCallbackQuery", callback_query_id=callback["id"])
    language, _ = api.preference(cid)
    text = (api.localized(language, "تم الاشتراك بالعروض. للإلغاء أرسل /offers.",
                          "Subscribed to offers. Send /offers to unsubscribe.") if value == "offers:optin" else
            api.localized(language, "تم إلغاء الاشتراك بالعروض.", "Unsubscribed from offers."))
    api.send_menu(cid, text, [])


def panel(api, cid, campaign_id=None):
    if cid not in api.admin_ids():
        return
    with api.db() as connection:
        count = connection.execute("SELECT count(*) FROM offer_consent WHERE allowed=1").fetchone()[0]
        if campaign_id is None:
            campaigns = connection.execute("SELECT * FROM offer_campaigns ORDER BY id DESC LIMIT 20").fetchall()
            rows = [[api.button("إنشاء إعلان / كود خصم", callback_data="owner:offers:new")]]
            rows += [[api.button(f"#{c['id']} · {STATES[c['state']]} · {c['body'][:35]}",
                                 callback_data=f"owner:offers:view:{c['id']}")] for c in campaigns]
            rows.append([api.button("لوحة التحكم", callback_data="admin")])
            return api.send_menu(cid, f"إعلانات العروض\nالموافقون على العروض: {count}\n"
                                 "الاشتراك الصريح عبر /offers. المواعيد بتوقيت الرياض.\nآخر 20 حملة:", rows)
        campaign = connection.execute("SELECT * FROM offer_campaigns WHERE id=?", (campaign_id,)).fetchone()
        counts = dict(connection.execute("SELECT status,count(*) FROM offer_deliveries WHERE campaign_id=? "
                                         "GROUP BY status", (campaign_id,)))
    if not campaign:
        return panel(api, cid)
    when = datetime.fromtimestamp(campaign['scheduled_at'], api.RIYADH_TIME).strftime("%Y-%m-%d %H:%M") if campaign['scheduled_at'] else "غير محدد"
    rows = [[api.button("تعديل الإعلان", callback_data=f"owner:offers:edit:{campaign_id}"),
             api.button("تحديد / تعديل الموعد", callback_data=f"owner:offers:schedule:{campaign_id}")],
            [api.button("إيقاف الحملة", callback_data=f"owner:offers:stop:{campaign_id}", style="danger")],
            [api.button("العروض", callback_data="owner:offers")]]
    api.send_menu(cid, f"الحملة #{campaign_id} · {STATES[campaign['state']]}\nالموعد (الرياض): {when}\n"
                  f"أُرسل: {counts.get('sent', 0)} · معلّق: {counts.get('pending', 0)} · "
                  f"متجاوز: {counts.get('skipped', 0)} · تعذّر: {counts.get('unavailable', 0)} · "
                  f"غير مؤكّد: {counts.get('uncertain', 0)}\n\n{campaign['body']}\n\n"
                  "التعديل يؤثر على الرسائل التي لم تُرسل بعد. الإيقاف لا يسحب الرسائل المرسلة. "
                  "الحالات غير المؤكدة لا يعاد إرسالها تلقائيًا لتجنب التكرار.", rows)


def action(api, cid, args):
    if cid not in api.admin_ids():
        return
    if not args:
        return panel(api, cid)
    operation = args[0]
    campaign_id = int(args[1]) if len(args) == 2 and args[1].isdigit() else None
    if operation == "view":
        return panel(api, cid, campaign_id)
    if operation not in ("new", "edit", "schedule", "stop"):
        return
    if operation != "new":
        with api.db() as connection:
            if not connection.execute("SELECT 1 FROM offer_campaigns WHERE id=?", (campaign_id,)).fetchone():
                return panel(api, cid)
    if operation == "stop":
        with LOCK, api.db() as connection:
            connection.execute("UPDATE offer_campaigns SET state='stopped' WHERE id=?", (campaign_id,))
            connection.execute("DELETE FROM offer_prompts WHERE campaign_id=?", (campaign_id,))
        return panel(api, cid, campaign_id)
    if operation == "schedule":
        with LOCK, api.db() as connection:
            connection.execute("UPDATE offer_campaigns SET state='stopped' WHERE id=?", (campaign_id,))
        text = "أرسل موعدًا مستقبليًا بتوقيت الرياض بصيغة 2026-12-05 18:30، أو أرسل الآن للإرسال فورًا للموافقين فقط. /cancel للإلغاء."
    else:
        text = "أرسل نص الإعلان أو كود الخصم (حتى 3500 حرف). لن يُرسل حتى تحدد الموعد. /cancel للإلغاء."
        if operation == "edit":
            # Pause pending deliveries while the administrator composes an edit.
            with LOCK, api.db() as connection:
                connection.execute("UPDATE offer_campaigns SET state='stopped' WHERE id=?", (campaign_id,))
            text += " تم إيقاف الحملة مؤقتًا؛ بعد التعديل حدد الموعد لاستئناف المتبقي."
    prompt = api.telegram("sendMessage", chat_id=cid, text=text, reply_markup={"force_reply": True})
    if isinstance(prompt, dict) and isinstance(prompt.get("message_id"), int):
        with api.db() as connection:
            connection.execute("INSERT OR REPLACE INTO offer_prompts VALUES (?,?,?,?)",
                               (cid, prompt['message_id'], campaign_id, operation))


def reply(api, cid, message, text):
    if cid not in api.admin_ids():
        return False
    if text == "/cancel" and not message.get('reply_to_message'):
        with api.db() as connection:
            deleted = connection.execute("DELETE FROM offer_prompts WHERE cid=?", (cid,)).rowcount
        if deleted:
            panel(api, cid)
            return True
        return False
    with api.db() as connection:
        prompt = connection.execute("SELECT * FROM offer_prompts WHERE cid=? AND message_id=?",
                                    (cid, message.get('reply_to_message', {}).get('message_id'))).fetchone()
    if not prompt:
        return False
    campaign_id = prompt['campaign_id']
    if text != "/cancel":
        if prompt['kind'] == "schedule":
            try:
                when = int(time.time()) if text in ("الآن", "now") else int(datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=api.RIYADH_TIME).timestamp())
                if when < int(time.time()) - 1:
                    raise ValueError()
            except (ValueError, OverflowError):
                api.send_menu(cid, "موعد غير صحيح أو مضى. أعد الرد على نفس الرسالة بصيغة YYYY-MM-DD HH:MM بتوقيت الرياض.", [])
                return True
            with LOCK, api.db() as connection:
                connection.execute("UPDATE offer_campaigns SET state='scheduled',scheduled_at=? WHERE id=?", (when, campaign_id))
        else:
            if not text or len(text) > 3500 or message.get('photo'):
                api.send_menu(cid, "أرسل نصًا من 1 إلى 3500 حرف، ردًا على نفس الرسالة.", [])
                return True
            with LOCK, api.db() as connection:
                if campaign_id is None:
                    campaign_id = connection.execute("INSERT INTO offer_campaigns(body,created_by) VALUES (?,?)", (text, cid)).lastrowid
                else:
                    connection.execute("UPDATE offer_campaigns SET body=?,state='stopped' WHERE id=?", (text, campaign_id))
    with api.db() as connection:
        connection.execute("DELETE FROM offer_prompts WHERE cid=? AND message_id=?", (cid, prompt['message_id']))
    panel(api, cid, campaign_id)
    return True


def deliver(api):
    # Serialize stop/edit/opt-out with dispatch so their confirmations take effect
    # before any subsequent upload. Persist each recipient before contacting Telegram.
    with LOCK:
        now = int(time.time())
        with api.db() as connection:
            due = connection.execute("SELECT * FROM offer_campaigns WHERE state='scheduled' AND scheduled_at<=? ORDER BY scheduled_at,id LIMIT 1", (now,)).fetchone()
            if due:
                if not due['queued']:
                    connection.execute("INSERT OR IGNORE INTO offer_deliveries(campaign_id,cid) SELECT ?,cid FROM offer_consent WHERE allowed=1", (due['id'],))
                connection.execute("UPDATE offer_campaigns SET state='running',queued=1 WHERE id=?", (due['id'],))
            row = connection.execute("SELECT d.*,c.body FROM offer_deliveries d JOIN offer_campaigns c ON c.id=d.campaign_id "
                                     "WHERE c.state='running' AND d.status='pending' AND d.retry_at<=? ORDER BY c.scheduled_at,c.id,d.cid LIMIT 1", (now,)).fetchone()
            if row:
                allowed = connection.execute("SELECT allowed FROM offer_consent WHERE cid=?", (row['cid'],)).fetchone()
                connection.execute("UPDATE offer_deliveries SET status=? WHERE campaign_id=? AND cid=?",
                                   ('sending' if allowed and allowed[0] else 'skipped', row['campaign_id'], row['cid']))
        if row and allowed and allowed[0]:
            status, retry = "sent", 0
            language, _ = api.preference(row['cid'])
            try:
                api.telegram("sendMessage", chat_id=row['cid'], text=row['body'], reply_markup={"inline_keyboard": [[
                    api.button(api.localized(language, "إلغاء الاشتراك بالعروض", "Unsubscribe from offers"), callback_data="offers:optout")]]})
            except api.TelegramError as error:
                if error.code == 429:
                    status, retry = 'pending', now + max(15, error.retry_after)
                elif error.code in (400, 403):
                    status = 'unavailable'
                    if error.code == 403:
                        consent(api, row['cid'], False)
                else:
                    status = 'uncertain'
            with api.db() as connection:
                connection.execute("UPDATE offer_deliveries SET status=?,retry_at=? WHERE campaign_id=? AND cid=?",
                                   (status, retry, row['campaign_id'], row['cid']))
        with api.db() as connection:
            connection.execute("UPDATE offer_campaigns SET state='finished' WHERE state='running' AND NOT EXISTS "
                               "(SELECT 1 FROM offer_deliveries d WHERE d.campaign_id=offer_campaigns.id AND d.status IN ('pending','sending'))")
        return bool(due or row)
