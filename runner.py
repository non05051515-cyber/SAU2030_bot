"""Railway entry point for the bot, mini app, and notification mode."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qsl, urlsplit
import hashlib
import hmac
import json
import os
import group_notifications
import time


MINI_APP_FILES = {
    "/miniapp": "index.html",
    "/miniapp/": "index.html",
    "/miniapp/index.html": "index.html",
    "/miniapp/style.css": "style.css",
    "/miniapp/app.js": "app.js",
}
SAFE_ACTIONS = {
    "home", "products", "merchant:shop", "merchant:bestsellers",
    "merchant:faq", "wallet", "wallet:topup", "myorders", "support",
    "settings:lang",
}


def _verify_init_data(raw):
    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token or not raw or len(raw) > 12000:
        return None
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
        if len(pairs) != len({key for key, _ in pairs}):
            return None
        values = dict(pairs)
        received_hash = values.pop("hash", "")
        if not received_hash:
            return None
        check_string = "\n".join(
            key + "=" + values[key] for key in sorted(values)
        )
        secret = hmac.new(
            b"WebAppData", token.encode("utf-8"), hashlib.sha256
        ).digest()
        expected = hmac.new(
            secret, check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, received_hash):
            return None
        auth_date = int(values.get("auth_date", "0"))
        now = int(time.time())
        if auth_date <= 0 or auth_date > now + 60 or now - auth_date > 86400:
            return None
        user = json.loads(values.get("user", "{}"))
        user_id = int(user.get("id", 0))
        return user if user_id > 0 else None
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _catalog_groups(bot, merchant_catalog):
    groups = {
        category: list(products)
        for category, products in merchant_catalog.catalog().items()
    }
    with bot.storefront.db() as db:
        categories = db.execute(
            "SELECT cid FROM admin_categories ORDER BY rowid"
        ).fetchall()
        products = db.execute(
            "SELECT pid,category_id FROM admin_products "
            "WHERE category_id IS NOT NULL ORDER BY rowid"
        ).fetchall()
        direct_products = db.execute(
            "SELECT pid FROM admin_products WHERE category_id IS NULL ORDER BY rowid"
        ).fetchall()
    for (category,) in categories:
        groups.setdefault(str(category), [])
    for pid, category in products:
        if bot.storefront.product_visible(pid):
            bucket = groups.setdefault(str(category), [])
            if pid not in bucket:
                bucket.append(pid)
    for (pid,) in direct_products:
        if bot.storefront.product_visible(pid):
            bucket = groups.setdefault("direct", [])
            if pid not in bucket:
                bucket.append(pid)
    return groups


# The mini catalogue has stable IDs even when its display names are edited.
MINI_STOCK_IDS = {
    "1776523856": "mini_desc:f86c9306248a290b0edf",
    "1778782368": "mini_desc:fdcca28f677a788c4845",
    "1779823593": "mini_desc:cc4de96b235b4a536324",
    "1781203340": "mini_desc:0a174d9e9bc906360d71",
    "1782403686": "mini_desc:f7903cca5c3ae53c3b53",
    "1786566898": "mini_desc:25c147297b83431913eb",
    "1786907485": "mini_desc:ea7a8a6a9835cb2eeb7f",
    "1788550130": "mini_desc:420a57154f8604a2fbfc",
    "1792925427": "mini_desc:d15d310ca8e1e061e106",
    "1794529853": "mini_desc:b3a6993594fa1488f9fa",
    "1794530392": "mini_desc:20686097dcb9a9d88fb0",
    "1794581885": "mini_desc:c13a3fdb14ec44c79fd4",
    "1794680547": "mini_desc:81e1913ac58ad530a9ca",
    "1795122250": "mini_desc:dc4df90143e91c549838",
    "1795122828": "mini_desc:a4aadaf246d88bcbd61c",
    "1795123283": "mini_desc:f1bc123740b2ce2c00c6",
    "1795123819": "mini_desc:8c5bb169decb0bb4e255",
    "1795427773": "mini_desc:359d05d065c4359e54ff",
    "1795428404": "mini_desc:b98d1a2224f2d0fc57ba",
    "1795428611": "mini_desc:3c0a8de7ca38f2c25dae",
    "1795526001": "mini_desc:fa59a993760e538fe88d",
    "1796828612": "mini_desc:592d8d381ec47fe4ab34",
    "ext_6b09a95081acd51fea1fd5c5": "mini_desc:1f73524fe36b7c05a058",
    "ext_6b170e2dbe9e5c666c8e639b": "mini_desc:59acf86df61b00b5b1a5",
    "ext_6b0980814dc57b73dee1f18f": "mini_desc:9750346bcaafe720efa3",
    "ext_6b0980814dc57b73dee1f191": "mini_desc:055688ab5913c447490b",
    "ext_6b0980804dc57b73dee1f18d": "mini_desc:9f30e819be168e019e7d",
    "ext_6b148a44e35d097f9382abd6": "mini_desc:636f2bc94a52f07ae18e",
    "ext_6b148a3fe35d097f9382abc6": "mini_desc:b6a786fee49ada420009",
    "ext_6b148a43e35d097f9382abd4": "mini_desc:f02d8930d4e65dafc20b",
    "ext_6b148a3ce35d097f9382abba": "mini_desc:1286b5006a223afbfa89",
    "ext_6b1985a880fde51460d5fd0e": "mini_desc:8f653f712fe5b742b26e",
    "ext_6b148a42e35d097f9382abd0": "mini_desc:f0773054332d2bca308e",
    "ext_6a93247bf146c00311eb7a42": "mini_desc:d8817d0f3554d0a0600e",
    "ext_6a93247df146c00311eb7a4a": "mini_desc:ec4a35036b0a9ed852d6",
    "ext_6b14985b327db64bbc80bea5": "mini_desc:7f3f3f18c0728128fe47",
    "ext_6a93247df146c00311eb7a48": "mini_desc:462ec96339ac4a5b87aa",
    "ext_6a99c6b47a785f13e3b92515": "mini_desc:c2d53818c713a42e6e75",
    "ext_6b148a3ce35d097f9382abbc": "mini_desc:6d4e3c91f5f5401029c7",
    "ext_6a932481f146c00311eb7a5a": "mini_desc:15c552bd55e8a3ecbe14",
    "ext_6a952fdeca3215cb7a88c19e": "mini_desc:5eed76fe9ea94cb77272",
    "ext_6b148a3ce35d097f9382abbe": "mini_desc:48d144e1009000897ac8",
    "ext_6b148a42e35d097f9382abce": "mini_desc:5027a8f8049a4000158b",
    "ext_6b0980814dc57b73dee1f193": "mini_desc:9b541e50b53183d9c0c6",
    "ext_6b0980824dc57b73dee1f19b": "mini_desc:31306b9c6cb363932184",
    "ext_6a93247cf146c00311eb7a46": "mini_desc:cafd171a37164e6f023e",
    "ext_6b0980804dc57b73dee1f18b": "mini_desc:10118b9efd03343f4f70",
    "ext_6b148a41e35d097f9382abcc": "mini_desc:ef833f50ea48b454f6e3",
    "ext_6b148a3fe35d097f9382abc8": "mini_desc:cd5d791ef99a540d1976",
    "ext_6b148a40e35d097f9382abca": "mini_desc:f78b4f67c52dbb7c8ea6",
    "ext_6b148a3de35d097f9382abc0": "mini_desc:99bd741f5c780563b744",
    "ext_6a93247af146c00311eb7a3c": "mini_desc:3d2c258f6db28f2277f1",
    "ext_6b15e0b5fa173a2d272ef4ed": "mini_desc:986d37c8bca8dd6cac42",
    "man_b9cb849bb5e2": "mini_desc:63a312849a033d46fe1a",
    "man_c38da4ebb76a": "mini_desc:d995edf7d53aa1690911",
    "man_c0790892c99b": "mini_desc:c75a9f8e5265341d59ff",
    "man_03703f60289a": "mini_desc:4291108335963226557a"
}
MINI_CUSTOM_NAMES = {
    "man_4c76f151143a": "muse ai 1b tokens ready account",
    "man_c1866fe51c92": "youtube premium lite 3m",
}


def mini_stock(store):
    """Expose quantities only, never the delivery records or owner credentials."""
    import owner_stock
    mapping = MINI_STOCK_IDS.copy()
    with store.db() as db:
        owner_stock.prepare(db)
        names = {}
        for pid, label in db.execute("""SELECT pid, name FROM admin_products WHERE pid LIKE 'custom_%'
            UNION SELECT pid, value FROM product_text WHERE field='name' AND pid LIKE 'custom_%'"""):
            names.setdefault(" ".join((label or "").lower().split()), set()).add(pid)
        for key, label in MINI_CUSTOM_NAMES.items():
            matches = names.get(label, set())
            if len(matches) == 1:
                mapping[key] = next(iter(matches))
        hidden = {row[0] for row in db.execute("SELECT pid FROM product_visibility WHERE visible=0")}
        counts = {}
        for key, pid in mapping.items():
            enabled, qty, _ = owner_stock.state(db, pid)
            counts[key] = qty if enabled and pid not in hidden else 0
    return {"version": 1, "counts": counts}



class _HealthHandler(BaseHTTPRequestHandler):
    def _reply(self, status, body, content_type, cache="no-store"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._reply(status, json.dumps(payload, ensure_ascii=False),
                    "application/json; charset=utf-8")

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > 16000:
            raise ValueError("Invalid request size")
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _storefront(self):
        import bot
        if not bot._RUNTIME_INITIALIZED:
            bot._initialize_runtime()
        return bot

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/group-notice/status":
            try:
                return self._json(200, group_notifications.status())
            except Exception as exc:
                return self._json(502, {"ok": False, "error": str(exc)})
        if path == "/health":
            return self._reply(200, "ok\n", "text/plain; charset=utf-8")
        if path == "/api/mini-stock":
            try:
                return self._json(200, mini_stock(self._storefront().storefront))
            except Exception:
                return self._json(503, {"error":"stock_unavailable"})
        if path == "/api/catalog":
            try:
                bot = self._storefront()
                import merchant_catalog
                groups = _catalog_groups(bot, merchant_catalog)
                categories = []
                for category, product_ids in groups.items():
                    items = []
                    for pid in product_ids:
                        amount = bot.storefront.amount(pid, "SAR")
                        items.append({
                            "id": pid,
                            "name": bot.storefront.name(pid, 0),
                            "price_sar": str(amount) if amount is not None else None,
                            "stock": bot.storefront.product_stock(pid),
                            "available": bool(bot.storefront.can_order(pid)),
                        })
                    if category in merchant_catalog.CATEGORY_NAMES or category == "direct":
                        label = merchant_catalog.category_name(0, category)
                    else:
                        label = bot.storefront.name(category, 0)
                    categories.append({
                        "id": category,
                        "name": label,
                        "items": items,
                    })
                return self._json(200, {"categories": categories})
            except Exception:
                return self._json(503, {"error": "catalog_unavailable"})
        filename = MINI_APP_FILES.get(path)
        if filename:
            file_path = Path(__file__).parent / "miniapp" / filename
            try:
                body = file_path.read_bytes()
            except OSError:
                return self._reply(404, "Not found\n", "text/plain; charset=utf-8")
            content_type = {
                "index.html": "text/html; charset=utf-8",
                "style.css": "text/css; charset=utf-8",
                "app.js": "application/javascript; charset=utf-8",
            }[filename]
            return self._reply(200, body, content_type,
                               cache="no-cache" if filename == "index.html" else "public, max-age=300")
        return self._reply(404, "Not found\n", "text/plain; charset=utf-8")

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/group-notice":
            secret = (os.getenv("GROUP_NOTICE_SECRET") or os.getenv("SOQID_SYNC_SECRET") or os.getenv("SYNC_SECRET") or "").strip()
            given = (self.headers.get("x-sync-secret") or "").strip()
            if not secret or not hmac.compare_digest(given, secret):
                return self._json(401, {"ok": False, "error": "unauthorized"})
            try:
                event = self._body()
            except Exception:
                return self._json(400, {"ok": False, "error": "bad json"})
            result = group_notifications.handle_event(event if isinstance(event, dict) else {})
            return self._json(200 if result.get("ok") else 502, result)
        if path not in ("/api/profile", "/api/action"):
            return self._reply(404, "Not found\n", "text/plain; charset=utf-8")
        try:
            payload = self._body()
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return self._json(400, {"error": "invalid_request"})
        user = _verify_init_data(str(payload.get("init_data", "")))
        if not user:
            return self._json(401, {"error": "telegram_auth_required"})
        try:
            bot = self._storefront()
            cid = int(user["id"])
            approved = cid == bot.ADMIN_ID or bot.required_group.approved(cid)
            if path == "/api/profile":
                if not approved:
                    return self._json(200, {"approved": False})
                balance = bot.storefront.wallet_balance(cid)
                with bot.storefront.db() as db:
                    purchases = db.execute(
                        "SELECT COUNT(*) FROM orders WHERE cid=? AND status='paid'",
                        (cid,),
                    ).fetchone()[0]
                return self._json(200, {
                    "approved": True,
                    "balance_sar": f"{balance:.2f}",
                    "paid_orders": int(purchases),
                })
            if not approved:
                bot.required_group.prompt(bot.API((os.getenv("BOT_TOKEN") or "").strip()), cid)
                return self._json(403, {"error": "access_required"})
            action = str(payload.get("action", ""))[:180]
            allowed = action in SAFE_ACTIONS
            import merchant_catalog
            groups = _catalog_groups(bot, merchant_catalog)
            custom_category = None
            custom_product = None
            if action.startswith("merchant:section:"):
                custom_category = action.split(":")[2]
                allowed = custom_category in groups
            elif action.startswith("item:"):
                custom_product = action.split(":", 1)[1]
                allowed = any(custom_product in products for products in groups.values())
            if not allowed:
                return self._json(400, {"error": "invalid_action"})
            api = bot.API((os.getenv("BOT_TOKEN") or "").strip())
            if action == "settings:lang":
                bot.storefront.settings(api, cid, "lang")
            elif action == "merchant:bestsellers":
                merchant_catalog.bestsellers(api, cid)
            elif action == "merchant:faq":
                merchant_catalog.faq(api, cid)
            elif custom_category and custom_category not in merchant_catalog.CATEGORY_NAMES:
                bot.storefront.category(api, cid, custom_category)
            elif custom_product and not any(
                custom_product in products for products in merchant_catalog.catalog().values()
            ):
                bot.storefront.item(api, cid, custom_product)
            else:
                bot.action(api, cid, action)
            return self._json(200, {"ok": True})
        except Exception:
            return self._json(500, {"error": "action_failed"})

    def log_message(self, _format, *_args):
        return


def _start_health_server():
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    server.daemon_threads = True
    Thread(target=server.serve_forever, name="railway-http", daemon=True).start()
    return server


if __name__ == "__main__":
    _start_health_server()
    # Restarting the service must never announce a sample purchase.
    if os.getenv("STOREFRONT_MODE") == "notifications":
        from notification_bot import main
        main()
    else:
        import bot
        bot.main()
