"""SOQID customer home and owner control panel.

Only presentation and existing callbacks are changed. Store records remain intact.
"""
import os


def install(storefront):
    storefront._pandora_home_override = True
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
            [button("🛍 Shop", "merchant:shop"), button("💰 Wallet", "wallet")],
            [button("📦 Orders", "myorders"), button("👤 Profile", "wallet")],
            [button("🌟 Refer & Earn", "referrals"), button("🔗 API", "api")],
            [button("💬 Support", "support")],
            [button("🌐 Language", "settings:lang")],
            [button("🏷 Become our supplier", "support")],
        ]
        if cid == storefront.G.get("ADMIN_ID"):
            rows.append([button("👑 لوحة المالك", "admin")])
        storefront.send(api, cid, text, storefront.kb(rows))

    def start(api, cid):
        storefront.reset_navigation_state(cid)
        home(api, cid)

    def owner_panel(api, cid):
        if cid != storefront.G.get("ADMIN_ID"):
            return home(api, cid)
        button = storefront.btn
        rows = [
            [button("🔄 نبدأ من جديد", "home")],
            [button("🏦 إضافة / إدارة طرق الدفع", "pm:list")],
            [button("✏️ تعديل أسماء الأزرار", "admin:buttonlabels")],
            [button("📦 إدارة التوفر والكمية", "admin:stock")],
            [button("🎟 أكواد الخصم", "couponadmin:list")],
            [button("🔐 إعداد صفحة أكواد ChatGPT", "codeui:panel")],
            [button("🔗 إعداد رابط المورد", "admin:pandoralink")],
            [button("📊 الإحصائيات", "admin:stats")],
            [button("↩️ رجوع للمتجر", "home")],
        ]
        storefront.send(api, cid, "👑 <b>لوحة المالك</b>\nاختر الإجراء المطلوب:", storefront.kb(rows))

    storefront.home = home
    storefront.start = start
    storefront.admin_panel = owner_panel
    storefront.G["show_home"] = home
    storefront.G["show_start"] = start
