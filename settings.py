"""إعدادات قابلة للتعديل من لوحة المشرف: تُخزَّن في kv (بادئة set:) وتُطبَّق فوق قيم config.py."""
import config, db

# المفتاح: (النوع، الوصف) — القيمة الافتراضية من config أو من DEFAULTS
FIELDS = {
    "MASJID_NAME": (str, "اسم المسجد"),
    "WA_NUMBER": (str, "رقم واتساب الوقف (دولي بلا +)"),
    "SITE_URL": (str, "رابط الموقع"),
    "DAILY_PAGES": (int, "الحد اليومي للصفحات لكل شخص"),
    "COLOR_DAILY_PAGES": (int, "الحد اليومي للصفحات الملوّنة"),
    "MAX_COPIES": (int, "أقصى عدد نسخ في الطلب"),
    "MAX_PAGES_FILE": (int, "أقصى صفحات للملف الواحد"),
    "COLOR_ALLOWED": (bool, "السماح بالطباعة الملوّنة"),
    "PAUSED": (bool, "إيقاف الخدمة مؤقتاً"),
    "HOLD": (bool, "الطباعة عند الحضور (تعليق الطلب حتى مسح رمز الطابعة)"),
    "RELEASE_CODE": (str, "رمز الطابعة (يُكتب على ملصق الطابعة — غيّره إن انتشر)"),
    "HOLD_HOURS": (int, "مدة حفظ الطلب المعلّق (ساعة)"),
    "PRINTER_PRICE": (int, "قيمة الطابعة (ريال)"),
    "PRINTER_LIFE": (int, "العمر المتوقع للطابعة (عدد الصفحات)"),
    "TONER_SET_PRICE": (int, "قيمة طقم الأحبار الأربعة (ريال)"),
    "TONER_BLACK_YIELD": (int, "عمر عبوة الأسود (صفحة)"),
    "TONER_COLOR_YIELD": (int, "عمر عبوة اللون الواحد (صفحة)"),
    "COLOR_FACTOR": (int, "معامل استهلاك الحبر للصفحة الملوّنة (×)"),
    "REAM_PRICE": (int, "سعر رزمة الورق 500 ورقة (بيسة)"),
    "WAQF_TERMS": (str, "شروط الوقف (سطر لكل شرط)"),
    "DONATE_TEXT": (str, "طريقة المساهمة (تظهر في صفحة دعم الوقف)"),
    "ABOUT_TEXT": (str, "قصة المبادرة (تظهر في صفحة «عن المبادرة»، فقرة لكل سطر)"),
    "WAQIF_LINE": (str, "سطر الواقف/الإهداء (اختياري)"),
}
DEFAULTS = {
    "WA_NUMBER": "96890000000", "SITE_URL": "https://print.example.org", "PAUSED": False,
    "PRINTER_PRICE": 140, "PRINTER_LIFE": 100000, "TONER_SET_PRICE": 60, "TONER_BLACK_YIELD": 23000, "TONER_COLOR_YIELD": 18000,
    "COLOR_FACTOR": 3, "REAM_PRICE": 2500,
    "WAQF_TERMS": "الطابعة وقف لله تعالى لأهل المصلى والحي وطلبة العلم.\nتُطبع الأوراق النافعة: الدراسية والرسمية والدعوية.\nلا يُطبع ما يخالف الشرع أو الآداب العامة.\nلا تُستعمل لأغراض تجارية.\nاطبع قدر حاجتك؛ فالورق والحبر من مال الوقف.",
    "DONATE_TEXT": "", "WAQIF_LINE": "", "HOLD": True, "RELEASE_CODE": "", "HOLD_HOURS": 24,
    "ABOUT_TEXT": "كثير من الطلاب وأهل الحي يحتاجون طباعة ورقة أو ورقتين: واجب مدرسي، استمارة، مذكرة مراجعة. وليس في كل بيت طابعة، والمكتبات ليست قريبة دائماً.\nفجاءت الفكرة: طابعة موقوفة لله تعالى في المصلى، يطبع عليها كل محتاج بلا مقابل.\nترسل ملفك على واتساب، فتجد أوراقك تنتظرك عند الطابعة. لا تطبيق تحمّله، ولا حساب تنشئه.\nوكل ورقة تُطبع، وكل ريال يُصرف، مسجَّل في هذا الموقع علناً أمام الجميع.",
}
for k, v in DEFAULTS.items():
    if not hasattr(config, k):
        setattr(config, k, v)
_BASE = {k: getattr(config, k) for k in FIELDS}
config.COST_BW, config.COST_COLOR = 5, 14


def apply(c):
    """يحمّل القيم المحفوظة ويضعها على config (يُستدعى في كل دورة/طلب)."""
    saved = {r["k"][4:]: r["v"] for r in c.execute("SELECT k, v FROM kv WHERE k LIKE 'set:%'")}
    for k, (typ, _) in FIELDS.items():
        v = saved.get(k)
        if v is None:
            setattr(config, k, _BASE[k])
        elif typ is bool:
            setattr(config, k, v == "1")
        elif typ is int:
            setattr(config, k, int(v) if v.lstrip("-").isdigit() else _BASE[k])
        else:
            setattr(config, k, v)
    m = cost_model()
    config.COST_BW, config.COST_COLOR = round(m["bw"], 2), round(m["color"], 2)


def cost_model():
    """كلفة الصفحة بالبيسة مفصّلة: ورق + حبر + استهلاك الطابعة."""
    paper = config.REAM_PRICE / 500
    dep = config.PRINTER_PRICE * 1000 / max(config.PRINTER_LIFE, 1)
    one = config.TONER_SET_PRICE * 1000 / 4                      # عبوة واحدة
    blk = one / max(config.TONER_BLACK_YIELD, 1)
    col = 3 * one / max(config.TONER_COLOR_YIELD, 1)
    return {"paper": paper, "dep": dep, "ink_bw": blk, "ink_color": (blk + col) * max(config.COLOR_FACTOR, 1),
            "bw": paper + dep + blk, "color": paper + dep + (blk + col) * max(config.COLOR_FACTOR, 1)}


def save(c, k, raw):
    typ = FIELDS[k][0]
    if typ is bool:
        raw = "1" if raw in ("1", "on", "true", True) else "0"
    elif typ is int:
        raw = str(max(0, min(int(raw), 100000)))
    db.kv_set(c, "set:" + k, str(raw).strip()[:2000])
