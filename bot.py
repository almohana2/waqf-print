#!/usr/bin/env python3
"""بوت وقف الطباعة: ملف على واتساب ← «كم نسخة؟» ← طباعة ← إحصائيات.

cron كل دقيقة؛ التشغيلة الواحدة تستطلع كل 4 ثوانٍ لمدة ~55 ث (رد شبه فوري بلا webhook).
  bot.py            تشغيل عادي          bot.py --once   دورة واحدة
  bot.py --dry      معاينة بلا إرسال ولا طباعة
PAUSE في المجلد = إيقاف فوري.
"""
import datetime, fcntl, json, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wa, config, db, printer, settings

DRY = "--dry" in sys.argv
ONCE = "--once" in sys.argv or DRY
wa.DEVICE = config.WA_DEVICE
log = wa.Logger(f"{config.DIR}/bot.log", DRY)
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
CANCEL = re.compile(r"^\s*(إلغاء|الغاء|الغ|إلغ|لا|cancel|0)\s*$", re.I)
STATS = re.compile(r"رصيد|احصائ|إحصائ|كم طبعت|stats", re.I)
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
OFFICE_EXT = {".doc", ".docx", ".rtf", ".odt", ".txt", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"}
LO_HOME = f"{config.DIR}/data/lo-home"          # انسخ deploy/fontconfig/fonts.conf إلى data/lo-home/.config/fontconfig/
BIG_PAGES = 20                                   # من هذا الحد: إشعار «جاري» و«اكتملت»


def say(to, text, reply_to=None):
    text = text.rstrip() + "\n\n" + wa.SIG
    if DRY:
        print(f"---- → {to}\n{text}\n----")
        return True
    try:
        return wa.send(to, text, reply_to=reply_to)
    except Exception as ex:
        log(f"⚠️ فشل الإرسال إلى {to}: {ex!r}")
        return False


def day_start():
    n = wa.now()
    return n.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def limit_for(c, phone):
    r = c.execute("SELECT daily_pages FROM users WHERE phone=?", (phone,)).fetchone()
    return (r["daily_pages"] if r and r["daily_pages"] is not None else config.DAILY_PAGES)


def unlimited(c, phone):
    r = c.execute("SELECT unlimited FROM users WHERE phone=?", (phone,)).fetchone()
    return bool(r and r["unlimited"])


def pdf_pages(path):
    r = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None, ("محمي بكلمة مرور" if "ncrypt" in r.stderr or "assword" in r.stderr else "تالف أو غير مقروء")
    if re.search(r"^Encrypted:\s+yes", r.stdout, re.M) and "print:no" in r.stdout:
        return None, "محمي من الطباعة"
    m = re.search(r"^Pages:\s+(\d+)", r.stdout, re.M)
    return (int(m.group(1)), None) if m else (None, "غير مقروء")


def img_pdf(src, dst, landscape=False):
    """صورة → PDF بمقاس A4 (بالطول أو بالعرض)."""
    size = "A4^T" if landscape else "A4"
    args = [sys.executable, "-m", "img2pdf", "--pagesize", size, "--fit", "shrink", "--border", "1cm", "-o", dst]
    r = subprocess.run(args + [src], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:                          # صور بقناة ألفا وغيرها: مرّرها عبر PIL أولاً
        try:
            from PIL import Image
            Image.open(src).convert("RGB").save(src + ".jpg", "JPEG", quality=92)
            r = subprocess.run(args + [src + ".jpg"], capture_output=True, text=True, timeout=60)
        except Exception:
            pass
    return r.returncode == 0 and os.path.exists(dst)


def office_pdf(src):
    """Word/Excel/PowerPoint → PDF عبر LibreOffice (بلا واجهة)."""
    out = os.path.dirname(src)
    dst = os.path.splitext(src)[0] + ".pdf"
    env = dict(os.environ, HOME=LO_HOME)
    try:
        subprocess.run(["soffice", "--headless", "--norestore", "--convert-to", "pdf", "--outdir", out, src], capture_output=True, timeout=240, env=env)
    except subprocess.TimeoutExpired:
        return False
    return os.path.exists(dst) and os.path.getsize(dst) > 0


def to_pdf(src):
    """يعيد (مسار PDF، خطأ، الاتجاه). PDF كما هو؛ الصور والمستندات تُحوَّل. اتجاه الصورة يُكتشف تلقائياً."""
    ext = os.path.splitext(src)[1].lower()
    if ext == ".pdf":
        return src, None, "pdf"
    dst = os.path.splitext(src)[0] + ".pdf"
    if ext in IMG_EXT:
        land = False
        try:
            from PIL import Image, ImageOps
            im = ImageOps.exif_transpose(Image.open(src))
            land = im.width > im.height * 1.05               # صورة عرضية ← ورقة بالعرض
            if ext not in (".jpg", ".jpeg", ".png"):           # صيغ لا يقبلها img2pdf مباشرة
                im.convert("RGB").save(src + ".jpg", "JPEG", quality=92); src = src + ".jpg"
        except Exception:
            pass
        return (dst, None, "landscape" if land else "portrait") if img_pdf(src, dst, landscape=land) else (None, "تعذّر تحويل الصورة", None)
    if ext in OFFICE_EXT:
        return (dst, None, "doc") if office_pdf(src) else (None, "تعذّر تحويل المستند", None)
    return None, "النوع غير مدعوم", None


# ---------- استقبال ----------
def on_media(c, phone, chat, m):
    if c.execute("SELECT 1 FROM jobs WHERE msg_id=?", (m["id"],)).fetchone():
        return False
    fname = m.get("filename") or ("صورة" if m.get("media_type") == "image" else "ملف")
    now = time.time()

    def reject(why, text):
        c.execute("INSERT INTO jobs(phone,msg_id,filename,status,error,created_at) VALUES(?,?,?,?,?,?)", (phone, m["id"], fname, "rejected", why, now))
        db.event(c, "rejected", phone, detail=f"{fname}: {why}")
        say(chat, text, reply_to=m["id"])
        log(f"🚫 {phone} {fname}: {why}")
        return False

    if config.PAUSED:
        return reject("الخدمة موقوفة", "*الخدمة متوقفة مؤقتاً*\n\n> نعتذر، الطابعة غير متاحة الآن.\n> حاول لاحقاً بإذن الله.")
    if m.get("media_type") not in ("document", "image"):
        return reject("نوع وسائط", "*لا أستطيع طباعة هذا*\n\n> أرسل ملف *PDF* أو *Word* أو *صورة* فقط.")
    try:
        src = wa.download(m, chat, config.FILES) if not DRY else None
    except Exception as ex:
        return reject(f"تنزيل: {ex!r}"[:200], "*تعذّر استلام الملف*\n\n> أعد إرساله من فضلك.")
    if DRY:
        return False
    pdf, err, orient = to_pdf(src)
    if err == "تعذّر تحويل المستند":
        return reject(err, "*تعذّر فتح المستند*\n\n> لم أستطع تحويل هذا الملف.\n> احفظه بصيغة *PDF* ثم أرسله.")
    if err:
        return reject(err, "*هذا النوع غير مدعوم*\n\n> أرسل ملف *PDF* أو *Word* أو *صورة*.")
    pages, err = pdf_pages(pdf)
    if err:
        return reject(err, f"*تعذّر فتح الملف*\n\n> الملف {err}.\n> أرسل نسخة أخرى منه.")
    if pages > config.MAX_PAGES_FILE and not unlimited(c, phone):
        return reject(f"{pages} صفحة", f"*الملف كبير*\n\n> فيه *{pages}* صفحة، والحد الأقصى للملف *{config.MAX_PAGES_FILE}* صفحة.")
    c.execute("INSERT INTO jobs(phone,msg_id,filename,path,src,orient,pages,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
              (phone, m["id"], fname, pdf, src if pdf != src else None, orient, pages, "awaiting_copies", now))
    db.event(c, "received", phone, detail=f"{fname} ({pages} ص)")
    log(f"📥 {phone} {fname}: {pages} صفحة")
    return True


def pending(c, phone):
    return c.execute("SELECT * FROM jobs WHERE phone=? AND status='awaiting_copies' ORDER BY id", (phone,)).fetchall()


def stage(js):
    """أي سؤال ننتظر جوابه: copies ← color ← orient (للصور فقط) ← None = جاهز."""
    if any(j["copies"] is None for j in js):
        return "copies"
    if config.COLOR_ALLOWED and any(j["color_set"] is None for j in js):
        return "color"
    if any(j["src"] and j["orient"] is None for j in js):
        return "orient"
    if any(j["orient"] in ("pdf", "doc", None) and not (j["src"] and j["orient"] is None) and j["pages"] > 1 and j["sides"] is None for j in js):
        return "sides"
    return None


def ask(c, phone, chat):
    """سؤال واحد في كل مرة، يجمع كل الملفات المعلّقة لهذا الرقم."""
    u = c.execute("SELECT name FROM users WHERE phone=?", (phone,)).fetchone()
    js = pending(c, phone)
    if not js:
        return
    if not u or not u["name"]:
        say(chat, f"*مرحباً بك في طابعة {config.MASJID_NAME}* 🖨️\n\n> وصل ملفك.\n> قبل الطباعة: *ما اسمك؟*\n> (مرة واحدة فقط)")
        return
    st = stage(js)
    if st == "copies":
        total = sum(j["pages"] for j in js)
        if len(js) == 1:
            head = f"> الملف فيه *{total}* صفحة." if total > 1 else "> الملف صفحة واحدة."
        else:
            head = f"> وصلت *{len(js)}* ملفات، مجموعها *{total}* صفحة."
        say(chat, f"*كم نسخة تريد؟*\n\n{head}\n> اكتب العدد فقط (من 1 إلى {config.MAX_COPIES}).\n> للإلغاء اكتب: إلغاء")
    elif st == "color":
        say(chat, "*أسود أم ملوّن؟*\n\n> *1* — أبيض وأسود\n> *2* — ملوّن\n\n> اكتب الرقم فقط.")
    elif st == "orient":
        say(chat, "*اتجاه الصورة على الورقة؟*\n\n> *1* — بالطول ▯\n> *2* — بالعرض ▭\n\n> اكتب الرقم فقط.")
    elif st == "sides":
        say(chat, "*وجه واحد أم وجهان؟*\n\n> *1* — على وجه واحد\n> *2* — على الوجهين (يوفّر ورق الوقف) 🌿\n\n> اكتب الرقم فقط.")
    else:
        direct = c.execute("SELECT direct FROM users WHERE phone=?", (phone,)).fetchone()["direct"]
        hold = config.HOLD and config.RELEASE_CODE and not direct
        c.execute("UPDATE jobs SET status=? WHERE phone=? AND status='awaiting_copies'", ("held" if hold else "queued", phone))
        tot = sum(j["pages"] * j["copies"] for j in js)
        db.event(c, "held" if hold else "queued", phone, detail=f"{len(js)} ملف = {tot} ص")
        if hold:
            say(chat, f"*طلبك جاهز* ✅\n\n> عند وصولك إلى {config.MASJID_NAME}، امسح الرمز الملصق على الطابعة.\n> أو أرسل هنا الرقم المكتوب عليها.\n> فتخرج أوراقك وأنت واقف عندها.\n\n> الطلب محفوظ {config.HOLD_HOURS} ساعة.")
        log(f"🧾 {phone}: {len(js)} ملف × {js[0]['copies']} نسخة = {tot} صفحة · {'ملوّن' if js[0]['color'] else 'أسود'}")


def norm(t):
    t = re.sub(r"[ً-ْـ]", "", t.translate(AR)).strip().lower()
    return t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")


def choice(t, one, two):
    """يعيد 1 أو 2 أو None من رد المستخدم (رقم أو كلمة)."""
    t = norm(t)
    if re.search(one, t) and not re.search(two, t):
        return 1
    if re.search(two, t):
        return 2
    m = re.fullmatch(r"\D*([12])\D*", t)
    return int(m.group(1)) if m else None


def on_text(c, phone, chat, m):
    t = (m.get("content") or "").strip()
    u = c.execute("SELECT * FROM users WHERE phone=?", (phone,)).fetchone()
    js = pending(c, phone)
    code = (config.RELEASE_CODE or "").strip()
    if code and re.search(rf"(?<!\d){re.escape(code)}(?!\d)", t.translate(AR)):      # مسح رمز الطابعة = حضور
        n = c.execute("SELECT COUNT(*) FROM jobs WHERE phone=? AND status='held'", (phone,)).fetchone()[0]
        if n:
            c.execute("UPDATE jobs SET status='queued' WHERE phone=? AND status='held'", (phone,))
            db.event(c, "released", phone, detail=f"{n} ملف")
            log(f"🔓 {phone}: حضر وأفرج عن {n} ملف")
        else:
            say(chat, "*لا يوجد طلب بانتظارك*\n\n> أرسل ملفك أولاً (PDF أو صورة)، وأجب عن الأسئلة.\n> ثم امسح رمز الطابعة.")
        return
    if js and (not u or not u["name"]):                       # ننتظر الاسم
        name = re.sub(r"\s+", " ", t)[:40]
        if len(name) < 2 or len(name.split()) > 5 or re.search(r"\d|اطبع|طباع|طبع|صور|ملف|نسخ|ورق|سلام|مرحب|لو سمحت|ممكن|\?|؟", name.translate(AR)):
            say(chat, "> اكتب اسمك من فضلك (مثال: أحمد بن سالم).")
            return
        c.execute("UPDATE users SET name=? WHERE phone=?", (name, phone))
        db.event(c, "registered", phone, detail=name)
        log(f"👤 {phone} = {name}")
        say(chat, f"> أهلاً *{name}* 🌿\n> (لتصحيح الاسم اكتب: اسمي ثم الاسم)")
        ask(c, phone, chat)
        return
    if js:
        if CANCEL.match(t):
            c.execute("UPDATE jobs SET status='cancelled' WHERE phone=? AND status='awaiting_copies'", (phone,))
            db.event(c, "cancelled", phone)
            say(chat, "*أُلغي الطلب*\n\n> لم يُطبع شيء.")
            return
        st = stage(js)
        if st == "copies":
            d = re.search(r"\d+", t.translate(AR))
            free = unlimited(c, phone)
            mx = 100 if free else config.MAX_COPIES
            if not d or not (1 <= int(d.group()) <= mx):
                say(chat, f"> اكتب عدد النسخ رقماً من 1 إلى {mx}، أو: إلغاء")
                return
            n = int(d.group())
            total = sum(j["pages"] for j in js) * n
            used, lim = db.pages_today(c, phone, day_start()), limit_for(c, phone)
            if used + total > lim and not free:
                left = max(lim - used, 0)
                say(chat, f"*تجاوزت الحد اليومي*\n\n> طلبك *{total}* صفحة، والمتبقي لك اليوم *{left}* من {lim}.\n> اكتب عدداً أقل، أو: إلغاء")
                db.event(c, "limit", phone, detail=f"{total}>{left}")
                return
            c.execute("UPDATE jobs SET copies=? WHERE phone=? AND status='awaiting_copies'", (n, phone))
        elif st == "color":
            k = choice(t, r"اسود|ابيض|عادي|بدون", r"ملون|الوان|لون")
            if not k:
                say(chat, "> اكتب *1* للأبيض والأسود أو *2* للملوّن، أو: إلغاء")
                return
            if k == 2:
                total = sum(j["pages"] * j["copies"] for j in js)
                used = c.execute("SELECT COALESCE(SUM(pages*copies),0) FROM jobs WHERE phone=? AND color=1 AND created_at>=? AND status IN('held','queued','printing','done')",
                                 (phone, day_start())).fetchone()[0]
                if used + total > config.COLOR_DAILY_PAGES and not unlimited(c, phone):
                    left = max(config.COLOR_DAILY_PAGES - used, 0)
                    say(chat, f"*تجاوزت حد الألوان*\n\n> طلبك *{total}* صفحة ملوّنة، والمتبقي لك اليوم *{left}* من {config.COLOR_DAILY_PAGES}.\n> اكتب *1* للطباعة بالأسود، أو: إلغاء")
                    return
            c.execute("UPDATE jobs SET color=?, color_set=1 WHERE phone=? AND status='awaiting_copies'", (k - 1, phone))
        elif st == "orient":
            k = choice(t, r"طول|عمودي|واقف", r"عرض|افقي|نايم")
            if not k:
                say(chat, "> اكتب *1* بالطول أو *2* بالعرض، أو: إلغاء")
                return
            for j in js:
                if j["src"] and j["orient"] is None:
                    o = "landscape" if k == 2 else "portrait"
                    if k == 2:
                        img_pdf(j["src"], j["path"], landscape=True)
                    c.execute("UPDATE jobs SET orient=? WHERE id=?", (o, j["id"]))
        elif st == "sides":
            k = choice(t, r"واحد|وجه$|مفرد", r"وجهين|وجهان|اثنين|الوجهين|جهتين")
            if not k:
                say(chat, "> اكتب *1* لوجه واحد أو *2* للوجهين، أو: إلغاء")
                return
            c.execute("UPDATE jobs SET sides=? WHERE phone=? AND status='awaiting_copies' AND pages>1 AND COALESCE(orient,'pdf') IN ('pdf','doc')", ("duplex" if k == 2 else "single", phone))
        ask(c, phone, chat)                                    # السؤال التالي، أو إلى الطابور
        return
    mname = re.match(r"^\s*(?:اسمي|الاسم)\s*[:：]?\s*(.{2,40})$", t)
    if mname:
        c.execute("UPDATE users SET name=? WHERE phone=?", (re.sub(r"\s+", " ", mname.group(1)).strip(), phone))
        db.event(c, "renamed", phone, detail=mname.group(1))
        say(chat, f"> تم. اسمك الآن: *{mname.group(1).strip()}*")
        return
    if re.search(r"مساهم|اساهم|أساهم|تبرع|أتبرع|ادعم|دعم الوقف|اكفل", t):
        how = "\n".join(f"> {x}" for x in config.DONATE_TEXT.splitlines() if x.strip())
        say(chat, "*جزاك الله خيراً* 🌿\n\n" + (how + "\n\n" if how else "") + "> سيتواصل معك القائم على الوقف قريباً.\n> كل ورقة تُطبع بمساهمتك صدقة جارية لك.")
        for a_ in config.ADMINS:
            if a_ != phone:
                say(a_, f"*🤲 راغب في المساهمة في وقف الطابعة*\n\n> الاسم: {(u and u['name']) or '—'}\n> الرقم: {phone}\n> رسالته: {t[:120]}")
        db.event(c, "donate_intent", phone, detail=t[:120])
        return
    if STATS.search(t):
        r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(pages*copies),0) p FROM jobs WHERE phone=? AND status='done'", (phone,)).fetchone()
        used, lim = db.pages_today(c, phone, day_start()), limit_for(c, phone)
        say(chat, f"*إحصائياتك*\n\n> طلبات مطبوعة: *{r['n']}*\n> مجموع الصفحات: *{r['p']}*\n> المتبقي لك اليوم: *{max(lim - used, 0)}* من {lim}")
        return
    last = float(db.kv_get(c, f"help:{phone}", 0))
    if time.time() - last > 600:                              # لا نكرر التعليمات
        db.kv_set(c, f"help:{phone}", time.time())
        say(chat, f"*طابعة {config.MASJID_NAME} — وقف خيري* 🖨️\n\n> أرسل هنا ملف *PDF* أو *Word* أو *صورة*.\n> أسألك عن عدد النسخ واللون.\n> ثم تستلم أوراقك من الطابعة في {config.MASJID_NAME}.\n\n> الحد اليومي: {config.DAILY_PAGES} صفحة.\n> لمعرفة ما طبعت اكتب: إحصائياتي")


def poll(c):
    if config.ALLOW:
        chats = [wa.jid(p) for p in config.ALLOW]
    else:
        since = float(db.kv_get(c, "chats_since", 0))
        chats = [x["jid"] for x in wa.chats(2) if str(x.get("jid", "")).endswith("@s.whatsapp.net")
                 and wa.ts(x.get("last_message_time") or "1970-01-01T00:00:00Z") > since - 120]
    first = db.kv_get(c, "start_ts")
    if first is None:                                         # أول تشغيل: لا نعالج القديم
        db.kv_set(c, "start_ts", time.time()); c.commit()
        log("▶️ أول تشغيل — المراقبة من الآن")
        return
    newest = time.time()
    for chat in chats:
        phone = wa.phone_of(chat)
        last = float(db.kv_get(c, f"last:{phone}", first))
        try:
            ms = wa.messages(chat, limit=30)
        except Exception as ex:
            log(f"⚠️ قراءة {phone}: {ex!r}")
            continue
        got_file, top = False, last
        for m in ms:
            t = wa.ts(m["timestamp"])
            if t <= last or m.get("is_from_me"):
                continue
            top = max(top, t)
            u = c.execute("SELECT blocked FROM users WHERE phone=?", (phone,)).fetchone()
            if not u:
                c.execute("INSERT INTO users(phone,created_at) VALUES(?,?)", (phone, time.time()))
            elif u["blocked"]:
                continue
            if m.get("media_type"):
                got_file |= bool(on_media(c, phone, chat, m))
            elif (m.get("content") or "").strip():
                on_text(c, phone, chat, m)
            c.commit()
        if got_file:
            ask(c, phone, chat)
        if top > last and not DRY:
            db.kv_set(c, f"last:{phone}", top)
        c.commit()
    db.kv_set(c, "chats_since", newest); c.commit()


# ---------- الطباعة ----------
SEND_DIR = f"{config.DIR}/data/send"


def send_result(c, j, name):
    """يبدأ إرسال الملف للطابعة في عملية خلفية، ويعيد نتيجتها حين تنتهي (None = ما زال يُرسل)."""
    os.makedirs(SEND_DIR, exist_ok=True)
    res, key = f"{SEND_DIR}/{j['id']}.json", f"sendpid:{j['id']}"
    pid = db.kv_get(c, key, "")
    if pid:
        try:
            if b"printer.py" in open(f"/proc/{pid}/cmdline", "rb").read():
                return None                                    # ما زال يُرسل
        except OSError:
            pass
        db.kv_set(c, key, "")
        try:
            r = json.loads(open(res).read().strip().splitlines()[-1])
        except Exception:
            r = {"error": "انقطع الإرسال قبل اكتماله"}
        try:
            os.remove(res)
        except OSError:
            pass
        c.commit()
        return r
    args = ["print", j["path"], j["copies"], "--color" if j["color"] else "--mono"] + (["--duplex"] if j["sides"] == "duplex" else []) + [name]
    db.kv_set(c, key, printer.spawn(res, *args))
    c.commit()
    return None


def work(c):
    if DRY:
        return
    for j in c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id").fetchall():
        name = f"waqf-{j['id']}-{j['phone'][-4:]}"
        big = j["pages"] * j["copies"] >= BIG_PAGES or (os.path.exists(j["path"]) and os.path.getsize(j["path"]) > 5e6)
        if j["error"] in ("offline", "sending"):               # محاولة سابقة: لا تُعد الإرسال إن كانت المهمة وصلت الطابعة
            act = [x for x in printer.call("jobs", timeout=40).get("jobs", []) if x.get("job-name") == name and x.get("job-state") in (3, 4, 5, 6)]
            if act:
                c.execute("UPDATE jobs SET status='printing', ipp_job=?, error=NULL WHERE id=?", (act[0]["job-id"], j["id"]))
                log(f"🖨️ #{j['id']} موجودة في الطابعة أصلاً (IPP {act[0]['job-id']})"); c.commit()
                continue
        if big and j["error"] != "sending":
            c.execute("UPDATE jobs SET error='sending' WHERE id=?", (j["id"],)); c.commit()
            say(j["phone"], f"*جاري إرسال ملفك للطابعة* ⏳\n\n> الملف كبير (*{j['pages'] * j['copies']}* صفحة)، فقد يأخذ دقائق.\n> أخبرك حين تنتهي الطباعة.")
        r = send_result(c, j, name)                            # الإرسال في الخلفية: لا يحجز البوت مهما كبر الملف
        if r is None:
            continue
        jid_, st = r.get("job-id"), r.get("_status", 0xFFFF)
        if jid_ and st < 0x0400:
            c.execute("UPDATE jobs SET status='printing', ipp_job=?, error=NULL WHERE id=?", (jid_, j["id"]))
            db.event(c, "printing", j["phone"], j["id"], f"ipp {jid_}")
            log(f"🖨️ #{j['id']} {j['phone']} → IPP {jid_} ({j['pages']}×{j['copies']})")
            if not c.execute("SELECT 1 FROM jobs WHERE phone=? AND status='queued' AND id<>?", (j["phone"], j["id"])).fetchone():
                batch = c.execute("SELECT pages, copies, color FROM jobs WHERE phone=? AND created_at>=? AND status='printing'", (j["phone"], time.time() - 3600)).fetchall()
                cost = max(round(sum(b["pages"] * b["copies"] * (config.COST_COLOR if b["color"] else config.COST_BW) for b in batch)), 1)
                say(j["phone"], f"*بدأت الطباعة* 🖨️\n\n> استلم أوراقك من الطابعة في {config.MASJID_NAME}.\n> كلفتها على الوقف نحو *{cost}* بيسة، وهي لك بلا مقابل.\n> لا تنسَ الواقف من دعائك.")
        else:
            err = str(r.get("error") or f"IPP 0x{st:04x}")[:200]
            offline = any(k in err for k in ("timed out", "refused", "unreachable", "No route", "OSError", "TimeoutError"))
            if offline:
                if j["error"] != "offline":                    # أبلغه مرة واحدة ثم انتظر عودة الطابعة
                    c.execute("UPDATE jobs SET error='offline' WHERE id=?", (j["id"],))
                    say(j["phone"], "*الطابعة غير متصلة الآن*\n\n> طلبك محفوظ.\n> سيُطبع تلقائياً فور عودتها.")
                    log(f"📴 #{j['id']} الطابعة غير متصلة: {err}")
                c.commit()
                break
            c.execute("UPDATE jobs SET status='failed', error=? WHERE id=?", (err, j["id"]))
            db.event(c, "failed", j["phone"], j["id"], err)
            say(j["phone"], "*تعذّرت الطباعة*\n\n> حدث خطأ في الطابعة.\n> أُبلغ المشرف، حاول لاحقاً.")
            for a in config.ADMINS:
                say(a, f"*⚠️ فشل طباعة — طلب #{j['id']}*\n\n> من: {j['phone']}\n> الخطأ: {err}")
            log(f"💥 #{j['id']}: {err}")
        c.commit()
    for j in c.execute("SELECT * FROM jobs WHERE status='printing'").fetchall():
        r = printer.call("job", j["ipp_job"], timeout=30)
        s = r.get("job-state")
        if s == 9 or (s is None and time.time() - j["created_at"] > 3600):
            c.execute("UPDATE jobs SET status='done', printed_at=? WHERE id=?", (time.time(), j["id"]))
            db.event(c, "done", j["phone"], j["id"])
            log(f"✅ #{j['id']} اكتمل")
            if j["pages"] * j["copies"] >= BIG_PAGES:
                say(j["phone"], f"*اكتملت الطباعة* ✅\n\n> خرجت *{j['pages'] * j['copies']}* صفحة كاملة.\n> استلمها من الطابعة.")
        elif s in (7, 8):
            why = str(r.get("job-state-reasons"))[:150]
            c.execute("UPDATE jobs SET status='failed', error=? WHERE id=?", (why, j["id"]))
            db.event(c, "failed", j["phone"], j["id"], why)
            say(j["phone"], "*لم تكتمل الطباعة*\n\n> أُلغيت المهمة من الطابعة.\n> أعد إرسال الملف إن احتجت.")
            log(f"💥 #{j['id']} أُلغي من الطابعة: {why}")
        c.commit()


def housekeeping(c):
    now = time.time()
    for j in c.execute("SELECT id, phone FROM jobs WHERE status='awaiting_copies' AND created_at<?", (now - config.PENDING_TTL_MIN * 60,)).fetchall():
        c.execute("UPDATE jobs SET status='cancelled', error='انتهت المهلة' WHERE id=?", (j["id"],))
        db.event(c, "expired", j["phone"], j["id"])
    for j in c.execute("SELECT id, phone FROM jobs WHERE status='held' AND created_at<?", (now - config.HOLD_HOURS * 3600,)).fetchall():
        c.execute("UPDATE jobs SET status='cancelled', error='لم يحضر' WHERE id=?", (j["id"],))
        db.event(c, "hold_expired", j["phone"], j["id"])
    for j in c.execute("SELECT id, path, src FROM jobs WHERE file_purged=0 AND path IS NOT NULL AND status IN('done','failed','cancelled','rejected') AND created_at<?",
                       (now - config.FILE_TTL_HOURS * 3600,)).fetchall():
        base = os.path.splitext(j["path"])[0]
        for p in {j["path"], j["src"] or j["path"], base + ".jpg", base + ".jpeg", base + ".png", base + ".jpg.jpg", (j["src"] or base) + ".jpg"}:
            if p.startswith(config.FILES) and os.path.exists(p):
                os.remove(p)
        c.execute("UPDATE jobs SET file_purged=1 WHERE id=?", (j["id"],))
    # حالة الطابعة للمشرف: تنبيه عند تغيّر السبب (ورق/حبر/انحشار)
    if now - float(db.kv_get(c, "status_ts", 0)) > 120:
        db.kv_set(c, "status_ts", now)
        r = printer.call("status", timeout=30)
        if "error" in r:                                      # انقطاع: أبلغ المشرف مرة بعد 10 دقائق
            seen = float(db.kv_get(c, "printer_seen", 0) or 0)
            if seen and now - seen > 600 and db.kv_get(c, "offline_alert", "0") != "1":
                db.kv_set(c, "offline_alert", "1")
                db.event(c, "printer_offline", detail=str(r.get("error"))[:120])
                log("📴 الطابعة منقطعة منذ أكثر من 10 دقائق")
                for a_ in config.ADMINS:
                    say(a_, f"*📴 طابعة الوقف انقطعت*\n\n> لا ترد منذ {int((now - seen) // 60)} دقيقة.\n> تحقق: هل هي مطفأة، أو انقطع النت؟")
        if "error" not in r:
            if db.kv_get(c, "offline_alert", "0") == "1":
                db.kv_set(c, "offline_alert", "0")
                db.event(c, "printer_online")
                log("📶 الطابعة عادت")
                for a_ in config.ADMINS:
                    say(a_, "*📶 طابعة الوقف عادت للعمل*\n\n> الطلبات المعلّقة تُطبع تلقائياً.")
            reasons = r.get("printer-state-reasons")
            reasons = ",".join(reasons) if isinstance(reasons, list) else str(reasons)
            db.kv_set(c, "printer_status", json.dumps(r, ensure_ascii=False))
            db.kv_set(c, "printer_seen", now)
            today = wa.now().strftime("%F")
            if db.kv_get(c, "toner_day") != today:              # لقطة يومية: لمعايرة كلفة الحبر الفعلية لاحقاً
                db.kv_set(c, "toner_day", today)
                tot = c.execute("SELECT COALESCE(SUM(CASE WHEN color=0 THEN pages*copies END),0), COALESCE(SUM(CASE WHEN color=1 THEN pages*copies END),0) FROM jobs WHERE status='done'").fetchone()
                db.event(c, "toner", detail=json.dumps({"levels": r.get("marker-levels"), "bw": tot[0], "color": tot[1]}))
            bad = [x for x in reasons.split(",") if not x.endswith("-report") and any(k in x for k in ("media-empty", "media-jam", "toner-empty", "marker-supply-empty", "door-open", "cover-open", "media-needed"))]
            key = ",".join(sorted(bad))
            if key != db.kv_get(c, "alerted", ""):
                db.kv_set(c, "alerted", key)
                if bad and not DRY:
                    for a in config.ADMINS:
                        say(a, "*⚠️ طابعة الوقف تحتاج انتباهاً*\n\n" + "\n".join(f"> {x}" for x in bad))
    c.commit()


def main():
    if os.path.exists(f"{config.DIR}/PAUSE"):
        return
    t0 = time.time()
    lock = open("/tmp/waqf-print.lock", "w")
    while True:                                   # التشغيلة السابقة قد تتأخر ثوانيَ: انتظرها بدل الخروج (وإلا فجوة دقيقة بلا استطلاع)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.time() - t0 > 40:
                return
            time.sleep(1)
    c = db.connect()
    end = t0 + (0 if ONCE else 56)
    while True:
        try:
            settings.apply(c); poll(c); work(c); housekeeping(c)
        except Exception as ex:
            log(f"💥 {ex!r}")
            c.rollback()
        if time.time() >= end or os.path.exists(f"{config.DIR}/PAUSE"):
            break
        time.sleep(4)


if __name__ == "__main__":
    main()
