"""Pandora-style customer home menu for SOQID.

This changes only the /start and home presentation; it does not clear store data.
"""
import os


def install(storefront):
    def home(api, cid):
        website = (os.getenv("STORE_URL") or "https://soqid.app").strip()
        if not website.startswith(("https://", "http://")):
            website = "https://soqid.app"

        text = storefront.tr(
            cid,
            "👋 أهلًا بكم في متجر SOQID الرقمي!\n\n"
            "💬 للدعم والاستفسارات: " + storefront.SUPPORT + "\n"
            "🌐 موقعنا الإلكتروني: " + website + "\n\n"
            "اختر الخدمة من القائمة:",
            "👋 Welcome to the SOQID Digital Store!\n\n"
            "💬 Support: " + storefront.SUPPORT + "\n"
            "🌐 Website: " + website + "\n\n"
            "Choose a service:"
        )
        button = storefront.btn
        rows = [
            [{"text": "🔹 visit website", "url": website}],
            [button("🛍 Shop", "products"), button("💰 Wallet", "wallet")],
            [button("📦 Orders", "myorders"), button("👤 Profile", "wallet")],
            [button("🌟 Refer & Earn", "referrals"), button("🔗 API", "api")],
            [button("💬 Support", "support")],
            [button("🌐 Language", "settings:lang")],
            [button("🏷 Become our supplier", "support")],
        ]
        if cid == storefront.G.get("ADMIN_ID"):
            rows.append([button("⚙️ Admin panel", "admin")])
        storefront.send(api, cid, text, storefront.kb(rows))

    def start(api, cid):
        storefront.reset_navigation_state(cid)
        home(api, cid)

    storefront.home = home
    storefront.start = start
