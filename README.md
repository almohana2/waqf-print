# طابعة الوقف — اطبع أوراقك مجاناً عبر واتساب

نظام مفتوح المصدر يحوّل أي طابعة شبكية إلى **وقف خيري**: يرسل الناس ملفاتهم على واتساب، فيسألهم البوت كم نسخة، ثم يجدون أوراقهم عند الطابعة في المسجد. بلا تطبيق، وبلا حساب، وبلا مقابل.

بدأت الفكرة في **مصلى القبة** بسلطنة عُمان، وهذا المستودع يشرح كل ما فعلناه لتنقلها إلى مسجدك.

**مثال حي:** [print.qubbat.com](https://print.qubbat.com)

![مصلى القبة](static/hero.jpg)

*English summary at the [bottom](#english-summary).*

---

## ماذا يفعل النظام؟

| | |
|---|---|
| **الطباعة من واتساب** | ملف PDF أو Word أو صورة ← «كم نسخة؟» ← «أسود أم ملوّن؟» ← «وجه أم وجهان؟» ← تُطبع |
| **الاستلام عند الحضور** | الطلب يبقى معلّقاً حتى يمسح صاحبه رمز QR الملصق على الطابعة، فلا تتراكم الأوراق ولا يأخذها غيره |
| **حدود عادلة** | حد يومي لكل رقم، وحد للألوان، وحد لصفحات الملف، مع استثناءات لمن تختار |
| **موقع عام** | عدّاد حي للصفحات والمستفيدين، وحالة الطابعة، وكلفة الورقة، بلا أسماء ولا أرقام |
| **سجل الوقف** | كل مساهمة وكل مصروف منشور علناً، مع حاسبة «كم نحتاج لطباعة 1000 ورقة؟» |
| **لوحة إدارة** | المستخدمون، الطلبات، الحظر، الحدود، الإعدادات، ورسوم أوقات الذروة |
| **تنبيهات للمشرف** | على واتساب: نفاد الورق أو الحبر، انحشار، انقطاع الطابعة وعودتها |
| **الخصوصية** | الملفات تُمسح تلقائياً بعد 48 ساعة، ويبقى السجل الإحصائي فقط |

كله مكتوب بـ Python القياسية **بلا مكتبات خارجية** للبوت والموقع، وقاعدة البيانات ملف SQLite واحد.

## كيف يعمل؟

```
 هاتف المستفيد
      │  واتساب (ملف PDF / Word / صورة)
      ▼
 ┌─────────────────────────── الخادم (VPS) ───────────────────────────┐
 │  GOWA ◀── bot.py ──▶ SQLite ◀── web.py ◀── nginx ◀── زوّار الموقع  │
 │  (واتساب)     │                                                    │
 │               └──▶ printer.py (IPP)                                │
 └───────────────────────┬────────────────────────────────────────────┘
                         │  VPN (WireGuard) أو تحويل منفذ مقيَّد
                         ▼
                راوتر المسجد ──▶ الطابعة (IPP على المنفذ 631)
```

- **`bot.py`** يعمل من cron كل دقيقة، ويستطلع واتساب كل 4 ثوانٍ: يستقبل الملفات، يحوّلها إلى PDF، يدير الحوار، ويرسل للطابعة.
- **`printer.py`** عميل IPP صغير: يطبع، ويقرأ حالة الطابعة والأحبار، ويتابع كل مهمة حتى تكتمل.
- **`web.py`** الموقع العام ولوحة الإدارة.
- **`wa.py`** الوصلة مع واتساب (عبر [GOWA](https://github.com/aldinokemal/go-whatsapp-web-multidevice))، ويمكن استبدالها بأي مزوّد آخر.

## ما تحتاجه

1. **طابعة شبكية تدعم IPP وتقبل PDF** (أغلب الطابعات التي تدعم AirPrint أو Mopria). جرّبنا على Canon imageRUNNER ADVANCE C256i III مستعملة.
2. **خادم لينكس صغير** (VPS بأي مزوّد) عليه Python 3.10+ و Docker.
3. **رقم واتساب خاص بالوقف** (شريحة مستقلة، لا رقمك الشخصي).
4. **طريق من الخادم إلى الطابعة** (انظر [docs/NETWORK.md](docs/NETWORK.md)).
5. **نطاق (دومين)** للموقع، اختياري لكنه مهم للشفافية.

## التشغيل خطوة بخطوة

التفاصيل الكاملة في [docs/SETUP.md](docs/SETUP.md). المختصر:

```bash
# 1) الأدوات
apt install python3 poppler-utils ghostscript python3-img2pdf python3-pil python3-qrcode \
            libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui \
            fonts-noto-core fonts-liberation fonts-hosny-amiri

# 2) المشروع
git clone https://github.com/almohana2/waqf-print /opt/waqf-print && cd /opt/waqf-print
cp config.example.py config.py          # عدّل: عنوان الطابعة، GOWA، الأرقام، اسم المسجد
mkdir -p data/lo-home/.config/fontconfig && cp deploy/fontconfig/fonts.conf data/lo-home/.config/fontconfig/

# 3) تأكد أن الخادم يرى الطابعة
python3 printer.py status               # يجب أن يعيد الموديل ومستويات الأحبار

# 4) جرّب بلا واتساب ولا طابعة (محاكاة كاملة)
python3 tests/simulate.py

# 5) شغّل
crontab deploy/crontab.txt              # أو أضف سطوره إلى crontab الحالي
cp deploy/waqf-print-web.service /etc/systemd/system/ && systemctl enable --now waqf-print-web
```

ثم افتح `/admin` (المستخدم من `config.py`، وكلمة المرور في `data/admin.pass`)، واضبط اسم المسجد والحدود وشروط الوقف، واطبع الملصقين من اللوحة: **ملصق الإعلان** و**ملصق الطابعة**.

ابدأ بوضع التجربة (`ALLOW` فيه رقمك فقط)، وحين تطمئن اجعله `None` ليخدم الجميع.

## الدروس التي تعلمناها (اقرأها قبل أن تبدأ)

كتبناها في [docs/LESSONS.md](docs/LESSONS.md)، وأهمها:

- **لا تفتح الطابعة على الإنترنت.** اجعل الخادم يصلها عبر VPN، أو تحويل منفذ يقبل عنوان الخادم فقط.
- **عطّل الإطفاء التلقائي في الطابعة** (Auto Shutdown) واجعل استهلاك السكون «High»، وإلا انقطعت عن الخادم.
- **أرسل `print-scaling=fit` و`media=A4` مع كل مهمة.** الوضع التلقائي في بعض الطابعات يكبّر الصفحة ويقصّ أطرافها.
- **أرسل الملفات الكبيرة في الخلفية.** الرفع إلى الطابعة قد يأخذ دقائق، ولا يصح أن يتوقف البوت بانتظاره.
- **قبل إعادة إرسال مهمة، اسأل الطابعة هل هي عندها.** وإلا طبعت نسخاً مكررة.
- **اجعل الاستلام عند الحضور.** الطباعة الفورية تترك أوراقاً بلا أصحاب.
- **رقم مشترك مع نشاط آخر لا يصلح.** أي صورة تُرسل له سيظنها البوت طلب طباعة.

## الكلفة

الكلفة تُحسب من الإعدادات وتظهر في الموقع. في تجربتنا (طابعة مستعملة، ورزمة ورق بـ 2.5 ريال عُماني):

| | صفحة بالأسود | صفحة ملوّنة |
|---|---|---|
| الورق | 5 بيسات | 5 بيسات |
| الحبر (تقديري) | 0.7 | 9.5 |
| استهلاك الطابعة | 1.4 | 1.4 |
| **المجموع** | **≈ 7 بيسات** | **≈ 16 بيسة** |

أي أن **7 ريالات تقريباً تطبع ألف ورقة**. (الريال = 1000 بيسة.) أرقام الحبر والاستهلاك تقديرية، عدّلها بحسب طابعتك.

## الملفات

```
bot.py            البوت: الاستقبال، الحوار، الطابور، المتابعة، التنبيهات
printer.py        عميل IPP: print · status · job · jobs · cancel
web.py            الموقع العام ولوحة الإدارة والملصقات
db.py             مخطط SQLite (لا حذف: الإلغاء بالحالة فقط)
settings.py       إعدادات تُعدَّل من اللوحة + نموذج الكلفة
wa.py             وصلة واتساب (GOWA)
config.example.py الإعدادات الأساسية
bin/backup.py     نسخة احتياطية يومية
tests/simulate.py محاكاة حوار كامل بلا واتساب ولا طابعة
deploy/           systemd · cron · nginx · خطوط عربية لتحويل Word
docs/             الإعداد، الشبكة، الدروس
static/           صور الموقع (استبدلها بصور مسجدك)
```

## تنبيهات أمانة

- **واتساب:** GOWA يعتمد ربط «واتساب ويب» غير الرسمي، وقد يُحظر الرقم مع الاستعمال الكثيف. للمبادرات الكبيرة فكّر في WhatsApp Business Cloud API الرسمي، وأعد كتابة `wa.py` له.
- **تحويل Word** يتم بـ LibreOffice، فقد تختلف الخطوط والتنسيق قليلاً عن برنامج Word. من يريد المطابقة التامة يرسل PDF.
- **رمز الطابعة ثابت**، فمن عرفه يستطيع الطباعة دون حضور. هو حاجز بسيط لا ضمان، ويمكن تغييره من الإعدادات.
- **لا اختبارات آلية كاملة.** المحاكاة تغطي مسار الحوار فقط.

## المساهمة

المشروع وقف مثل الطابعة: خذه، وعدّله، وانشره. نرحّب بالإصلاحات وبدعم طابعات ومزوّدي واتساب آخرين، وبترجمة الرسائل إلى لغات أخرى.

إن شغّلته في مسجدك فأخبرنا، يسعدنا ذلك.

## الرخصة

[MIT](LICENSE)

---

## English summary

**Waqf Print** turns any network printer into a free community printing endowment (*waqf*) for a mosque. People send a PDF, Word file or photo to a WhatsApp number; a bot asks how many copies, colour or black, single or double sided; and the pages come out when they scan a QR code stuck on the printer.

- Pure-stdlib Python (bot, IPP client, website), SQLite, cron and one systemd unit.
- WhatsApp through [GOWA](https://github.com/aldinokemal/go-whatsapp-web-multidevice); swap `wa.py` for another provider.
- Per-user daily limits, hold-until-present release, admin dashboard, public statistics, public donations and expenses ledger, cost-per-page calculator, printable posters, and WhatsApp alerts for paper, toner and outages.
- Bot messages and the website are in Arabic.

Start with [docs/SETUP.md](docs/SETUP.md) (Arabic). Tested on a Canon imageRUNNER ADVANCE C256i III; any IPP printer that accepts PDF should work.
