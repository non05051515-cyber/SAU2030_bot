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
    if os.getenv("GROUP_NOTICE_SEND_TEST") == "1":
        def _group_test():
            try:
                print("group notice test:", group_notifications.handle_event({"key": "test:group-notice-v1", "kind": "purchase", "via": "mini", "product": "SOQID Mini App", "qty": 1}), flush=True)
            except Exception as exc:
                print("group notice test failed:", type(exc).__name__, flush=True)
        Thread(target=_group_test, name="group-notice-test", daemon=True).start()
    if os.getenv("STOREFRONT_MODE") == "notifications":
        from notification_bot import main
        main()
    else:
        import bot
        bot.main()
