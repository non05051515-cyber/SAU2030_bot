# وضع الدفع القابل للتبديل

- `PAYMENT_MODE=current` (الافتراضي): طرق الدفع الحالية داخل تيليجرام كما هي، حتى لا ينكسر البيع.
- `PAYMENT_MODE=stars_only`: داخل تيليجرام الدفع بنجوم تيليجرام Stars فقط (بالتسعير الحالي في `telegram_payments.py`)، وتُحجب أزرار المحفظة/الكريبتو/Bybit/الطرق اليدوية/هدايا تيليجرام، ويظهر زر «الدفع بطرق أخرى» يفتح الموقع خارجياً وزر البوت الثاني.
- `SOQID_WEBSITE_URL=https://soqid.app`
- `MAIN_BOT_USERNAME=SAU2030_bot`
- `SECOND_BOT_USERNAME=SOQ_IDbot` — يوزر فقط؛ توكن البوت الثاني يُدخل لاحقاً عبر الإدخال الآمن ولا يُكتب في الكود.
- `COMING_SOON_ANIMATION=1` — عند `/start` تُرسل `assets/coming_soon.gif` (قريباً… انتظرونا / Coming soon… Stay tuned) ثم صورة الترحيب الحالية ونصها وأزرارها كما هي دون حذف. `0` يعطّلها، و`COMING_SOON_ANIMATION_URL` يقبل رابطاً أو file_id بديلاً.

التبديل إلى `stars_only` قرار تشغيلي في بيئة النشر (Railway) بعد التأكد من جاهزية الموقع والبوت الثاني؛ الرجوع إلى `current` يعيد السلوك الحالي فوراً.
