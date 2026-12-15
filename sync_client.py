"""Client for the central SOQID balance and order service."""
import json
import os
import uuid
import urllib.error
import urllib.request
from decimal import Decimal, ROUND_HALF_UP


SOURCE = "sau2030_bot"
TIMEOUT_SECONDS = 5
LOCAL_ORDER_STATUS = {
    "review": "pending",
    "rejected": "cancelled",
    "pending": "pending",
    "paid": "paid",
    "delivered": "delivered",
    "completed": "completed",
    "cancelled": "cancelled",
    "refunded": "refunded",
    "failed": "failed",
}


class SyncError(Exception):
    def __init__(self, code="sync_failed", status=None):
        super().__init__(code)
        self.code = code
        self.status = status


class SyncClient:
    def __init__(self, enabled=None, secret=None, base_url=None, opener=None):
        if enabled is None:
            enabled = os.environ.get("SOQID_SYNC_ENABLED") == "1"
        self.secret = os.environ.get("SOQID_SYNC_SECRET", "") if secret is None else secret
        self.base_url = (base_url or os.environ.get("SOQID_SYNC_BASE_URL") or "https://soqid.app").rstrip("/")
        self.enabled = bool(enabled and len(self.secret) >= 32)
        self.opener = opener or urllib.request.urlopen

    def _post(self, payload):
        if not self.enabled:
            raise SyncError("disabled")
        request = urllib.request.Request(
            self.base_url + "/api/public/sync",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-soqid-sync-secret": self.secret,
            },
            method="POST",
        )
        try:
            with self.opener(request, timeout=TIMEOUT_SECONDS) as response:
                status = response.status
                body = response.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = exc.read()
        except Exception as exc:
            raise SyncError("network_error") from exc

        try:
            result = json.loads(body.decode("utf-8"))
        except (AttributeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SyncError("invalid_response", status) from exc
        if not isinstance(result, dict):
            raise SyncError("invalid_response", status)
        if status == 409 and (
            result.get("error") == "insufficient_balance"
            or result.get("code") == "insufficient_balance"
        ):
            raise SyncError("insufficient_balance", status)
        if status < 200 or status >= 300 or result.get("ok") is not True:
            raise SyncError("request_rejected", status)
        return result

    def get_state(self, tg_user_id, limit=None):
        payload = {"action": "get_state", "tg_user_id": int(tg_user_id)}
        if limit is not None:
            payload["limit"] = int(limit)
        return self._post(payload)

    def apply_wallet(self, tg_user_id, delta, kind, idempotency_key, reference=None,
                     username=None, first_name=None):
        payload = {
            "action": "apply_wallet",
            "tg_user_id": int(tg_user_id),
            "delta": float(Decimal(str(delta)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "kind": "admin_adjust" if str(kind) in {"transfer", "wallet_transfer_debit", "wallet_transfer_credit"} else str(kind),
            "source": SOURCE,
            "idempotency_key": str(idempotency_key),
        }
        if reference is not None:
            payload["reference"] = f"wallet_transfer:{reference}" if str(kind) in {"transfer", "wallet_transfer_debit", "wallet_transfer_credit"} else str(reference)
        if username:
            payload["username"] = str(username)
        if first_name:
            payload["first_name"] = str(first_name)
        return self._post(payload)

    def upsert_order(self, tg_user_id, external_id, product_name, quantity,
                     total_amount, status):
        mapped = LOCAL_ORDER_STATUS.get(str(status), "pending")
        return self._post({
            "action": "upsert_order",
            "tg_user_id": int(tg_user_id),
            "source": SOURCE,
            "external_id": str(external_id),
            "product_name": str(product_name),
            "quantity": max(1, int(quantity)),
            "total_amount": float(Decimal(str(total_amount)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "status": mapped,
        })


def configured():
    return SyncClient().enabled


def _log_failure(action, exc):
    code = getattr(exc, "code", "")
    suffix = " (" + code + ")" if code else ""
    print("SOQID sync " + action + " failed: " + type(exc).__name__ + suffix, flush=True)


def _usd_to_local(store, balance_usd):
    return (Decimal(str(balance_usd)) * store.RATE).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP)


def _mirror_balance(store, cid, balance_usd):
    balance_local = _usd_to_local(store, balance_usd)
    with store.db() as conn:
        conn.execute("INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)",
                     (int(cid), "0"))
        conn.execute("UPDATE wallets SET balance_sar=? WHERE cid=?",
                     (str(balance_local), int(cid)))
    return balance_local


def _apply_wallet(store, cid, delta_usd, kind, idempotency_key, reference=None):
    result = SyncClient().apply_wallet(
        cid, delta_usd, kind, idempotency_key, reference=reference)
    result["balance_local"] = str(_mirror_balance(store, cid, result["balance"]))
    return result


def _sync_order(store, order_id):
    if not configured():
        return
    try:
        with store.db() as conn:
            row = conn.execute(
                "SELECT cid,pid,usd,sar,status FROM orders WHERE id=?", (str(order_id),)
            ).fetchone()
            if not row:
                return
            qty_row = conn.execute(
                "SELECT qty FROM quantity_snapshots WHERE kind='order' AND key=?",
                (str(order_id),),
            ).fetchone()
        cid, pid, usd, sar, status = row
        amount_usd = usd if usd not in (None, "") else Decimal(str(sar or "0")) / store.RATE
        product_name = store.name(pid, cid)
        SyncClient().upsert_order(
            cid, order_id, product_name, qty_row[0] if qty_row else 1,
            amount_usd, status,
        )
    except Exception as exc:
        _log_failure("upsert_order", exc)


def _local_order_rows(store, cid):
    with store.db() as conn:
        rows = conn.execute(
            "SELECT id,pid,method,usd,sar,status,created_at FROM orders "
            "WHERE cid=? ORDER BY rowid DESC LIMIT 100",
            (int(cid),),
        ).fetchall()
    return rows


def merge_orders(store, cid, local_rows, remote_rows, limit=15):
    merged = {}
    for row in local_rows:
        oid, pid, method, usd, sar, status, created = row
        merged[(SOURCE, str(oid))] = {
            "id": str(oid),
            "source": SOURCE,
            "external_id": str(oid),
            "product_name": store.name(pid, cid),
            "status": str(status),
            "created_at": str(created or ""),
        }
    for order in remote_rows or []:
        if not isinstance(order, dict):
            continue
        source = str(order.get("source") or "")
        external_id = str(order.get("external_id") or order.get("id") or "")
        if not source or not external_id:
            continue
        key = (source, external_id)
        merged[key] = {
            "id": external_id if source == SOURCE else str(order.get("id") or external_id),
            "source": source,
            "external_id": external_id,
            "product_name": str(order.get("product_name") or ""),
            "status": str(order.get("status") or "pending"),
            "created_at": str(order.get("created_at") or order.get("updated_at") or ""),
        }
    return sorted(
        merged.values(),
        key=lambda order: (order["created_at"], order["source"], order["external_id"]),
        reverse=True,
    )[:limit]


def _show_orders(store, api, cid):
    local_rows = _local_order_rows(store, cid)
    remote_rows = []
    try:
        remote_rows = SyncClient().get_state(cid, limit=100).get("orders", [])
    except Exception as exc:
        _log_failure("get_state_orders", exc)
    orders = merge_orders(store, cid, local_rows, remote_rows)
    if not orders:
        message = store.tr(cid, "ليس لديك طلبات حتى الآن.", "You have no orders yet.")
    else:
        labels_ar = {
            "paid": "مكتمل", "review": "قيد المراجعة", "rejected": "مرفوض",
            "pending": "قيد الانتظار", "delivered": "تم التسليم",
            "completed": "مكتمل", "cancelled": "ملغي",
            "refunded": "مسترد", "failed": "فشل",
        }
        labels_en = {
            "paid": "Completed", "review": "Under review", "rejected": "Rejected",
            "pending": "Pending", "delivered": "Delivered",
            "completed": "Completed", "cancelled": "Cancelled",
            "refunded": "Refunded", "failed": "Failed",
        }
        labels = labels_ar if store.prefs(cid)[0] == "ar" else labels_en
        lines = [store.tr(cid, "<b>طلباتي الأخيرة</b>", "<b>My recent orders</b>")]
        for order in orders:
            lines.append(
                f'\n<b>{store.esc(order["product_name"])}</b>\n'
                f'#{store.esc(order["id"])} | '
                f'{store.esc(labels.get(order["status"], order["status"]))}\n'
                f'{store.esc(order["created_at"])}'
            )
        message = "\n".join(lines)
    store.send(api, cid, message, store.kb([
        [store.btn(store.tr(cid, "رجوع", "Back"), "home")]
    ]))


def _sync_transfer(store, api, cid, recipient, amount_sar):
    try:
        recipient = int(recipient)
        amount = Decimal(str(amount_sar)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return store.wallet(api, cid)
    if recipient == int(cid) or amount <= 0:
        return store.wallet(api, cid)
    with store.db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS wallet_transfer_sync (
            sender INTEGER PRIMARY KEY, transfer_id TEXT NOT NULL UNIQUE,
            recipient INTEGER NOT NULL, amount_sar TEXT NOT NULL)""")
        conn.execute("BEGIN IMMEDIATE")
        pending = conn.execute(
            "SELECT transfer_id,recipient,amount_sar FROM wallet_transfer_sync WHERE sender=?",
            (int(cid),),
        ).fetchone()
        if pending:
            transfer_id, recipient, amount_text = pending
            amount = Decimal(amount_text)
        else:
            transfer_id = uuid.uuid4().hex[:16]
            conn.execute(
                "INSERT INTO wallet_transfer_sync VALUES (?,?,?,?)",
                (int(cid), transfer_id, recipient, str(amount)),
            )
    amount_usd = (amount / store.RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sender_result = None
    try:
        sender_result = store.sync_apply_wallet(
            cid, -amount_usd, "wallet_transfer_debit",
            "transfer:sau2030_bot:" + transfer_id + ":debit", transfer_id)
        recipient_result = store.sync_apply_wallet(
            recipient, amount_usd, "wallet_transfer_credit",
            "transfer:sau2030_bot:" + transfer_id + ":credit", transfer_id)
    except Exception as exc:
        _log_failure("wallet_transfer", exc)
        if getattr(exc, "code", "") == "insufficient_balance":
            if sender_result is None:
                with store.db() as conn:
                    conn.execute(
                        "DELETE FROM wallet_transfer_sync WHERE sender=?",
                        (int(cid),),
                    )
            return store.send(api, cid, store.tr(
                cid, "رصيدك غير كافٍ لإتمام التحويل.", "Your balance is insufficient for this transfer."
            ), store.kb([[store.btn(store.tr(cid, "رجوع", "Back"), "wallet", style="primary")]]))
        return store.send(api, cid, store.tr(
            cid,
            "تعذر مزامنة التحويل. أعد المحاولة لإكماله.",
            "Could not sync the transfer. Retry to complete it."
        ))
    with store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)",
                     (int(cid), "0"))
        conn.execute("INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)",
                     (recipient, "0"))
        conn.execute("UPDATE wallets SET balance_sar=? WHERE cid=?",
                     (sender_result["balance_local"], int(cid)))
        conn.execute("UPDATE wallets SET balance_sar=? WHERE cid=?",
                     (recipient_result["balance_local"], recipient))
        conn.execute("INSERT OR IGNORE INTO wallet_transfers VALUES (?,?,?,?,?)",
                     (transfer_id, int(cid), recipient, str(amount), store.now_saudi()))
        conn.execute("DELETE FROM wallet_transfer_sync WHERE sender=?", (int(cid),))
        conn.execute("DELETE FROM wallet_transfer_state WHERE cid=?", (int(cid),))
    usd = amount_usd
    store.send(api, cid, store.tr(
        cid, "تم تحويل الرصيد بنجاح.", "Balance transferred successfully."
    ) + f"\n<b>{amount:.2f} SAR / {usd:.2f} USD</b>", store.kb([
        [store.btn(store.tr(cid, "الرجوع للمحفظة", "Back to Wallet"), "wallet", style="primary")]
    ]))
    try:
        store.send(api, recipient, store.tr(
            recipient,
            "تمت إضافة رصيد إلى محفظتك من مستخدم آخر.",
            "Balance was added to your wallet by another user."
        ) + f"\n<b>{amount:.2f} SAR / {usd:.2f} USD</b>", store.menu(recipient))
    except Exception:
        pass


def _sync_crypto_topup(store, api, cid, topup_id):
    with store.db() as conn:
        row = conn.execute(
            "SELECT amount_sar,external_id,status FROM wallet_topups WHERE id=? AND cid=?",
            (topup_id, cid),
        ).fetchone()
    if not row:
        return store.wallet(api, cid)
    if row[2] == "credited":
        return store.wallet(api, cid)
    if row[2] != "pending":
        return store.wallet(api, cid)
    if not store.crypto_paid(row[1]):
        store.send(api, cid, store.tr(
            cid, "لم يصل الدفع بعد. أكمل الفاتورة ثم أعد التحقق.",
            "Payment has not arrived yet. Complete the invoice and check again."
        ), store.kb([
            [store.btn(store.tr(cid, "🔄 تحقق مرة أخرى", "🔄 Check again"), "checktopup:" + topup_id)],
            store.nav(cid, "wallet"),
        ]))
        return
    delta = (Decimal(row[0]) / store.RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    try:
        store.sync_apply_wallet(
            cid, delta, "topup", "topup:sau2030_bot:" + str(topup_id), str(topup_id))
    except Exception as exc:
        _log_failure("topup", exc)
        return store.send(api, cid, store.tr(
            cid, "تعذر مزامنة الشحن الآن. لم يُضف الرصيد؛ حاول التحقق مرة أخرى.",
            "Could not sync the top-up. No balance was added; please check again."
        ))
    with store.db() as conn:
        conn.execute(
            'UPDATE wallet_topups SET status="credited" WHERE id=? AND status="pending"',
            (topup_id,),
        )
    store.send(api, cid, store.tr(
        cid, "✅ تم شحن المحفظة بنجاح.", "✅ Wallet topped up successfully."
    ))
    store.wallet(api, cid)


def _sync_review_topup(store, api, actor, topup_id):
    if actor != store.G["ADMIN_ID"]:
        return
    with store.db() as conn:
        row = conn.execute(
            "SELECT cid,amount_sar,status FROM wallet_topups WHERE id=?",
            (topup_id,),
        ).fetchone()
    if not row or row[2] != "review":
        return store.send(api, actor, "تمت معالجة طلب الشحن مسبقًا.")
    cid, amount_sar, _ = row
    delta = (Decimal(amount_sar) / store.RATE).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP)
    try:
        result = store.sync_apply_wallet(
            cid, delta, "topup", "topup:sau2030_bot:" + str(topup_id), str(topup_id))
    except Exception as exc:
        _log_failure("topup_approval", exc)
        return store.send(api, actor, "تعذر مزامنة الشحن؛ بقي الطلب بانتظار إعادة المحاولة.")
    with store.db() as conn:
        changed = conn.execute(
            'UPDATE wallet_topups SET status="credited" WHERE id=? AND status="review"',
            (topup_id,),
        ).rowcount
        if changed:
            conn.execute("INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)",
                         (cid, "0"))
            conn.execute("UPDATE wallets SET balance_sar=? WHERE cid=?",
                         (result["balance_local"], cid))
    if not changed:
        return
    balance = Decimal(result["balance_local"])
    store.send(api, cid, f"✅ تم اعتماد شحن المحفظة بمبلغ {store.esc(amount_sar)} SAR.\n"
               f"الرصيد الحالي: {balance:.2f} SAR", store.menu(cid))
    store.send(api, actor, f"✅ تم شحن محفظة العميل <code>{cid}</code> "
               f"بمبلغ {store.esc(amount_sar)} SAR.")


def install(store, namespace):
    original_balance = store.wallet_balance

    def wallet_balance(cid):
        if not configured():
            return original_balance(cid)
        try:
            state = SyncClient().get_state(cid)
            if state.get("currency") != "USD":
                raise SyncError("unsupported_currency")
            return _mirror_balance(store, cid, state["balance"])
        except Exception as exc:
            _log_failure("get_state_balance", exc)
            return original_balance(cid)

    store.wallet_balance = wallet_balance
    store.sync_enabled = configured
    store.sync_apply_wallet = lambda cid, delta_usd, kind, key, reference=None: _apply_wallet(
        store, cid, delta_usd, kind, key, reference)
    store.sync_order = lambda order_id: _sync_order(store, order_id)

    original_transfer = store.wallet_transfer_confirm

    def wallet_transfer_confirm(api, cid, recipient, amount_sar):
        if configured():
            return _sync_transfer(store, api, cid, recipient, amount_sar)
        return original_transfer(api, cid, recipient, amount_sar)

    store.wallet_transfer_confirm = wallet_transfer_confirm

    original_crypto_topup = store.check_wallet_crypto

    def check_wallet_crypto(api, cid, topup_id):
        if configured():
            return _sync_crypto_topup(store, api, cid, topup_id)
        return original_crypto_topup(api, cid, topup_id)

    store.check_wallet_crypto = check_wallet_crypto

    original_review_topup = store.review_topup

    def review_topup(api, actor, topup_id, approve):
        if configured() and approve:
            return _sync_review_topup(store, api, actor, topup_id)
        return original_review_topup(api, actor, topup_id, approve)

    store.review_topup = review_topup

    original_add_order = store.add_order

    def add_order(*args, **kwargs):
        order_id = original_add_order(*args, **kwargs)
        _sync_order(store, order_id)
        return order_id

    store.add_order = add_order

    original_action = namespace.get("action")
    if original_action:
        def action(api, cid, value):
            if value == "myorders" and configured():
                return _show_orders(store, api, cid)
            return original_action(api, cid, value)
        namespace["action"] = namespace["handle_action"] = action

    original_delivery = namespace.get("handle_admin_delivery")
    if original_delivery:
        def handle_admin_delivery(api, message):
            pending = namespace.get("PENDING_ADMIN_DELIVERY", {}).get(store.G.get("ADMIN_ID"), {})
            order_id = pending.get("order_id")
            result = original_delivery(api, message)
            if order_id:
                _sync_order(store, order_id)
            return result
        namespace["handle_admin_delivery"] = handle_admin_delivery
