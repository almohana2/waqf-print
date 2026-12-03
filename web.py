#!/usr/bin/env python3
"""موقع وقف الطباعة — stdlib فقط، 127.0.0.1:8097 خلف NPM.

عام:    /            الرئيسية: عدّاد حي، طريقة الاستخدام، حالة الطابعة، شروط الوقف
        /waqf        دعم الوقف والشفافية: الكلفة، الأحبار، سجل التبرعات والمصروفات
        /me          حسابي: دخول برمز واتساب، سجل الطباعة والمتبقي اليوم
        /poster      ملصق A4 للمسجد برمز QR
مشرف:   /admin       (Basic auth: admin + data/admin.pass) نظرة عامة · المستخدمون · الطلبات · السجل المالي · الإعدادات
"""
import base64, datetime, hmac, html, io, json, os, re, secrets, sys, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config, db, settings, wa

wa.DEVICE = config.WA_DEVICE
PASS_FILE = f"{config.DIR}/data/admin.pass"
os.makedirs(os.path.dirname(PASS_FILE), exist_ok=True)
if not os.path.exists(PASS_FILE):
    with open(PASS_FILE, "w") as f:
        f.write(secrets.token_urlsafe(12))
    os.chmod(PASS_FILE, 0o600)
PASSWORD = open(PASS_FILE).read().strip()
ADMIN_USER = getattr(config, "ADMIN_USER", "admin")
TZ = datetime.timezone(datetime.timedelta(hours=getattr(config, "TZ_HOURS", 4)))
E = html.escape
ST = {"held": "ينتظر الحضور", "awaiting_copies": "ينتظر الرد", "queued": "في الطابور", "printing": "يُطبع", "done": "طُبع", "failed": "فشل", "cancelled": "ملغى", "rejected": "مرفوض"}
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
OG_DESC = "طابعة موقوفة لله تعالى: أرسل ملفك على واتساب، واستلمه مطبوعاً بلا مقابل. كل ورقة وكل ريال مسجَّل علناً."

CSS = """
:root{--g:#14532d;--g2:#1f7a45;--gold:#b08d3c;--bg:#f6f3ec;--ink:#1d2b24;--mut:#6b7a72;--line:#e7e2d6}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;font-family:'Cairo','Segoe UI',Tahoma,sans-serif;background:var(--bg);color:var(--ink);direction:rtl;line-height:1.7}
a{color:var(--g2);text-decoration:none}
nav{background:#fff;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
nav .in{max-width:1040px;margin:0 auto;display:flex;align-items:center;gap:4px;padding:8px 14px;overflow-x:auto}
nav .brand{font-weight:700;color:var(--g);margin-left:auto;white-space:nowrap;font-size:16px}
nav a.l{padding:6px 12px;border-radius:999px;color:var(--ink);font-size:14px;white-space:nowrap}nav a.l.on{background:var(--g);color:#fff}
.hero{background:linear-gradient(160deg,#14532d,#1f7a45 70%,#2f8f57);color:#fff;text-align:center;padding:44px 16px 64px}
.hero h1{margin:0 0 6px;font-size:30px}.hero p{margin:0 auto;max-width:560px;opacity:.92;font-size:16px}
.hero .w{font-size:13px;opacity:.8;margin-top:10px}
main{max-width:1040px;margin:0 auto;padding:0 14px 30px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.up{margin-top:-38px}
.card{background:#fff;border-radius:16px;padding:16px 18px;box-shadow:0 2px 10px #14532d12;border:1px solid var(--line)}
.stat b{display:block;font-size:clamp(19px,6vw,32px);color:var(--g);line-height:1.3;white-space:nowrap}.stat span{font-size:13px;color:var(--mut)}
h2{font-size:19px;margin:30px 0 10px;color:var(--g)}h3{font-size:16px;margin:0 0 6px}
.btn{display:inline-block;background:#25d366;color:#fff;font-weight:700;padding:12px 26px;border-radius:999px;font-size:17px;border:0;cursor:pointer;font-family:inherit}
.btn.g{background:var(--g)}.btn.s{padding:6px 14px;font-size:13px}.btn.o{background:#fff;color:var(--g);border:1px solid var(--g)}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.step .n{width:34px;height:34px;border-radius:50%;background:var(--g);color:#fff;display:inline-flex;align-items:center;justify-content:center;font-weight:700;margin-bottom:6px}
.pill{display:inline-block;padding:3px 12px;border-radius:999px;font-size:13px;font-weight:700}
.pill.ok{background:#dcfce7;color:#166534}.pill.bad{background:#fee2e2;color:#991b1b}.pill.warn{background:#fef3c7;color:#92400e}
ul.t{margin:0;padding:0 18px}ul.t li{margin:4px 0}
.wrap{overflow-x:auto;border-radius:14px;border:1px solid var(--line);background:#fff}
table{width:100%;border-collapse:collapse;font-size:13.5px}th,td{padding:9px 12px;text-align:right;border-bottom:1px solid #f0ece2;white-space:nowrap}
th{background:#eef3ee;color:#33473c;font-weight:700}tr:last-child td{border-bottom:0}
.ok{color:#15803d}.bad{color:#b91c1c}.mut{color:var(--mut)}.sm{font-size:13px}
input,select,textarea{font:inherit;padding:7px 10px;border-radius:10px;border:1px solid #cdd6cf;background:#fff;max-width:100%}
textarea{width:100%;min-height:110px}form.i{display:inline}
.bar{height:10px;background:#edeae0;border-radius:99px;overflow:hidden}.bar i{display:block;height:100%;border-radius:99px}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.sp{justify-content:space-between}
.feed div{padding:7px 0;border-bottom:1px dashed var(--line);font-size:14px}.feed div:last-child{border:0}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:16px 0}
.f{display:grid;grid-template-columns:minmax(160px,260px) 1fr;gap:8px 14px;align-items:center}@media(max-width:600px){.f{grid-template-columns:1fr}}
footer{text-align:center;color:var(--mut);font-size:13px;padding:26px 10px}
.gold{color:var(--gold)}
.hero.ph{background-size:cover;background-position:center 38%;padding:90px 16px 110px}.hero.ph h1{font-size:34px;text-shadow:0 2px 12px #0008}.hero.ph p{text-shadow:0 1px 8px #0009}
.gal{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.gal img{width:100%;aspect-ratio:3/4;object-fit:cover;border-radius:16px;display:block;border:1px solid var(--line)}
.gal img.w{grid-column:span 3;aspect-ratio:16/9}@media(min-width:700px){.gal{grid-template-columns:2fr 1fr 1fr 1fr}.gal img.w{grid-column:span 1;aspect-ratio:auto;height:100%}}
"""


def now():
    return datetime.datetime.now(TZ)


def day_start():
    return now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def fmt(t, f="%d/%m %H:%M"):
    return datetime.datetime.fromtimestamp(t, TZ).strftime(f) if t else "—"


def omr(b):
    return f"{b / 1000:,.3f} ر.ع"


def ago(t):
    d = max(time.time() - t, 0)
    if d < 90:
        return "الآن"
    if d < 3600:
        return f"قبل {int(d // 60)} دقيقة"
    if d < 86400:
        return f"قبل {int(d // 3600)} ساعة"
    return f"قبل {int(d // 86400)} يوم"


def wa_link(text="السلام عليكم، أريد الطباعة"):
    return f"https://wa.me/{config.WA_NUMBER}?text={urllib.parse.quote(text)}"


def page(title, body, active="", hero=None, bare=False):
    links = [("/", "الرئيسية", "home"), ("/about", "عن المبادرة", "about"), ("/stats", "الإحصائيات", "stats"), ("/waqf", "ادعم الوقف", "waqf"), ("/me", "حسابي", "me")]
    nav = "".join(f'<a class="l {"on" if k == active else ""}" href="{u}">{t}</a>' for u, t, k in links)
    head = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)} — طابعة {E(config.MASJID_NAME)}</title><meta name="description" content="{E(OG_DESC)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="طابعة {E(config.MASJID_NAME)}"><meta property="og:locale" content="ar_AR">
<meta property="og:title" content="اطبع أوراقك مجاناً — طابعة وقفية في {E(config.MASJID_NAME)}"><meta property="og:description" content="{E(OG_DESC)}">
<meta property="og:image" content="{E(config.SITE_URL)}/static/og.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:url" content="{E(config.SITE_URL)}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{E(config.SITE_URL)}/static/og.jpg"><meta name="theme-color" content="#14532d">
<link rel="icon" href="/static/icon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700&display=swap" rel="stylesheet"><style>{CSS}</style></head><body>"""
    if bare:
        return head + body + "</body></html>"
    return head + f"""<nav><div class="in"><span class="brand">🖨️ طابعة {E(config.MASJID_NAME)}</span>{nav}</div></nav>{hero or ''}<main>{body}</main>
<footer>وقف لله تعالى{(' · ' + E(config.WAQIF_LINE)) if config.WAQIF_LINE else ''}<br>لا تنسَ الواقف من دعائك<br><a class="mut sm" href="/join">اطلب طابعة لمسجدك</a> · <a class="mut sm" href="/privacy">الخصوصية والشروط</a> · <a class="mut" href="/admin" style="font-size:11px">الإدارة</a></footer></body></html>"""


# ---------- بيانات ----------
def totals(c):
    q = lambda s, *a: c.execute(s, a).fetchone()[0]
    return {"pages": q("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status='done'"),
            "jobs": q("SELECT COUNT(*) FROM jobs WHERE status='done'"),
            "people": q("SELECT COUNT(DISTINCT phone) FROM jobs WHERE status='done'"),
            "today": q("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status IN('done','printing','queued') AND created_at>=?", day_start())}


def pub_stats(c):
    q = lambda s, *a: c.execute(s, a).fetchone()[0]
    m0 = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    D = "status='done'"
    return {"bw": q(f"SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE {D} AND color=0"),
            "color": q(f"SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE {D} AND color=1"),
            "sheets": q(f"SELECT COALESCE(SUM(CASE WHEN sides='duplex' THEN (pages+1)/2 ELSE pages END * copies),0) FROM jobs WHERE {D}"),
            "month": q(f"SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE {D} AND created_at>=?", m0),
            "month_people": q(f"SELECT COUNT(DISTINCT phone) FROM jobs WHERE {D} AND created_at>=?", m0)}


def cost_block(n=1000):
    """بطاقة: كلفة الصفحة مفصّلة، وكم نحتاج لطباعة n ورقة."""
    m = settings.cost_model()
    f = lambda b: f"{b:.1f}".rstrip("0").rstrip(".")
    return f"""<div class="wrap"><table><tr><th>البند</th><th>صفحة بالأسود</th><th>صفحة ملوّنة</th></tr>
<tr><td>الورق</td><td>{f(m['paper'])} بيسة</td><td>{f(m['paper'])} بيسة</td></tr>
<tr><td>الحبر</td><td>{f(m['ink_bw'])} بيسة</td><td>{f(m['ink_color'])} بيسة</td></tr>
<tr><td>استهلاك الطابعة</td><td>{f(m['dep'])} بيسة</td><td>{f(m['dep'])} بيسة</td></tr>
<tr><th>كلفة الصفحة</th><th>{f(m['bw'])} بيسة</th><th>{f(m['color'])} بيسة</th></tr>
<tr><th>لطباعة {n:,} ورقة نحتاج</th><th>{omr(m['bw'] * n)}</th><th>{omr(m['color'] * n)}</th></tr></table></div>
<p class="sm mut">أرقام تقديرية: قيمة الطابعة {config.PRINTER_PRICE} ر.ع موزّعة على {config.PRINTER_LIFE:,} صفحة، وطقم الأحبار {config.TONER_SET_PRICE} ر.ع، ورزمة الورق {omr(config.REAM_PRICE)}. تُحدَّث مع الاستهلاك الفعلي.</p>"""


def stats_page(c):
    t, p, m = totals(c), pub_stats(c), money(c)
    days = []
    for i in range(29, -1, -1):
        d0 = day_start() - i * 86400
        days.append((fmt(d0, "%d/%m"), c.execute("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status='done' AND created_at>=? AND created_at<?", (d0, d0 + 86400)).fetchone()[0]))
    card = lambda v, k: f'<div class="card stat"><b>{v}</b><span>{k}</span></div>'
    b = f"""<h2>أرقام الوقف</h2><div class="grid">{card(f"{t['pages']:,}", "صفحة مطبوعة")}{card(f"{p['sheets']:,}", "ورقة مستهلكة")}{card(f"{t['people']:,}", "مستفيد")}{card(f"{t['jobs']:,}", "طلب طباعة")}
{card(f"{p['bw']:,}", "صفحة بالأسود")}{card(f"{p['color']:,}", "صفحة ملوّنة")}{card(f"{p['month']:,}", "صفحات هذا الشهر")}{card(f"{t['today']:,}", "صفحات اليوم")}</div>
<h2>الطباعة يومياً (30 يوماً)</h2><div class="card">{bars(days)}</div>
<h2>كم تكلّف الورقة؟</h2>{cost_block()}
<h2>المال</h2><div class="grid">{card(omr(m['cost']), "كلفة ما طُبع حتى الآن")}{card(omr(m['don']), "مجموع المساهمات")}{card(omr(m['exp']), "مجموع المصروفات")}{card(omr(m['bal']), "رصيد الوقف")}</div>
<p class="row" style="margin-top:16px"><a class="btn g s" href="/waqf">سجل المساهمات والمصروفات</a> <a class="btn s" href="{wa_link()}">اطبع الآن</a></p>
<p class="sm mut">هذه الصفحة عامة: أرقام إجمالية فقط، بلا أسماء ولا أرقام هواتف.</p>"""
    return page("الإحصائيات", b, "stats")


def money(c):
    q = lambda s, *a: c.execute(s, a).fetchone()[0]
    don = q("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='donation' AND deleted_at IS NULL")
    exp = q("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE kind='expense' AND deleted_at IS NULL")
    bw = q("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status='done' AND color=0")
    col = q("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status='done' AND color=1")
    return {"don": don, "exp": exp, "bal": don - exp, "bw": bw, "col": col, "cost": bw * config.COST_BW + col * config.COST_COLOR}


def printer_state(c):
    st = json.loads(db.kv_get(c, "printer_status", "{}") or "{}")
    seen = float(db.kv_get(c, "printer_seen", 0) or 0)
    reasons = st.get("printer-state-reasons", "")
    reasons = ",".join(reasons) if isinstance(reasons, list) else str(reasons)
    hard = [r for r in reasons.split(",") if not r.endswith("-report")]
    if config.PAUSED:
        s = ("warn", "الخدمة متوقفة مؤقتاً")
    elif time.time() - seen > 600:
        s = ("bad", "الطابعة غير متصلة الآن")
    elif any("media-empty" in r or "media-needed" in r for r in hard):
        s = ("warn", "الطابعة تحتاج ورقاً")
    elif any("jam" in r or "door" in r or "cover" in r for r in hard):
        s = ("warn", "الطابعة تحتاج انتباهاً")
    else:
        s = ("ok", "الطابعة تعمل الآن")
    names, levels = st.get("marker-names", []), st.get("marker-levels", [])
    names, levels = (names if isinstance(names, list) else [names]), (levels if isinstance(levels, list) else [levels])
    ink = []
    for n, l in zip(names, levels):
        n = str(n)
        k = next((v for kk, v in (("Black", ("الأسود", "#222")), ("Cyan", ("السماوي", "#0891b2")), ("Magenta", ("الأرجواني", "#c026d3")), ("Yellow", ("الأصفر", "#eab308"))) if kk in n), (n, "#666"))
        ink.append((k[0], k[1], int(l) if isinstance(l, int) else 0))
    return {"cls": s[0], "text": s[1], "ink": ink, "seen": seen, "reasons": reasons}


def stat_cards(t, up=True):
    items = [("صفحة مطبوعة", t["pages"]), ("مستفيد", t["people"]), ("طلب طباعة", t["jobs"]), ("صفحات اليوم", t["today"])]
    return f'<div class="grid {"up" if up else ""}">' + "".join(f'<div class="card stat"><b>{v:,}</b><span>{k}</span></div>' for k, v in items) + "</div>"


def qr_svg(data, size=240):
    import qrcode, qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    buf = io.BytesIO(); img.save(buf)
    svg = buf.getvalue().decode()
    svg = svg[svg.index("<svg"):]
    return re.sub(r'width="[^"]+" height="[^"]+"', f'width="{size}" height="{size}"', svg, 1)


# ---------- الصفحات العامة ----------
def home(c):
    t, ps = totals(c), printer_state(c)
    hero = f"""<div class="hero ph" style="background-image:linear-gradient(180deg,#0b2e1b73,#0f3f2480 55%,#14532de6),url(/static/hero.jpg)"><h1>اطبع أوراقك مجاناً</h1><p>طابعة وقفية في {E(config.MASJID_NAME)}: أرسل ملفك على واتساب، واستلمه مطبوعاً.</p>
<p style="margin-top:18px"><a class="btn" href="{wa_link()}">ابدأ الطباعة على واتساب</a></p><div class="w" dir="ltr">+{E(config.WA_NUMBER)}</div></div>"""
    feed = "".join(f"<div>🖨️ {r['p']} صفحة {'ملوّنة' if r['color'] else ''} <span class='mut'>· {ago(r['t'])}</span></div>"
                   for r in c.execute("SELECT pages*copies p, color, COALESCE(printed_at, created_at) t FROM jobs WHERE status='done' ORDER BY id DESC LIMIT 6"))
    terms = "".join(f"<li>{E(x)}</li>" for x in config.WAQF_TERMS.splitlines() if x.strip())
    b = stat_cards(t) + f"""
<h2>كيف تطبع؟</h2><div class="steps">
<div class="card step"><span class="n">1</span><h3>أرسل ملفك</h3><span class="sm mut">ملف PDF أو Word أو صورة، إلى واتساب الوقف.</span></div>
<div class="card step"><span class="n">2</span><h3>اختر ما تريد</h3><span class="sm mut">عدد النسخ، أسود أو ملوّن، وجه أو وجهان.</span></div>
<div class="card step"><span class="n">3</span><h3>استلم أوراقك</h3><span class="sm mut">{'امسح رمز الطابعة في ' + E(config.MASJID_NAME) + ' فتخرج أوراقك أمامك.' if config.HOLD else 'من الطابعة في ' + E(config.MASJID_NAME) + '، بلا مقابل.'}</span></div></div>
<h2>حالة الطابعة</h2><div class="card row sp"><span class="pill {ps['cls']}">● {ps['text']}</span>
<span class="sm mut">الحد اليومي {config.DAILY_PAGES} صفحة لكل شخص{f"، منها {config.COLOR_DAILY_PAGES} ملوّنة" if config.COLOR_ALLOWED else " · أبيض وأسود"}</span></div>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr));margin-top:4px">
<div><h2>شروط الوقف</h2><div class="card"><ul class="t">{terms}</ul></div></div>
<div><h2>آخر ما طُبع</h2><div class="card feed">{feed or '<span class="mut sm">لا شيء بعد — كن أول المستفيدين.</span>'}</div></div></div>
<h2>{E(config.MASJID_NAME)}</h2><div class="gal"><img class="w" src="/static/door.jpg" alt="{E(config.MASJID_NAME)} عند الغروب" loading="lazy">
<img src="/static/top.jpg" alt="القبة من الأعلى" loading="lazy"><img src="/static/day.jpg" alt="القبة نهاراً" loading="lazy"><img src="/static/hero.jpg" alt="القبة وقت الغروب" loading="lazy"></div>
<h2>شارك في الأجر</h2><div class="card row sp"><span>الورق والحبر من مال الوقف. كل صفحة تُطبع صدقة جارية لمن ساهم فيها.</span>
<a class="btn g s" href="/waqf">ادعم الوقف</a></div>
<p class="sm mut" style="margin-top:14px">خصوصيتك: ملفاتك تُمسح تلقائياً خلال {config.FILE_TTL_HOURS} ساعة، ولا يطّلع عليها أحد.</p>"""
    return page("الرئيسية", b, "home", hero)


def waqf(c):
    m, ps, t = money(c), printer_state(c), totals(c)
    hero = """<div class="hero ph" style="background-image:linear-gradient(180deg,#0b2e1b80,#0f3f248c 60%,#14532de6),url(/static/top2.jpg);background-position:center 60%"><h1>ادعم الوقف</h1><p>كل ورقة يطبعها طالب أو محتاج، لك أجرها ما دامت الطابعة تعمل.</p></div>"""
    cards = f"""<div class="grid up">
<div class="card stat"><b>{omr(m['don'])}</b><span>مجموع المساهمات</span></div>
<div class="card stat"><b>{omr(m['exp'])}</b><span>مجموع المصروفات</span></div>
<div class="card stat"><b class="{'bad' if m['bal'] < 0 else ''}">{omr(m['bal'])}</b><span>رصيد الوقف</span></div>
<div class="card stat"><b>{omr(m['cost'])}</b><span>كلفة ما طُبع (تقديرية)</span></div></div>"""
    ink = "".join(f'<div style="margin:8px 0"><div class="row sp sm"><span>{E(n)}</span><span class="mut">{l}%</span></div><div class="bar"><i style="width:{l}%;background:{col}"></i></div></div>' for n, col, l in ps["ink"])
    rows = ""
    for r in c.execute("SELECT * FROM ledger WHERE deleted_at IS NULL AND public=1 ORDER BY ts DESC LIMIT 100"):
        d = r["kind"] == "donation"
        rows += f"<tr><td>{fmt(r['ts'], '%d/%m/%Y')}</td><td>{'مساهمة' if d else 'مصروف'}</td><td>{E(r['title'])}</td><td class='{'ok' if d else 'bad'}'>{'+' if d else '−'} {omr(r['amount'])}</td></tr>"
    donate = "".join(f"<p style='margin:4px 0'>{E(x)}</p>" for x in config.DONATE_TEXT.splitlines() if x.strip()) or "<p class='mut'>راسلنا على واتساب وسنخبرك بطريقة المساهمة.</p>"
    b = cards + f"""
<h2>كيف تساهم؟</h2><div class="card">{donate}
<p style="margin-top:12px"><a class="btn" href="{wa_link('السلام عليكم، أرغب في المساهمة في وقف الطابعة')}">أرغب في المساهمة</a></p>
<p class="sm mut">أمثلة: رزمة ورق (500 ورقة) · عبوة حبر · مبلغ يغطي طباعة شهر.</p></div>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr))">
<div><h2>أين تذهب المساهمات؟</h2><div class="card"><ul class="t">
<li>طُبعت <b>{m['bw']:,}</b> صفحة بالأسود و<b>{m['col']:,}</b> ملوّنة لـ <b>{t['people']:,}</b> مستفيداً.</li>
<li>كل <b>{omr(settings.cost_model()['bw'] * 1000)}</b> تطبع نحو 1000 ورقة بالأسود.</li>
<li>كل مساهمة وكل مصروف يُسجَّل هنا علناً.</li></ul></div></div>
<div><h2>مستوى الأحبار الآن</h2><div class="card">{ink or '<span class="mut sm">لا قراءة بعد.</span>'}</div></div></div>
{honor(c)}<h2>كم نحتاج لطباعة 1000 ورقة؟</h2>{cost_block()}
<h2>سجل المساهمات والمصروفات</h2><div class="wrap"><table><tr><th>التاريخ</th><th>النوع</th><th>البيان</th><th>المبلغ</th></tr>
{rows or '<tr><td colspan="4" class="mut">لا قيود بعد.</td></tr>'}</table></div>"""
    return page("ادعم الوقف", b, "waqf", hero)


def honor(c):
    rows = c.execute("SELECT title, SUM(amount) a FROM ledger WHERE kind='donation' AND deleted_at IS NULL AND public=1 GROUP BY title ORDER BY a DESC LIMIT 60").fetchall()
    if not rows:
        return ""
    chips = "".join(f'<span class="pill ok" style="margin:3px;font-size:14px">{E(r["title"])} · {omr(r["a"])}</span>' for r in rows)
    return f'<h2>لوحة الشرف</h2><div class="card">{chips}<p class="sm mut" style="margin:10px 0 0">جزى الله كل من ساهم خير الجزاء، وجعلها صدقة جارية له.</p></div>'


def about(c):
    t, m = totals(c), settings.cost_model()
    hero = f"""<div class="hero ph" style="background-image:linear-gradient(180deg,#0b2e1b73,#0f3f2480 55%,#14532de6),url(/static/door.jpg);background-position:center 55%"><h1>عن المبادرة</h1><p>طابعة موقوفة لله تعالى في {E(config.MASJID_NAME)}، يطبع عليها كل محتاج بلا مقابل.</p></div>"""
    story = "".join(f"<p>{E(x)}</p>" for x in config.ABOUT_TEXT.splitlines() if x.strip())
    b = f"""<div class="card up" style="font-size:17px;line-height:2">{story}</div>
<h2>كيف تعمل؟</h2><div class="steps">
<div class="card step"><span class="n">1</span><h3>واتساب فقط</h3><span class="sm mut">ترسل الملف إلى رقم الوقف كما ترسله لأي شخص. لا تطبيق ولا تسجيل.</span></div>
<div class="card step"><span class="n">2</span><h3>أسئلة قصيرة</h3><span class="sm mut">كم نسخة؟ أسود أم ملوّن؟ وجه أم وجهان؟</span></div>
<div class="card step"><span class="n">3</span><h3>{'تستلم عند حضورك' if config.HOLD else 'تستلم أوراقك'}</h3><span class="sm mut">{'تمسح رمز الطابعة في المصلى فتخرج أوراقك أمامك؛ فلا تضيع ولا يأخذها غيرك.' if config.HOLD else 'تجدها عند الطابعة في المصلى.'}</span></div></div>
<h2>لماذا وقف؟</h2><div class="card"><ul class="t">
<li><b>صدقة جارية:</b> كل ورقة يطبعها طالب أو محتاج، أجرها لمن وقف وساهم ما دامت الطابعة تعمل.</li>
<li><b>شفافية كاملة:</b> عدد الصفحات، وكلفة كل ورقة، وكل مساهمة ومصروف، منشورة <a href="/stats">في الإحصائيات</a> و<a href="/waqf">سجل الوقف</a>.</li>
<li><b>أمانة:</b> حد يومي لكل شخص، ولا تُطبع إلا الأوراق النافعة، والملفات تُمسح تلقائياً خلال {config.FILE_TTL_HOURS} ساعة.</li>
<li><b>كلفة يسيرة، ونفع كبير:</b> الصفحة تكلّف الوقف نحو {m['bw']:.0f} بيسات فقط؛ فـ{omr(m['bw'] * 1000)} تطبع ألف ورقة.</li></ul></div>
<h2>حتى الآن</h2>{stat_cards(t, up=False)}
<h2>{E(config.MASJID_NAME)}</h2><div class="gal"><img class="w" src="/static/top2.jpg" alt="{E(config.MASJID_NAME)} من الأعلى" loading="lazy">
<img src="/static/hero.jpg" alt="القبة وقت الغروب" loading="lazy"><img src="/static/day.jpg" alt="القبة نهاراً" loading="lazy"><img src="/static/top.jpg" alt="القبة من الأعلى" loading="lazy"></div>
<h2>انقل الفكرة إلى مسجدك</h2><div class="card row sp"><span>الفكرة بسيطة وقابلة للتكرار: طابعة، ورقم واتساب، وهذا النظام. نساعدك على تشغيلها في مسجدك.</span>
<a class="btn g s" href="/join">اطلب طابعة لمسجدك</a></div>
<p class="row" style="margin-top:18px"><a class="btn" href="{wa_link()}">اطبع الآن</a> <a class="btn g" href="/waqf">ادعم الوقف</a></p>"""
    return page("عن المبادرة", b, "about", hero)


def privacy(c):
    b = f"""<h2>الخصوصية وشروط الاستخدام</h2><div class="card"><h3>ما الذي نحفظه؟</h3><ul class="t">
<li>رقم هاتفك واسمك الذي تكتبه، وعدد الصفحات والنسخ ووقت كل طلب.</li>
<li>ملفاتك تُحفظ مؤقتاً للطباعة فقط، ثم <b>تُمسح تلقائياً خلال {config.FILE_TTL_HOURS} ساعة</b>. لا يفتحها أحد ولا تُنشر.</li>
<li>لا نشارك بياناتك مع أي جهة. الصفحات العامة تعرض أرقاماً إجمالية فقط، بلا أسماء ولا أرقام.</li></ul>
<h3 style="margin-top:14px">شروط الاستخدام</h3><ul class="t">{''.join(f'<li>{E(x)}</li>' for x in config.WAQF_TERMS.splitlines() if x.strip())}
<li>الحد اليومي {config.DAILY_PAGES} صفحة لكل شخص{f'، منها {config.COLOR_DAILY_PAGES} ملوّنة' if config.COLOR_ALLOWED else ''}.</li>
<li>للقائم على الوقف إيقاف من يسيء الاستخدام.</li></ul>
<h3 style="margin-top:14px">تريد حذف بياناتك؟</h3><p>راسلنا على واتساب الوقف واطلب ذلك.</p></div>"""
    return page("الخصوصية والشروط", b)


def join_page(msg=""):
    b = f"""<h2>اطلب طابعة لمسجدك</h2><div class="card"><p>تريد تكرار المبادرة في مسجدك أو حيّك؟ اترك بياناتك ونتواصل معك لنشرح ما تحتاجه: الطابعة، والربط، وتشغيل النظام.</p>
{f'<p class="pill ok">{E(msg)}</p>' if msg else ''}
<form method="post" action="/join"><div class="f">
<label>اسمك</label><div><input name="name" required maxlength="60" size="30"></div>
<label>رقم هاتفك (واتساب)</label><div><input name="phone" required inputmode="numeric" maxlength="16" size="30"></div>
<label>اسم المسجد</label><div><input name="masjid" required maxlength="80" size="30"></div>
<label>الولاية / المنطقة</label><div><input name="place" maxlength="80" size="30"></div>
<label>ملاحظات</label><div><textarea name="note" maxlength="500" style="min-height:70px"></textarea></div>
<input name="website" style="display:none" tabindex="-1" autocomplete="off"></div>
<p><button class="btn g s">أرسل الطلب</button></p></form></div>"""
    return page("اطلب طابعة لمسجدك", b)


def sticker(c):
    code = config.RELEASE_CODE
    link = wa_link(f"اطبع {code}")
    b = f"""<style>@page{{size:A4;margin:0}}body{{background:#fff}}.a4{{width:186mm;height:271mm;margin:13mm auto 0;padding:10mm 12mm;text-align:center;display:flex;flex-direction:column;border:3mm solid #14532d}}
.a4 h1{{font-size:40pt;margin:0;color:#14532d}}.sub{{font-size:18pt;margin:2mm 0 7mm;color:#444}}.qr{{margin:0 auto;padding:5mm;border:1.2mm solid #14532d;border-radius:6mm;display:inline-block}}
.code{{font-size:60pt;font-weight:700;direction:ltr;color:#14532d;letter-spacing:6px;line-height:1.1}}.ft{{margin-top:auto;font-size:13pt;color:#555;border-top:.5mm dashed #bbb;padding-top:5mm}}
.np{{text-align:center;padding:12px}}@media print{{.np{{display:none}}html,body{{margin:0;padding:0}}.a4{{overflow:hidden;page-break-after:avoid}}}}</style>
<div class="np"><button class="btn g s" onclick="print()">اطبع ملصق الطابعة</button> <span class="sm mut">يُلصق على الطابعة نفسها. لا تنشره خارج المصلى.</span></div>
<div class="a4"><h1>وصلتَ؟ استلم أوراقك</h1><div class="sub">امسح الرمز بكاميرا هاتفك ثم اضغط «إرسال»</div>
<div><div class="qr">{qr_svg(link, 300)}</div></div><div style="font-size:16pt;margin:6mm 0 1mm">أو أرسل هذا الرقم على واتساب الوقف:</div><div class="code">{E(code)}</div>
<div style="font-size:14pt;color:#444;margin-top:6mm">أوراقك تخرج خلال لحظات · خذ أوراقك فقط</div>
<div class="ft">لم ترسل ملفك بعد؟ أرسله أولاً إلى واتساب الوقف <span dir="ltr">{E(config.WA_NUMBER[len(config.COUNTRY_CODE):] if config.WA_NUMBER.startswith(config.COUNTRY_CODE) else config.WA_NUMBER)}</span><br>طابعة {E(config.MASJID_NAME)} — وقف لله تعالى</div></div>"""
    return page("ملصق الطابعة", b, bare=True)


def me_login(msg="", phone="", step=1):
    f1 = f"""<form method="post" action="/me/send" class="row"><input name="phone" inputmode="numeric" placeholder="رقم هاتفك (مثال 9xxxxxxx)" value="{E(phone)}" required>
<button class="btn g s">أرسل الرمز على واتساب</button></form>"""
    f2 = f"""<form method="post" action="/me/verify" class="row"><input type="hidden" name="phone" value="{E(phone)}">
<input name="code" inputmode="numeric" autocomplete="one-time-code" placeholder="الرمز (6 أرقام)" required autofocus><button class="btn g s">دخول</button></form>
<p class="sm"><a href="/me">تغيير الرقم</a></p>"""
    b = f"""<h2>حسابي</h2><div class="card"><p>ادخل برقم هاتفك لترى سجل طباعتك والمتبقي لك اليوم.</p>
{f'<p class="pill warn">{E(msg)}</p>' if msg else ''}{f2 if step == 2 else f1}
<p class="sm mut">يصلك رمز دخول على واتساب. الحساب يُنشأ تلقائياً عند أول ملف ترسله للطباعة.</p></div>"""
    return page("حسابي", b, "me")


def me_page(c, phone):
    u = c.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
    lim = u["daily_pages"] if u and u["daily_pages"] is not None else config.DAILY_PAGES
    used = db.pages_today(c, phone, day_start())
    r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(pages*copies),0) p, COALESCE(SUM(pages*copies*(CASE WHEN color=1 THEN ? ELSE ? END)),0) cost FROM jobs WHERE phone=? AND status='done'",
                  (config.COST_COLOR, config.COST_BW, phone)).fetchone()
    rows = "".join(f"<tr><td>{fmt(j['created_at'])}</td><td>{E((j['filename'] or '')[:30])}</td><td>{j['pages'] or '—'}</td><td>{j['copies'] or '—'}</td>"
                   f"<td>{'ملوّن' if j['color'] else 'أسود'}</td><td>{ST.get(j['status'], j['status'])}</td></tr>"
                   for j in c.execute("SELECT * FROM jobs WHERE phone=? AND status<>'rejected' ORDER BY id DESC LIMIT 100", (phone,)))
    b = f"""<h2>أهلاً {E((u and u['name']) or '')} 🌿</h2><div class="grid">
<div class="card stat"><b>{r['p']:,}</b><span>صفحة طبعتَها</span></div><div class="card stat"><b>{r['n']:,}</b><span>طلب</span></div>
<div class="card stat"><b>{max(lim - used, 0)}</b><span>المتبقي لك اليوم من {lim}</span></div>
<div class="card stat"><b>{omr(r['cost'])}</b><span>تحمّلها الوقف عنك</span></div></div>
<h2>سجل طباعتك</h2><div class="wrap"><table><tr><th>الوقت</th><th>الملف</th><th>صفحات</th><th>نسخ</th><th>اللون</th><th>الحالة</th></tr>
{rows or '<tr><td colspan="6" class="mut">لا طلبات بعد.</td></tr>'}</table></div>
<p style="margin-top:16px" class="row"><a class="btn s" href="{wa_link()}">اطبع الآن</a> <a class="btn g s" href="/waqf">ردّ الجميل: ادعم الوقف</a> <a class="btn o s" href="/me/logout">خروج</a></p>"""
    return page("حسابي", b, "me")


def poster(c):
    link = wa_link()
    num = config.WA_NUMBER[len(config.COUNTRY_CODE):] if config.WA_NUMBER.startswith(config.COUNTRY_CODE) else config.WA_NUMBER
    b = f"""<style>@page{{size:A4;margin:0}}body{{background:#fff}}.a4{{width:210mm;min-height:296mm;margin:0 auto;padding:16mm 16mm 10mm;text-align:center;display:flex;flex-direction:column;border:3mm solid #14532d}}
.a4 h1{{font-size:44pt;margin:0;color:#14532d}}.a4 .sub{{font-size:19pt;margin:2mm 0 8mm;color:#444}}.qr{{margin:0 auto;padding:5mm;border:1.2mm solid #14532d;border-radius:6mm;display:inline-block}}
.num{{font-size:34pt;font-weight:700;direction:ltr;margin:5mm 0 2mm;color:#14532d;letter-spacing:1px}}.ps{{display:flex;gap:5mm;margin:8mm 0 6mm;text-align:center}}
.ps div{{flex:1;border:.6mm solid #cfd8d0;border-radius:5mm;padding:5mm 3mm;font-size:14pt}}.ps b{{display:block;font-size:26pt;color:#b08d3c}}
.ft{{margin-top:auto;font-size:13pt;color:#555;border-top:.5mm dashed #bbb;padding-top:5mm}}.np{{text-align:center;padding:12px}}@media print{{.np{{display:none}}html,body{{margin:0;padding:0}}.a4{{width:186mm;height:271mm;min-height:0;margin:13mm auto 0;padding:9mm 12mm 7mm;overflow:hidden;page-break-after:avoid}}.a4 h1{{font-size:38pt}}.a4 .sub{{margin-bottom:5mm}}.ps{{margin:6mm 0 4mm}}.num{{margin:3mm 0 1mm}}}}</style>
<div class="np"><button class="btn g s" onclick="print()">اطبع الملصق</button></div>
<div class="a4"><h1>🖨️ اطبع مجاناً</h1><div class="sub">طابعة وقفية في {E(config.MASJID_NAME)}</div>
<div><div class="qr">{qr_svg(link, 300)}</div></div><div style="font-size:15pt;margin-top:4mm">امسح الرمز بكاميرا هاتفك، أو راسل على واتساب:</div><div class="num">{E(num)}</div>
<div class="ps"><div><b>١</b>أرسل ملف PDF<br>أو Word أو صورة</div><div><b>٢</b>اكتب عدد النسخ<br>واختر اللون</div><div><b>٣</b>{'امسح رمز الطابعة<br>واستلم أوراقك' if config.HOLD else 'استلم أوراقك<br>من هنا'}</div></div>
<div style="font-size:13pt;color:#444">الحد اليومي {config.DAILY_PAGES} صفحة لكل شخص · اطبع قدر حاجتك؛ فالورق والحبر من مال الوقف</div>
<div class="ft">وقف لله تعالى — لا تنسَ الواقف من دعائك{('<br>' + E(config.WAQIF_LINE)) if config.WAQIF_LINE else ''}<br><span style="direction:ltr;display:inline-block">{E(config.SITE_URL.replace('https://', ''))}</span></div></div>"""
    return page("ملصق", b, bare=True)


# ---------- لوحة المشرف ----------
def bars(data, color="#1f7a45", h=120):
    if not data:
        return '<span class="mut sm">لا بيانات.</span>'
    mx = max(v for _, v in data) or 1
    w = 100 / len(data)
    out = f'<svg viewBox="0 0 100 {h / 4 + 8}" preserveAspectRatio="none" style="width:100%;height:{h}px">'
    for i, (_, v) in enumerate(data):
        bh = v / mx * (h / 4)
        out += f'<rect x="{i * w + w * .15:.2f}" y="{h / 4 - bh:.2f}" width="{w * .7:.2f}" height="{max(bh, .3):.2f}" rx=".6" fill="{color}"><title>{v}</title></rect>'
    out += "</svg><div class='row sp sm mut' style='direction:ltr'>" + f"<span>{E(str(data[0][0]))}</span><span>الأعلى: {mx}</span><span>{E(str(data[-1][0]))}</span></div>"
    return out


def admin(c, tab):
    tabs = [("overview", "نظرة عامة"), ("users", "المستخدمون"), ("jobs", "الطلبات"), ("ledger", "السجل المالي"), ("requests", "طلبات المساجد"), ("settings", "الإعدادات")]
    b = '<div class="tabs">' + "".join(f'<a class="btn s {"g" if k == tab else "o"}" href="/admin?t={k}">{t}</a>' for k, t in tabs) + \
        '<a class="btn s o" href="/poster" target="_blank">ملصق الإعلان</a><a class="btn s o" href="/admin/sticker" target="_blank">ملصق الطابعة</a></div>'
    if tab == "overview":
        ps, m = printer_state(c), money(c)
        days = []
        for i in range(13, -1, -1):
            d0 = day_start() - i * 86400
            v = c.execute("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE status='done' AND created_at>=? AND created_at<?", (d0, d0 + 86400)).fetchone()[0]
            days.append((fmt(d0, "%d/%m"), v))
        hours = [0] * 24
        for r in c.execute("SELECT created_at t, pages*copies p FROM jobs WHERE status='done'"):
            hours[datetime.datetime.fromtimestamp(r["t"], TZ).hour] += r["p"]
        ink = " · ".join(f"{n} {l}%" for n, _, l in ps["ink"]) or "—"
        pend = c.execute("SELECT COUNT(*) FROM jobs WHERE status IN('queued','printing','awaiting_copies')").fetchone()[0]
        fails = c.execute("SELECT COUNT(*) FROM jobs WHERE status='failed' AND created_at>=?", (time.time() - 7 * 86400,)).fetchone()[0]
        b += stat_cards(totals(c), up=False) + f"""<h2>الطابعة</h2><div class="card"><span class="pill {ps['cls']}">● {ps['text']}</span>
<span class="sm mut"> آخر قراءة {ago(ps['seen']) if ps['seen'] else '—'} · {E(ps['reasons'] or '—')}</span><br><span class="sm">الأحبار: {ink}</span><br>
<span class="sm">طلبات جارية: {pend} · فشل خلال أسبوع: {fails} · رصيد الوقف: {omr(m['bal'])} · كلفة ما طُبع: {omr(m['cost'])}</span></div>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))"><div><h2>الصفحات يومياً (14 يوماً)</h2><div class="card">{bars(days)}</div></div>
<div><h2>ساعات الذروة</h2><div class="card">{bars([(f'{h}:00', v) for h, v in enumerate(hours)], '#b08d3c')}</div></div></div>"""
    elif tab == "users":
        b += '<div class="wrap"><table><tr><th>الاسم</th><th>الهاتف</th><th>طلبات</th><th>صفحات</th><th>ملوّنة</th><th>آخر طلب</th><th>الحد اليومي</th><th>الاستلام</th><th>الحدود</th><th></th></tr>'
        for u in c.execute("""SELECT u.*, COUNT(j.id) n, COALESCE(SUM(j.pages*j.copies),0) p, COALESCE(SUM(CASE WHEN j.color=1 THEN j.pages*j.copies END),0) cp, MAX(j.created_at) last
                              FROM users u LEFT JOIN jobs j ON j.phone=u.phone AND j.status='done' GROUP BY u.phone ORDER BY p DESC LIMIT 1000"""):
            lim = u["daily_pages"] if u["daily_pages"] is not None else config.DAILY_PAGES
            b += f"""<tr><td>{E(u['name'] or '—')}</td><td dir="ltr">{E(u['phone'])}</td><td>{u['n']}</td><td>{u['p']}</td><td>{u['cp']}</td><td>{fmt(u['last'])}</td>
<td><form class="i" method="post" action="/admin/limit"><input type="hidden" name="phone" value="{E(u['phone'])}"><input name="n" value="{lim}" size="3"> <button class="btn o s">حفظ</button></form></td>
<td><form class="i" method="post" action="/admin/direct"><input type="hidden" name="phone" value="{E(u['phone'])}"><input type="hidden" name="v" value="{0 if u['direct'] else 1}">
<button class="btn s {'g' if u['direct'] else 'o'}" title="اضغط للتبديل">{'مباشر بلا حضور' if u['direct'] else 'عند الحضور'}</button></form></td>
<td><form class="i" method="post" action="/admin/unlimited"><input type="hidden" name="phone" value="{E(u['phone'])}"><input type="hidden" name="v" value="{0 if u['unlimited'] else 1}">
<button class="btn s {'g' if u['unlimited'] else 'o'}" title="اضغط للتبديل">{'بلا حدود' if u['unlimited'] else 'بحدود'}</button></form></td>
<td><form class="i" method="post" action="/admin/block"><input type="hidden" name="phone" value="{E(u['phone'])}"><input type="hidden" name="v" value="{0 if u['blocked'] else 1}">
<button class="btn s {'g' if u['blocked'] else 'o'}">{'فك الحظر' if u['blocked'] else 'حظر'}</button></form></td></tr>"""
        b += "</table></div>"
    elif tab == "jobs":
        b += '<div class="wrap"><table><tr><th>#</th><th>الوقت</th><th>الاسم</th><th>الهاتف</th><th>الملف</th><th>صفحات</th><th>نسخ</th><th>اللون</th><th>الحالة</th></tr>'
        for j in c.execute("SELECT j.*, u.name FROM jobs j LEFT JOIN users u ON u.phone=j.phone ORDER BY j.id DESC LIMIT 300"):
            cls = {"done": "ok", "failed": "bad", "rejected": "bad"}.get(j["status"], "mut")
            b += f"""<tr><td>{j['id']}</td><td>{fmt(j['created_at'])}</td><td>{E(j['name'] or '—')}</td><td dir="ltr">{E(j['phone'])}</td><td>{E((j['filename'] or '')[:34])}</td>
<td>{j['pages'] or '—'}</td><td>{j['copies'] or '—'}</td><td>{'ملوّن' if j['color'] else 'أسود'}{' · وجهان' if j['sides'] == 'duplex' else ''}</td>
<td class="{cls}">{ST.get(j['status'], j['status'])}{(' — ' + E(j['error'][:40])) if j['error'] else ''}</td></tr>"""
        b += "</table></div>"
    elif tab == "ledger":
        m = money(c)
        b += f"""<div class="grid"><div class="card stat"><b>{omr(m['don'])}</b><span>المساهمات</span></div><div class="card stat"><b>{omr(m['exp'])}</b><span>المصروفات</span></div>
<div class="card stat"><b>{omr(m['bal'])}</b><span>الرصيد</span></div></div>
<h2>قيد جديد</h2><div class="card"><form method="post" action="/admin/ledger/add" class="row">
<select name="kind"><option value="donation">مساهمة</option><option value="expense">مصروف</option></select>
<input name="title" placeholder="البيان (مثال: فاعل خير / رزمة ورق)" required size="26"><input name="amount" placeholder="المبلغ بالريال" inputmode="decimal" required size="10">
<input name="date" type="date" value="{now():%Y-%m-%d}"><label class="sm"><input type="checkbox" name="public" checked> يظهر للعامة</label><button class="btn g s">إضافة</button></form>
<p class="sm mut">اسم المساهم يظهر كما تكتبه؛ اكتب «فاعل خير» لمن لا يريد ذكر اسمه.</p></div>
<h2>القيود</h2><div class="wrap"><table><tr><th>التاريخ</th><th>النوع</th><th>البيان</th><th>المبلغ</th><th>عام</th><th></th></tr>"""
        for r in c.execute("SELECT * FROM ledger ORDER BY ts DESC LIMIT 500"):
            void = r["deleted_at"] is not None
            b += f"""<tr style="{'opacity:.45;text-decoration:line-through' if void else ''}"><td>{fmt(r['ts'], '%d/%m/%Y')}</td><td>{'مساهمة' if r['kind'] == 'donation' else 'مصروف'}</td>
<td>{E(r['title'])}</td><td>{omr(r['amount'])}</td><td>{'نعم' if r['public'] else 'لا'}</td><td>{'ملغى' if void else f'<form class="i" method="post" action="/admin/ledger/void"><input type="hidden" name="id" value="{r["id"]}"><button class="btn o s">إلغاء القيد</button></form>'}</td></tr>"""
        b += "</table></div>"
    elif tab == "requests":
        b += '<div class="wrap"><table><tr><th>التاريخ</th><th>الاسم</th><th>الهاتف</th><th>المسجد</th><th>المنطقة</th><th>ملاحظات</th></tr>'
        rows = c.execute("SELECT * FROM requests ORDER BY id DESC LIMIT 300").fetchall()
        for r in rows:
            b += f"<tr><td>{fmt(r['ts'], '%d/%m/%Y')}</td><td>{E(r['name'] or '')}</td><td dir='ltr'>{E(r['phone'] or '')}</td><td>{E(r['masjid'] or '')}</td><td>{E(r['place'] or '')}</td><td style='white-space:normal'>{E(r['note'] or '')}</td></tr>"
        b += ("" if rows else '<tr><td colspan="6" class="mut">لا طلبات بعد.</td></tr>') + "</table></div>"
    elif tab == "settings":
        b += '<div class="card"><form method="post" action="/admin/settings"><div class="f">'
        for k, (typ, label) in settings.FIELDS.items():
            v = getattr(config, k)
            if typ is bool:
                inp = f'<select name="{k}"><option value="1" {"selected" if v else ""}>نعم</option><option value="0" {"" if v else "selected"}>لا</option></select>'
            elif k in ("WAQF_TERMS", "DONATE_TEXT", "ABOUT_TEXT"):
                inp = f'<textarea name="{k}">{E(str(v))}</textarea>'
            else:
                inp = f'<input name="{k}" value="{E(str(v))}" {"inputmode=numeric size=8" if typ is int else "size=34"}>'
            b += f"<label>{E(label)}</label><div>{inp}</div>"
        b += '</div><p><button class="btn g s">حفظ الإعدادات</button></p></form></div><p class="sm mut">التغييرات تسري على البوت خلال ثوانٍ.</p>'
    return page("لوحة المشرف", b)


# ---------- الخادم ----------
def norm_phone(p):
    d = re.sub(r"\D", "", (p or "").translate(AR))
    return config.COUNTRY_CODE + d if len(d) == config.LOCAL_DIGITS else d


JOIN_SEEN = {}


class H(BaseHTTPRequestHandler):
    server_version = "waqf"

    def log_message(self, *a):
        pass

    def out(self, code, body="", ctype="text/html; charset=utf-8", extra=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin", "Cache-Control": "no-store"}.items():
            self.send_header(k, v)
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, to, extra=None):
        self.out(303, "", extra=[("Location", to)] + (extra or []))

    def authed(self):
        try:
            u, p = base64.b64decode(self.headers.get("Authorization", "").split(" ", 1)[1]).decode().split(":", 1)
        except Exception:
            u = p = ""
        if hmac.compare_digest(u.encode(), ADMIN_USER.encode()) and hmac.compare_digest(p.encode(), PASSWORD.encode()):
            return True
        time.sleep(1)
        self.out(401, "auth", extra=[("WWW-Authenticate", 'Basic realm="waqf-print"')])
        return False

    def session(self, c):
        m = re.search(r"(?:^|;\s*)s=([A-Za-z0-9_-]{20,})", self.headers.get("Cookie", ""))
        if not m:
            return None
        r = c.execute("SELECT phone FROM sessions WHERE token=? AND expires>?", (m.group(1), time.time())).fetchone()
        return r["phone"] if r else None

    def cookie(self, token, age):
        sec = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return ("Set-Cookie", f"s={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax{sec}")

    def form(self):
        n = min(int(self.headers.get("Content-Length") or 0), 8000)
        return dict(urllib.parse.parse_qsl(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True))

    def same_origin(self):
        o = self.headers.get("Origin") or self.headers.get("Referer") or ""
        return not o or urllib.parse.urlparse(o).netloc == self.headers.get("Host", "")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        c = db.connect()
        try:
            settings.apply(c)
            if u.path.startswith("/static/"):
                name = os.path.basename(u.path)
                fp = os.path.join(config.DIR, "static", name)
                if re.fullmatch(r"[a-z0-9_-]+\.(jpg|png|svg|ico)", name) and os.path.isfile(fp):
                    data = open(fp, "rb").read()
                    self.send_response(200)
                    self.send_header("Content-Type", {"jpg": "image/jpeg", "png": "image/png", "svg": "image/svg+xml", "ico": "image/x-icon"}[name.rsplit(".", 1)[1]])
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "public, max-age=604800")
                    self.end_headers(); self.wfile.write(data)
                else:
                    self.out(404, "not found")
            elif u.path == "/":
                self.out(200, home(c))
            elif u.path == "/waqf":
                self.out(200, waqf(c))
            elif u.path == "/stats":
                self.out(200, stats_page(c))
            elif u.path == "/about":
                self.out(200, about(c))
            elif u.path == "/privacy":
                self.out(200, privacy(c))
            elif u.path == "/join":
                self.out(200, join_page())
            elif u.path == "/admin/sticker":
                if self.authed():
                    self.out(200, sticker(c))
            elif u.path == "/me":
                ph = self.session(c)
                self.out(200, me_page(c, ph) if ph else me_login())
            elif u.path == "/me/logout":
                self.redirect("/me", [self.cookie("x", 0)])
            elif u.path == "/poster":
                self.out(200, poster(c))
            elif u.path == "/api/stats":
                self.out(200, json.dumps(totals(c)), "application/json")
            elif u.path == "/admin":
                if self.authed():
                    self.out(200, admin(c, q.get("t", "overview")))
            else:
                self.out(404, page("غير موجود", '<h2>الصفحة غير موجودة</h2><p><a href="/">العودة للرئيسية</a></p>'))
        except Exception as ex:
            self.out(500, "error")
            print("ERR", repr(ex), file=sys.stderr, flush=True)
        finally:
            c.close()

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self.same_origin():
            return self.out(403, "forbidden")
        c = db.connect()
        try:
            settings.apply(c)
            if path == "/me/send":
                f = self.form(); ph = norm_phone(f.get("phone"))
                u = c.execute("SELECT blocked FROM users WHERE phone=?", (ph,)).fetchone()
                o = c.execute("SELECT sent_at FROM otps WHERE phone=?", (ph,)).fetchone()
                if u and not u["blocked"] and not (o and time.time() - o["sent_at"] < 60):      # للمسجَّلين فقط، ومرة كل دقيقة
                    code = f"{secrets.randbelow(1000000):06d}"
                    c.execute("INSERT INTO otps(phone,code,expires,tries,sent_at) VALUES(?,?,?,0,?) ON CONFLICT(phone) DO UPDATE SET code=excluded.code, expires=excluded.expires, tries=0, sent_at=excluded.sent_at",
                              (ph, code, time.time() + 600, time.time()))
                    c.commit()
                    try:
                        wa.send(ph, f"*رمز الدخول إلى حسابك*\n\n> *{code}*\n> صالح 10 دقائق. لا تشاركه مع أحد.\n\n{wa.SIG}")
                    except Exception as ex:
                        print("OTP send", repr(ex), file=sys.stderr, flush=True)
                # الرد واحد في كل الحالات حتى لا يُكشف من هو مسجَّل
                self.out(200, me_login("إن كان رقمك مسجَّلاً فسيصلك الرمز على واتساب خلال لحظات.", ph, 2))
            elif path == "/me/verify":
                f = self.form(); ph = norm_phone(f.get("phone")); code = re.sub(r"\D", "", f.get("code", "").translate(AR))
                o = c.execute("SELECT * FROM otps WHERE phone=?", (ph,)).fetchone()
                if o and o["tries"] < 5 and o["expires"] > time.time() and hmac.compare_digest(o["code"], code):
                    tok = secrets.token_urlsafe(32)
                    c.execute("INSERT INTO sessions(token,phone,created,expires) VALUES(?,?,?,?)", (tok, ph, time.time(), time.time() + 30 * 86400))
                    c.execute("UPDATE otps SET expires=0 WHERE phone=?", (ph,))
                    c.commit()
                    self.redirect("/me", [self.cookie(tok, 30 * 86400)])
                else:
                    if o:
                        c.execute("UPDATE otps SET tries=tries+1 WHERE phone=?", (ph,)); c.commit()
                    time.sleep(1)
                    self.out(200, me_login("الرمز غير صحيح أو انتهت صلاحيته.", ph, 2))
            elif path == "/join":
                f = self.form(); ip = self.headers.get("X-Real-IP") or self.client_address[0]
                ok = not f.get("website") and f.get("name", "").strip() and f.get("masjid", "").strip() and len(norm_phone(f.get("phone"))) >= 8
                if ok and time.time() - JOIN_SEEN.get(ip, 0) > 300:
                    JOIN_SEEN[ip] = time.time()
                    c.execute("INSERT INTO requests(ts,name,phone,masjid,place,note) VALUES(?,?,?,?,?,?)",
                              (time.time(), f["name"].strip()[:60], norm_phone(f["phone"])[:16], f["masjid"].strip()[:80], f.get("place", "").strip()[:80], f.get("note", "").strip()[:500]))
                    c.commit()
                    try:
                        for a_ in config.ADMINS:
                            wa.send(a_, f"*🕌 طلب طابعة لمسجد جديد*\n\n> المسجد: {f['masjid'].strip()[:80]}\n> المنطقة: {f.get('place', '').strip()[:80] or '—'}\n> الاسم: {f['name'].strip()[:60]}\n> الهاتف: {norm_phone(f['phone'])[:16]}\n\n{wa.SIG}")
                    except Exception as ex:
                        print("join notify", repr(ex), file=sys.stderr, flush=True)
                self.out(200, join_page("وصل طلبك، وسنتواصل معك قريباً بإذن الله." if ok else "") if ok else join_page())
            elif path.startswith("/admin/"):
                if not self.authed():
                    return
                f = self.form(); phone = f.get("phone", ""); back = "overview"
                if path == "/admin/block":
                    c.execute("UPDATE users SET blocked=? WHERE phone=?", (1 if f.get("v") == "1" else 0, phone))
                    db.event(c, "block" if f.get("v") == "1" else "unblock", phone); back = "users"
                elif path == "/admin/unlimited":
                    c.execute("UPDATE users SET unlimited=? WHERE phone=?", (1 if f.get("v") == "1" else 0, phone))
                    db.event(c, "unlimited_on" if f.get("v") == "1" else "unlimited_off", phone); back = "users"
                elif path == "/admin/direct":
                    c.execute("UPDATE users SET direct=? WHERE phone=?", (1 if f.get("v") == "1" else 0, phone))
                    db.event(c, "direct_on" if f.get("v") == "1" else "direct_off", phone); back = "users"
                elif path == "/admin/limit" and f.get("n", "").isdigit():
                    c.execute("UPDATE users SET daily_pages=? WHERE phone=?", (min(int(f["n"]), 1000), phone))
                    db.event(c, "limit_set", phone, detail=f["n"]); back = "users"
                elif path == "/admin/ledger/add":
                    back = "ledger"
                    try:
                        amt = round(float(f.get("amount", "").translate(AR).replace(",", ".")) * 1000)
                        ts = datetime.datetime.strptime(f.get("date") or f"{now():%Y-%m-%d}", "%Y-%m-%d").replace(tzinfo=TZ, hour=12).timestamp()
                    except ValueError:
                        amt = 0
                    if amt > 0 and f.get("kind") in ("donation", "expense") and f.get("title", "").strip():
                        c.execute("INSERT INTO ledger(ts,kind,amount,title,public) VALUES(?,?,?,?,?)", (ts, f["kind"], amt, f["title"].strip()[:120], 1 if f.get("public") else 0))
                        db.event(c, "ledger_add", detail=f"{f['kind']} {amt} {f['title'][:60]}")
                elif path == "/admin/ledger/void" and f.get("id", "").isdigit():
                    c.execute("UPDATE ledger SET deleted_at=? WHERE id=? AND deleted_at IS NULL", (time.time(), int(f["id"])))
                    db.event(c, "ledger_void", detail=f["id"]); back = "ledger"
                elif path == "/admin/settings":
                    back = "settings"
                    for k, (typ, _) in settings.FIELDS.items():
                        if k in f and (typ is not int or f[k].translate(AR).strip().isdigit()):
                            settings.save(c, k, f[k].translate(AR) if typ is int else f[k])
                    db.event(c, "settings")
                c.commit()
                self.redirect(f"/admin?t={back}")
            else:
                self.out(404, "not found")
        except Exception as ex:
            self.out(500, "error")
            print("ERR", repr(ex), file=sys.stderr, flush=True)
        finally:
            c.close()


if __name__ == "__main__":
    import threading
    # 127.0.0.1 للمضيف + بوابة شبكة حاوية NPM (لا 0.0.0.0: المنفذ لا يُفتح على الإنترنت)
    for ip in getattr(config, "WEB_BIND", ["127.0.0.1"])[1:]:
        def serve(ip=ip):
            while True:
                try:
                    ThreadingHTTPServer((ip, getattr(config, "WEB_PORT", 8097)), H).serve_forever()
                except OSError:
                    time.sleep(15)
        threading.Thread(target=serve, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", getattr(config, "WEB_PORT", 8097)), H).serve_forever()
