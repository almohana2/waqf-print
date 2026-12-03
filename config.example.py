"""إعدادات وقف الطباعة — انسخ هذا الملف إلى config.py وعدّله.  cp config.example.py config.py"""
import os
DIR = os.path.dirname(os.path.abspath(__file__))
DB = f"{DIR}/data/print.db"
FILES = f"{DIR}/data/files"

# ---------- الطابعة (IPP) ----------
PRINTER_HOST = "192.168.1.50"      # عنوان الطابعة كما يراه الخادم (أو عنوان الراوتر الذي يحوّل المنفذ إليها)
IPP_PORT = 631
IPP_PATH = "/ipp/print"
RAW_PORT = 9100
# إن كان الوصول للطابعة عبر VPN يعمل داخل حاوية Docker (مثل wg-easy) ضع اسم الحاوية؛ وإلا None
NETNS_CONTAINER = None

# ---------- واتساب عبر GOWA (go-whatsapp-web-multidevice) ----------
GOWA_URL = "http://127.0.0.1:3000"
GOWA_USER = os.environ.get("GOWA_USER", "admin")
GOWA_PASS = os.environ.get("GOWA_PASS", "change-me")
GOWA_CONTAINER = "gowa"            # لتنزيل الوسائط من داخل الحاوية (docker exec)
WA_DEVICE = None                   # معرّف الجهاز في GOWA إن كان عندك أكثر من رقم؛ None للافتراضي
COUNTRY_CODE = "968"               # مفتاح الدولة
LOCAL_DIGITS = 8                   # عدد أرقام الهاتف المحلي
TZ_HOURS = 4                       # فرق التوقيت عن UTC

# وضع التجربة: الأرقام المسموح لها فقط (دولية بلا +). اجعلها None ليخدم البوت الجميع.
ALLOW = {"96890000001"}
ADMINS = {"96890000001"}           # تصلهم تنبيهات الورق والحبر والانقطاع

# ---------- الحدود (تُعدَّل لاحقاً من لوحة الإدارة) ----------
MASJID_NAME = "المسجد"
MAX_COPIES = 10
MAX_PAGES_FILE = 50
DAILY_PAGES = 30
COLOR_ALLOWED = True
COLOR_DAILY_PAGES = 10
FILE_TTL_HOURS = 48                # تُمسح الملفات بعدها (السجل يبقى)
PENDING_TTL_MIN = 30

# ---------- الموقع ----------
WEB_PORT = 8097
WEB_BIND = ["127.0.0.1"]           # أضف عنوان بوابة شبكة Docker إن كان البروكسي في حاوية
ADMIN_USER = "admin"               # كلمة المرور تُولَّد في data/admin.pass عند أول تشغيل
